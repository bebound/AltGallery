#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["lzfse", "pillow>=12.3.0"]
# ///
"""Extract the app icon from an .ipa (iOS app archive).

Use this when the app has no icon in the repo and nothing usable in the
project's README/assets — it guarantees the *real* shipping artwork, at the
identifier the app actually ships with (see tools/ipa_bundle_id.py for that).

Candidates come from two places:

* the bundle's **loose image files**, named by the app's Info.plist icon keys
  (`CFBundleIcons` → `CFBundlePrimaryIcon` → `CFBundleIconFiles`, the `~ipad`
  variant and the legacy `CFBundleIconFiles`) — `<Entry>@2x.png`,
  `<Entry>@3x.png`, `<Entry>~ipad.png`, … — plus any `*icon*.png` as a safety
  net;
* the app's **`Assets.car`**, the compiled asset catalog. Modern ipas keep only
  120x120 / 152x152 loose icons while the 1024x1024 ("marketing") artwork sits
  in here as LZFSE (`bvx2`)-compressed raw pixels, so this is usually where the
  sharp icon comes from. When present as a 1024x1024 rendition, the conventional
  `App-Icon-1024x1024_1x.png` name is preferred, but the name alone is not proof
  that it is the primary icon. Unresolved top-ranked ties are exported together
  for manual review instead of choosing by archive order or compressed size.
  The catalogue is a BOMStore: a block table points at
  each rendition, whose header names it (`Icon-App-1024x1024@1x.png`), gives
  its pixel size and format (`BGRA`), and is followed by `KCBC` chunks — each a
  little-endian frame header around one LZFSE stream.

  Decoding LZFSE uses the [`lzfse`](https://pypi.org/project/lzfse/) package,
  which wraps Apple's reference implementation and builds everywhere, so the
  catalog is readable on any platform. `lzfse` decodes the catalog and Pillow
  validates repository images; both dependencies are declared below and
  installed by `uv run`.

**Automatic source selection:** `--repo owner/repo` (or the `[github].repo`
in a config beside `--out`) lets the tool inspect the upstream repository. If
the IPA contains a layered `IconImageStack`, it finds the matching complete
`.icon` source bundle and renders it with `tools/render_icon.py` and Apple's
`ictool`. If there is no stack, the selected raster is extracted directly from
the IPA. Whenever that raster is smaller than 1024x1024, the tool also looks
for a larger square icon image in the repository and uses it when found. If a
stacked icon cannot be rendered, the tool searches the repo's raster assets
instead of using the IPA's static stack raster; if neither repo source is
usable, it exits without writing an icon. Missing repo sources, API failures,
or unavailable Xcode are reported.

A layered `IconImageStack` is rendered by iOS with appearance-specific and
system-dependent materials (including Liquid Glass highlights). A packaged
static raster cannot reproduce all of that live system rendering; an original
`.icon` bundle is required for the closest static composition. AltGallery's
`tint_color` is unrelated to the user's Home Screen tint.

The selected raster is written as a flat square PNG — store icons are square
artwork; tools/render_news.py applies the rounded mask when it draws.

Apple ships many icons as **CgBI** PNGs (iPhone-optimized: BGRA channel order,
premultiplied alpha, raw-deflate IDAT). Pillow cannot read them ("broken data
stream"); this script decodes them in pure Python and writes a standard PNG, so
the result is directly usable by Pillow (render_news.py) — no `sips` needed.
Standard PNGs and JPEGs are copied byte-for-byte.

Usage (uv reads the inline PEP 723 metadata):
  uv run tools/ipa_icon.py App.ipa --out apps/Foo/icon.png       # infer repo from apps/Foo/config.toml
  uv run tools/ipa_icon.py App.ipa --repo owner/repo --out icon.png
  uv run tools/ipa_icon.py App.ipa --appearance dark --repo owner/repo
  uv run tools/ipa_icon.py App.ipa --list --appearance dark
  uv run tools/ipa_icon.py App.ipa --out icon.png --force       # overwrite an existing file

Stdout is the written icon path on success, or the candidate folder when a
manual choice is needed; everything else goes to stderr. Exit code: 0 on
success, 1 when the ipa has no usable icon, the
output exists and `--force` was not given, or the file cannot be read; 2 when
candidates were exported for a manual choice because the default icon was
ambiguous.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import struct
import sys
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import zlib
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import lzfse
from PIL import Image

from render_icon import IconRenderError, render_icon
from ipa_bundle_id import IpaError, find_main_app

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Icon entries in Info.plist carry no scale/dimension suffix ("AppIcon60x60");
# the files on disk do ("AppIcon60x60@2x.png", "AppIcon76x76@2x~ipad.png").
ICON_SUFFIX = re.compile(r"[@~-].*$")
ICON_NAME_HINT = re.compile(r"icon", re.IGNORECASE)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")

# Assets.car: rendition header magic, the chunk tags that carry pixel data, and
# the pixel formats whose channel order this script knows how to re-order.
CAR_RENDITION_MAGIC = b"ISTC"
CAR_STREAM_MAGIC = b"bvx2"
CAR_FRAME_MAGIC = b"KCBC"
CAR_CHANNELS = {b"BGRA": 4, b"RGBA": 4, b"ARGB": 4, b"ABGR": 4}
ICON_APPEARANCES = (
    ("UIAppearanceAny", "any"),
    ("UIAppearanceDark", "dark"),
    ("ISAppearanceTintable", "tinted"),
)
APPEARANCE_PREFERENCES = {
    "light": ("any", "neutral"),
    "dark": ("dark", "any", "neutral"),
    "tinted": ("tinted", "any", "neutral"),
}
APPEARANCE_LABELS = {
    "any": "light/Any",
    "dark": "dark",
    "tinted": "tinted",
    "neutral": "neutral",
}
GITHUB_API = "https://api.github.com"
REPO_FILE_LIMIT = 20 * 1024 * 1024
REPO_ICON_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
REPO_ICON_SKIP_PARTS = {"dark", "tinted", "alternate", "screenshots", "previews", "marketing", "banner", "backup", "old"}
MAX_REPO_ICON_CANDIDATES = 12


class IconError(IpaError):
    """An ipa whose app icon cannot be extracted."""


@dataclass(frozen=True)
class Candidate:
    """One icon candidate: a loose bundle file, or a rendition in Assets.car."""

    name: str  # file name inside the bundle, or the catalog's rendition name
    width: int
    height: int
    size: int  # bytes it occupies in the ipa
    source: str  # "file" or "car"
    offset: int = 0  # block offset of the rendition inside Assets.car
    appearance: str = "neutral"  # "any", "dark", "tinted", or unqualified/neutral
    is_primary: bool = False  # identified by the app's primary-icon metadata

    @property
    def label(self) -> str:
        return f"{self.name} [Assets.car]" if self.source == "car" else self.name

    @property
    def rank(self) -> tuple[bool, bool, bool, int]:
        """Rank explicit primary/default signals before generic size heuristics."""
        hinted = bool(ICON_NAME_HINT.search(self.name))
        canonical = (
            self.width == 1024
            and self.height == 1024
            and PurePosixPath(self.name).name.casefold() == "app-icon-1024x1024_1x.png"
        )
        return (self.is_primary, canonical, hinted, self.width * self.height)


def _icon_entries(info: dict) -> list[str]:
    """The icon base names named by the app's Info.plist."""
    entries: list[str] = []
    for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
        icons = info.get(key)
        if isinstance(icons, dict):
            primary = icons.get("CFBundlePrimaryIcon")
            if isinstance(primary, dict):
                files = primary.get("CFBundleIconFiles")
                if isinstance(files, list):
                    entries += [str(name) for name in files]
    # Legacy keys (pre-iOS 5, and still written by some toolchains).
    for key in ("CFBundleIconFiles", "CFBundleIconFile"):
        value = info.get(key)
        if isinstance(value, str):
            entries.append(value)
        elif isinstance(value, list):
            entries += [str(name) for name in value]
    return entries


def _primary_icon_entries(info: dict) -> list[str]:
    """The main iPhone primary-icon files, falling back to legacy/iPad keys."""
    icons = info.get("CFBundleIcons")
    primary = icons.get("CFBundlePrimaryIcon") if isinstance(icons, dict) else None
    files = primary.get("CFBundleIconFiles") if isinstance(primary, dict) else None
    if isinstance(files, list) and files:
        return [str(name) for name in files]

    legacy: list[str] = []
    for key in ("CFBundleIconFiles", "CFBundleIconFile"):
        value = info.get(key)
        if isinstance(value, str):
            legacy.append(value)
        elif isinstance(value, list):
            legacy += [str(name) for name in value]
    if legacy:
        return legacy

    ipad = info.get("CFBundleIcons~ipad")
    primary = ipad.get("CFBundlePrimaryIcon") if isinstance(ipad, dict) else None
    files = primary.get("CFBundleIconFiles") if isinstance(primary, dict) else None
    return [str(name) for name in files] if isinstance(files, list) else []


def _png_size(data: bytes) -> tuple[int, int]:
    """(width, height) from a PNG's IHDR, without decoding the image."""
    offset = data.find(b"IHDR")
    if offset < 0 or len(data) < offset + 12:
        raise IconError("malformed PNG (no IHDR)")
    width, height = struct.unpack(">II", data[offset + 4 : offset + 12])
    return width, height


def _jpeg_size(data: bytes) -> tuple[int, int]:
    """(width, height) from a JPEG's start-of-frame marker, skipping segments."""
    offset = 2
    while offset + 9 < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        marker = data[offset + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:  # no payload
            offset += 2
            continue
        (length,) = struct.unpack(">H", data[offset + 2 : offset + 4])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[offset + 5 : offset + 9])
            return width, height
        offset += 2 + length
    raise IconError("malformed JPEG (no start-of-frame)")


def _is_cgbi(data: bytes) -> bool:
    """Apple's iPhone-optimized PNG, marked by a CgBI chunk before IHDR."""
    return data[:64].find(b"CgBI") >= 0


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def _unfilter(raw: bytes, width: int, height: int, channels: int) -> list[bytes]:
    """Undo the standard PNG row filters (0-4) on raw scanlines."""
    stride = width * channels
    rows: list[bytes] = []
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        if len(line) != stride:
            raise IconError("truncated image data")
        if filter_type == 0:  # None
            pass
        elif filter_type == 1:  # Sub
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filter_type == 2:  # Up
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:  # Average
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:  # Paeth
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                up = previous[i]
                up_left = previous[i - channels] if i >= channels else 0
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                if pa <= pb and pa <= pc:
                    predict = left
                elif pb <= pc:
                    predict = up
                else:
                    predict = up_left
                line[i] = (line[i] + predict) & 0xFF
        else:
            raise IconError(f"unsupported PNG filter type {filter_type}")
        rows.append(bytes(line))
        previous = line
    return rows


def decode_cgbi(data: bytes) -> bytes:
    """Decode a CgBI PNG into standard PNG bytes.

    CgBI differs from stock PNG three ways: the IDAT stream is *raw* deflate
    (no zlib header), channels are stored BGRA instead of RGBA, and color is
    premultiplied by alpha. Undo all three, then re-emit a plain PNG that any
    decoder (Pillow included) can read.
    """
    header: bytes | None = None
    idat = bytearray()
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(data):
        (length,) = struct.unpack(">I", data[offset : offset + 4])
        kind = data[offset + 4 : offset + 8]
        if offset + 12 + length > len(data):
            raise IconError(f"truncated CgBI PNG ({kind!r} chunk)")
        payload = data[offset + 8 : offset + 8 + length]
        offset += 12 + length  # length + type + payload + crc
        if kind == b"IHDR":
            header = payload
        elif kind == b"IDAT":
            idat += payload
        elif kind == b"IEND":
            break
    if header is None:
        raise IconError("CgBI PNG without an IHDR chunk")
    if not idat:
        raise IconError("CgBI PNG without image data")

    width, height, depth, color_type = struct.unpack(">IIBB", header[:10])
    if depth != 8:
        raise IconError(f"unsupported CgBI bit depth {depth} (only 8-bit)")
    if len(header) > 12 and header[12]:
        raise IconError("unsupported interlaced CgBI PNG")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise IconError(f"unsupported CgBI color type {color_type}")

    try:
        raw = zlib.decompressobj(-15).decompress(bytes(idat))
    except zlib.error as exc:
        raise IconError(f"cannot inflate CgBI data: {exc}") from exc
    rows = _unfilter(raw, width, height, channels)

    decoded = bytearray()
    for line in rows:
        pixel = bytearray(line)
        if channels >= 3:  # BGRA -> RGBA (or BGR -> RGB)
            pixel[0::channels], pixel[2::channels] = line[2::channels], line[0::channels]
        if channels == 4:  # undo premultiplication
            for i in range(0, len(pixel), 4):
                alpha = pixel[i + 3]
                if 0 < alpha < 255:
                    for channel in range(3):
                        value = pixel[i + channel] * 255 // alpha
                        pixel[i + channel] = 255 if value > 255 else value
        decoded += b"\x00" + bytes(pixel)  # re-emit with filter type 0

    ihdr = _png_chunk(b"IHDR", header)
    compressed = zlib.compress(bytes(decoded), 9)
    return PNG_SIGNATURE + ihdr + _png_chunk(b"IDAT", compressed) + _png_chunk(b"IEND", b"")


def _lzfse_decompress(data: bytes, limit: int) -> bytes:
    """Decode one LZFSE stream, whose output can be at most `limit` bytes."""
    try:
        out = lzfse.decompress(data)
    except lzfse.error as exc:
        raise IconError(f"cannot decompress an LZFSE rendition: {exc}") from exc
    if len(out) > limit:
        raise IconError(f"rendition decoded to {len(out)} bytes, past the {limit} expected")
    return out


def _car_renditions(car: bytes):
    """Every rendition in an Assets.car: (name, width, height, format, offset, size).

    The file is a BOMStore: an 8-byte `BOMStore` magic, then the version, the
    block count and three offsets (blocks, index, vars — all big-endian). The
    block table holds one (offset, length) pair per block, and an image block
    starts with a rendition header naming it.
    """
    if len(car) < 28 or car[:8] != b"BOMStore":
        raise IconError("not a BOMStore asset catalog")
    _version, block_count, table_offset = struct.unpack(">III", car[8:20])
    if table_offset + 4 + block_count * 8 > len(car):
        raise IconError("truncated asset catalog")
    for index in range(block_count):
        entry = table_offset + 4 + index * 8
        offset, length = struct.unpack(">II", car[entry : entry + 8])
        if not length or offset + length > len(car):
            continue
        block = car[offset : offset + length]
        if block[:4] != CAR_RENDITION_MAGIC or len(block) < 48:
            continue
        width, height = struct.unpack("<II", block[12:20])
        image_format = block[24:28]
        name = block[40:].split(b"\x00", 1)[0].decode("utf-8", "replace")
        yield name, width, height, image_format, offset, length


def _car_pixels(block: bytes, width: int, height: int, image_format: bytes) -> bytes:
    """The rendition's raw pixels, decompressing its LZFSE chunks in order.

    After the header comes either a bare `bvx2` stream or a run of `KCBC`
    frames — a 20-byte frame header (rows and payload length, little-endian)
    around one stream each. A stream decodes to whole rows, so the frames are
    concatenated until the image is complete.
    """
    channels = CAR_CHANNELS.get(image_format)
    if channels is None:
        raise IconError(f"unsupported rendition format {image_format!r}")
    expected = width * height * channels
    start = len(block)
    for magic in (CAR_STREAM_MAGIC, CAR_FRAME_MAGIC):
        found = block.find(magic, 40)
        if 0 <= found < start:
            start = found
    if start >= len(block):
        raise IconError("rendition carries no pixel data")

    pixels = bytearray()
    position = start
    while len(pixels) < expected:
        magic = block[position : position + 4]
        if magic == CAR_FRAME_MAGIC:
            _rows, length = struct.unpack("<II", block[position + 12 : position + 20])
            if position + 20 + length > len(block):
                break
            body = block[position + 20 : position + 20 + length]
            pixels += _lzfse_decompress(body, expected - len(pixels))
            position += 20 + length
        elif magic == CAR_STREAM_MAGIC:
            # A bare stream: the decoder stops at the stream's own end marker,
            # and the next frame (if there is one) is the following KCBC chunk.
            pixels += _lzfse_decompress(block[position:], expected - len(pixels))
            following = block.find(CAR_FRAME_MAGIC, position)
            if following < 0:
                break
            position = following
        else:
            break
    if len(pixels) != expected:
        raise IconError(f"rendition decoded to {len(pixels)} bytes, expected {expected}")
    return bytes(pixels)


def _encode_png(width: int, height: int, pixels: bytes, image_format: bytes) -> bytes:
    """Wrap raw rendition pixels into a standard PNG any decoder can read."""
    alpha = pixels[3::4]
    if image_format == b"BGRA":
        red, green, blue = pixels[2::4], pixels[1::4], pixels[0::4]
    elif image_format == b"ARGB":
        red, green, blue, alpha = pixels[1::4], pixels[2::4], pixels[3::4], pixels[0::4]
    elif image_format == b"ABGR":
        red, green, blue, alpha = pixels[3::4], pixels[2::4], pixels[1::4], pixels[0::4]
    else:  # RGBA
        red, green, blue = pixels[0::4], pixels[1::4], pixels[2::4]
    rgba = bytearray(len(pixels))
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = red, green, blue, alpha

    stride = width * 4
    raw = bytearray()
    for row in range(height):
        raw.append(0)  # filter type 0 (None)
        raw += rgba[row * stride : (row + 1) * stride]
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + _png_chunk(b"IEND", b"")
    )


def _car_appearance(name: str) -> str:
    """The compiled appearance encoded in metadata or an icon filename."""
    folded = name.casefold()
    for marker, appearance in ICON_APPEARANCES:
        if marker.casefold() in folded:
            return appearance
    stem = folded.rsplit(".", 1)[0]
    if re.search(r"light(?=$|[-_.@0-9])", stem):
        return "any"
    if re.search(r"dark(?=$|[-_.@0-9])", stem):
        return "dark"
    if re.search(r"tinted(?=$|[-_.@0-9])", stem):
        return "tinted"
    return "neutral"


def _car_candidates(
    car: bytes, primary_icon_name: str | None = None
) -> tuple[list[Candidate], bool]:
    """Return data-bearing image renditions and whether a layered icon exists.

    Only square renditions are considered (a catalog also holds launch images
    and other artwork that would win on pixel count alone), and only those that
    actually carry pixels: actool leaves a short placeholder behind for every
    icon size that the bundle ships as a loose file instead.
    """
    candidates: list[Candidate] = []
    renditions = list(_car_renditions(car))
    has_icon_stack = any(name.casefold().endswith(".iconstack") for name, *_ in renditions)
    if has_icon_stack:
        print(
            "note: Assets.car contains a layered IconImageStack; its packaged raster "
            "may not include all appearance-dependent effects",
            file=sys.stderr,
        )
    for name, width, height, image_format, offset, length in renditions:
        if not width or width != height or image_format not in CAR_CHANNELS:
            continue
        block = car[offset : offset + length]
        if CAR_STREAM_MAGIC not in block and CAR_FRAME_MAGIC not in block:
            continue
        candidates.append(
            Candidate(
                name or "unnamed rendition",
                width,
                height,
                length,
                "car",
                offset,
                _car_appearance(name),
                _matches_primary_icon_name(name, primary_icon_name),
            )
        )
    return candidates, has_icon_stack


def top_icon_candidates(candidates: list[Candidate], appearance: str) -> list[Candidate]:
    """Return all equally well-supported candidates for the requested appearance.

    Appearance choice is a separate tier from the existing size/name ranking:
    exact variants win, followed by light/Any and then appearance-neutral icons.
    If the catalog only has an unrecognized appearance, retain the old ranking.
    Byte size is deliberately not a tie-breaker: compression size says nothing
    about which of two same-sized images is the app's default icon.
    """
    for preferred in APPEARANCE_PREFERENCES[appearance]:
        matches = [candidate for candidate in candidates if candidate.appearance == preferred]
        if matches:
            pool = matches
            break
    else:
        pool = candidates
    best_rank = max(candidate.rank for candidate in pool)
    return [candidate for candidate in pool if candidate.rank == best_rank]


def select_icon(candidates: list[Candidate], appearance: str) -> Candidate:
    """Choose the highest-ranked icon (use top_icon_candidates to detect ties)."""
    return top_icon_candidates(candidates, appearance)[0]


def find_icons_with_metadata(path: Path) -> tuple[str, list[Candidate], bool]:
    """Candidate icons and layered-icon status from the ipa's main bundle."""
    if not path.is_file():
        raise IconError("no such file")

    app_name, info = find_main_app(path)
    prefix = f"Payload/{app_name}.app/"
    entries = {ICON_SUFFIX.sub("", name).casefold() for name in _icon_entries(info)}
    primary_entries = {
        ICON_SUFFIX.sub("", name).casefold() for name in _primary_icon_entries(info)
    }
    primary_icon_name = _primary_icon_name(info)

    candidates: list[Candidate] = []
    has_icon_stack = False
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            # Only the bundle root: nested PlugIns/*.appex and Watch/*.app carry
            # their own icons, which are not the app's icon.
            if not name.startswith(prefix) or name.count("/") != 2:
                continue
            file_name = name[len(prefix) :]
            if not file_name.lower().endswith(IMAGE_SUFFIXES):
                continue
            listed = ICON_SUFFIX.sub("", file_name.rsplit(".", 1)[0]).casefold() in entries
            if not listed and not ICON_NAME_HINT.search(file_name):
                continue
            data = archive.read(name)
            if data.startswith(PNG_SIGNATURE):
                width, height = _png_size(data)
            elif data[:2] == b"\xff\xd8":
                width, height = _jpeg_size(data)
            else:
                continue
            candidates.append(
                Candidate(
                    file_name,
                    width,
                    height,
                    len(data),
                    "file",
                    is_primary=(
                        ICON_SUFFIX.sub("", file_name.rsplit(".", 1)[0]).casefold() in primary_entries
                        or _matches_primary_icon_name(file_name, primary_icon_name)
                    ),
                )
            )

        car_name = f"{prefix}Assets.car"
        if car_name in archive.namelist():
            try:
                car_candidates, has_icon_stack = _car_candidates(
                    archive.read(car_name), primary_icon_name
                )
                candidates += car_candidates
            except IconError as exc:
                print(f"note: Assets.car skipped — {exc}", file=sys.stderr)

    if not candidates:
        raise IconError(
            f"no icon in {app_name}.app — no listed icon file and no usable "
            "rendition in Assets.car; look in the project's repo"
        )
    candidates.sort(key=lambda item: item.rank, reverse=True)
    return app_name, candidates, has_icon_stack


def find_icons(path: Path) -> tuple[str, list[Candidate]]:
    """Candidate icons in the ipa's main bundle, largest first."""
    app_name, candidates, _ = find_icons_with_metadata(path)
    return app_name, candidates


def read_icon(path: Path, app_name: str, candidate: Candidate) -> bytes:
    """The icon's image bytes, as a standard PNG."""
    if candidate.source == "car":
        with zipfile.ZipFile(path) as archive:
            car = archive.read(f"Payload/{app_name}.app/Assets.car")
        block = car[candidate.offset : candidate.offset + candidate.size]
        pixels = _car_pixels(block, candidate.width, candidate.height, block[24:28])
        return _encode_png(candidate.width, candidate.height, pixels, block[24:28])

    with zipfile.ZipFile(path) as archive:
        data = archive.read(f"Payload/{app_name}.app/{candidate.name}")
    return decode_cgbi(data) if _is_cgbi(data) else data


def _collapse_identical_candidates(
    ipa: Path, app_name: str, candidates: list[Candidate]
) -> tuple[list[Candidate], list[Candidate]]:
    """Collapse tied candidates whose decoded image bytes are identical.

    A catalog may contain duplicate block-table entries for the same image. Keep
    unreadable candidates in the result so decoding failures never become an
    implicit selection.
    """
    unique: list[Candidate] = []
    duplicates: list[Candidate] = []
    seen_images: set[bytes] = set()
    for candidate in candidates:
        try:
            image_data = read_icon(ipa, app_name, candidate)
        except IpaError:
            unique.append(candidate)
            continue
        if image_data in seen_images:
            duplicates.append(candidate)
        else:
            seen_images.add(image_data)
            unique.append(candidate)
    return unique, duplicates


class RepositoryError(Exception):
    """An upstream repository has no usable icon source or could not be read."""


def _github_json(url: str, token: str | None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "AltGallery-ipa-icon/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(64 * 1024 * 1024 + 1)
    except (OSError, urllib.error.URLError) as exc:
        raise RepositoryError(f"GitHub request failed: {exc}") from exc
    if len(raw) > 64 * 1024 * 1024:
        raise RepositoryError("GitHub response exceeded the 64 MiB safety limit")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RepositoryError(f"GitHub returned invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RepositoryError("GitHub returned an unexpected response")
    if "message" in value and "tree" not in value and "content" not in value:
        raise RepositoryError(str(value["message"]))
    return value


def _repo_snapshot(repo: str, token: str | None) -> dict:
    """Fetch one default-branch tree and pin later blob reads to its commit."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise RepositoryError("repository must be written as owner/repo")
    owner, name = repo.split("/", 1)
    base = f"{GITHUB_API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}"
    repository = _github_json(base, token)
    branch = repository.get("default_branch")
    if not isinstance(branch, str) or not branch:
        raise RepositoryError("repository has no default branch")
    commit = _github_json(f"{base}/commits/{urllib.parse.quote(branch, safe='')}", token)
    revision = commit.get("sha")
    if not isinstance(revision, str):
        raise RepositoryError("could not resolve the repository's default-branch commit")
    tree = _github_json(f"{base}/git/trees/{revision}?recursive=1", token)
    if tree.get("truncated"):
        raise RepositoryError("GitHub truncated the repository tree; source search is incomplete")
    raw_entries = tree.get("tree")
    if not isinstance(raw_entries, list):
        raise RepositoryError("GitHub did not return a repository file tree")
    entries = [entry for entry in raw_entries if isinstance(entry, dict) and entry.get("type") == "blob"]
    return {"repo": repo, "revision": revision, "files": {entry["path"]: entry for entry in entries if isinstance(entry.get("path"), str)}}


def _github_blob(snapshot: dict, entry: dict, token: str | None, limit: int = REPO_FILE_LIMIT) -> bytes:
    size = entry.get("size")
    if not isinstance(size, int) or size < 0 or size > limit:
        raise RepositoryError(f"repository file exceeds the {limit // (1024 * 1024)} MiB limit")
    repo = snapshot["repo"]
    owner, name = repo.split("/", 1)
    blob_sha = entry.get("sha")
    if not isinstance(blob_sha, str):
        raise RepositoryError("repository tree entry has no blob ID")
    path = entry.get("path")
    revision = snapshot.get("revision")
    if not isinstance(path, str) or not isinstance(revision, str):
        raise RepositoryError("repository tree entry is missing its path or revision")
    raw_url = (
        f"https://raw.githubusercontent.com/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}"
        f"/{revision}/{urllib.parse.quote(path, safe='/')}"
    )
    try:
        request = urllib.request.Request(raw_url, headers={"User-Agent": "AltGallery-ipa-icon/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise RepositoryError(f"repository file exceeds the {limit // (1024 * 1024)} MiB limit")
        return data
    except RepositoryError:
        raise
    except (OSError, urllib.error.URLError):
        pass

    url = f"{GITHUB_API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/git/blobs/{blob_sha}"
    headers = {
        "Accept": "application/vnd.github.raw",
        "User-Agent": "AltGallery-ipa-icon/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(limit * 2 + 1)
            content_type = response.headers.get_content_type()
    except (OSError, urllib.error.URLError) as exc:
        raise RepositoryError(f"could not download repository file {path}: {exc}") from exc
    if content_type == "application/json":
        try:
            value = json.loads(data)
        except json.JSONDecodeError:
            value = None
        if isinstance(value, dict) and value.get("encoding") == "base64" and isinstance(value.get("content"), str):
            try:
                data = base64.b64decode(value["content"])
            except (ValueError, base64.binascii.Error) as exc:
                raise RepositoryError(f"could not decode repository file {entry.get('path', 'unknown')}") from exc
    if len(data) > limit:
        raise RepositoryError(f"repository file exceeds the {limit // (1024 * 1024)} MiB limit")
    return data


def _normalize_icon_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _matches_primary_icon_name(name: str, primary_icon_name: str | None) -> bool:
    """Whether a loose image or catalog rendition belongs to the primary set."""
    if not primary_icon_name:
        return False
    stem = PurePosixPath(name).name.rsplit(".", 1)[0]
    primary = _normalize_icon_name(primary_icon_name)
    normalized_stem = _normalize_icon_name(stem)
    if not primary or not normalized_stem.startswith(primary):
        return False
    suffix = normalized_stem[len(primary) :]
    return not suffix or suffix[0].isdigit() or suffix.startswith(("any", "light", "dark", "tinted"))


def _primary_icon_name(info: dict) -> str | None:
    for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
        icons = info.get(key)
        if isinstance(icons, dict):
            primary = icons.get("CFBundlePrimaryIcon")
            if isinstance(primary, dict) and isinstance(primary.get("CFBundleIconName"), str):
                return primary["CFBundleIconName"]
    value = info.get("CFBundleIconName")
    return value if isinstance(value, str) else None


def _icon_source_root(snapshot: dict, info: dict, app_name: str) -> str | None:
    icon_json_paths = [
        path for path in snapshot["files"]
        if path.endswith(".icon/icon.json")
    ]
    roots = [path[: -len("/icon.json")] for path in icon_json_paths]
    if not roots:
        return None
    icon_name = _primary_icon_name(info)
    wanted = _normalize_icon_name(icon_name) if icon_name else ""
    app = _normalize_icon_name(app_name)
    scored: list[tuple[int, str]] = []
    for root in roots:
        base = PurePosixPath(root).name.removesuffix(".icon")
        folded = _normalize_icon_name(base)
        score = 0
        if wanted and folded == wanted:
            score = 100
        elif app and folded == app:
            score = 80
        elif wanted and (folded in wanted or wanted in folded):
            score = 60
        if "beta" in _normalize_icon_name(str(info.get("CFBundleIdentifier", ""))) and "beta" in folded:
            score += 20
        scored.append((score, root))
    scored.sort(reverse=True)
    if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    if len(scored) == 1:
        return scored[0][1]
    return None


def _render_repo_icon(
    snapshot: dict,
    root: str,
    token: str | None,
    appearance: str,
    design_generation: int | None,
) -> bytes:
    """Download a complete .icon source into an isolated temp dir and render it."""
    with tempfile.TemporaryDirectory(prefix="altgallery-icon-source-") as temp:
        temp_dir = Path(temp)
        bundle = temp_dir / "source.icon"
        bundle.mkdir()
        prefix = root + "/"
        entries = [
            entry for path, entry in snapshot["files"].items()
            if path.startswith(prefix)
        ]
        if not entries:
            raise RepositoryError(f"no files found under {root}")
        total = 0
        for entry in entries:
            path = PurePosixPath(entry["path"])
            relative = path.relative_to(PurePosixPath(root))
            if path.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
                raise RepositoryError("repository icon source contains an unsafe path")
            data = _github_blob(snapshot, entry, token)
            total += len(data)
            if total > 100 * 1024 * 1024:
                raise RepositoryError("Icon Composer source exceeds the 100 MiB safety limit")
            output = bundle.joinpath(*relative.parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(data)
        if not (bundle / "icon.json").is_file():
            raise RepositoryError("downloaded Icon Composer source is missing icon.json")
        rendered = temp_dir / "rendered.png"
        try:
            render_icon(
                bundle,
                rendered,
                appearance=appearance,
                design_generation=design_generation,
            )
        except IconRenderError as exc:
            raise RepositoryError(f"Icon Composer rendering failed: {exc}") from exc
        return rendered.read_bytes()


def _repo_raster_rank(path: str, icon_name: str | None) -> int | None:
    image_path = PurePosixPath(path)
    if image_path.suffix.casefold() not in REPO_ICON_EXTENSIONS:
        return None
    parts = {part.casefold() for part in image_path.parts}
    if parts & REPO_ICON_SKIP_PARTS:
        return None
    stem = image_path.stem.casefold()
    if re.search(r"(?:^|[-_ .])(dark|tinted|alternate|preview)(?:$|[-_ .])", stem):
        return None
    if "icon" not in stem:
        return None
    wanted = _normalize_icon_name(icon_name) if icon_name else ""
    normalized = _normalize_icon_name(image_path.stem)
    score = 50
    if wanted and normalized == wanted:
        score = 100
    elif "appicon" in normalized:
        score = 80
    if any(part.endswith(".appiconset") for part in parts):
        score += 10
    return score


def _repository_raster(
    snapshot: dict,
    icon_name: str | None,
    current_size: tuple[int, int],
    token: str | None,
) -> tuple[bytes, tuple[int, int], str] | None:
    """Find a larger square raster icon in likely AppIcon paths."""
    ranked = []
    for path, entry in snapshot["files"].items():
        score = _repo_raster_rank(path, icon_name)
        size = entry.get("size", 0)
        if score is not None and isinstance(size, int) and size <= REPO_FILE_LIMIT:
            ranked.append((score, size, path, entry))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)

    larger: list[tuple[int, int, bytes, str]] = []
    for score, _size, path, entry in ranked[:MAX_REPO_ICON_CANDIDATES]:
        try:
            data = _github_blob(snapshot, entry, token)
            if _is_cgbi(data):
                data = decode_cgbi(data)
            with Image.open(io.BytesIO(data)) as source:
                source.load()
                width, height = source.size
                if width != height or width <= current_size[0] or width > 8192:
                    continue
                profile = source.info.get("icc_profile")
                image = source.convert("RGBA" if source.mode in ("RGBA", "LA", "PA") or "transparency" in source.info else "RGB")
                output = io.BytesIO()
                options = {"icc_profile": profile} if profile else {}
                image.save(output, format="PNG", **options)
            larger.append((width * height, score, output.getvalue(), path))
        except (RepositoryError, OSError, ValueError, Image.DecompressionBombError) as exc:
            print(f"note: skipping repo icon candidate {path}: {exc}", file=sys.stderr)
    if not larger:
        return None
    _pixels, _score, data, path = max(larger, key=lambda item: (item[0], item[1]))
    with Image.open(io.BytesIO(data)) as image:
        return data, image.size, path


def _configured_repo(output: Path) -> str | None:
    config_path = output.parent / "config.toml"
    if not config_path.is_file():
        return None
    try:
        with config_path.open("rb") as stream:
            config = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"warning: cannot read {config_path}: {exc}", file=sys.stderr)
        return None
    github = config.get("github")
    value = github.get("repo") if isinstance(github, dict) else None
    return value if isinstance(value, str) else None


def _report_candidates(
    candidates: list[Candidate],
    selected: Candidate | None,
    requested_appearance: str,
    ambiguous: list[Candidate] = [],
) -> None:
    for candidate in candidates:
        marker = "*" if candidate is selected else "?" if candidate in ambiguous else " "
        print(
            f"{marker} {candidate.width}x{candidate.height}\t{candidate.appearance:<7}"
            f"\t{candidate.size:>9} bytes\t{candidate.label}",
            file=sys.stderr,
        )
    if selected is None:
        print(
            f"note: {len(ambiguous)} equally ranked candidates; the default icon is unclear",
            file=sys.stderr,
        )
        print("note: ? marks the equally ranked top candidates", file=sys.stderr)
        return
    selected_label = APPEARANCE_LABELS.get(selected.appearance, selected.appearance)
    if selected.appearance != APPEARANCE_PREFERENCES[requested_appearance][0]:
        print(
            f"note: no {requested_appearance} rendition selected; using "
            f"{selected_label} instead",
            file=sys.stderr,
        )
    print("note: * marks the candidate selected for --appearance", file=sys.stderr)


def _candidate_review_dir(out: Path) -> Path:
    base = out.parent / f"{out.stem}-candidates"
    directory = base
    suffix = 2
    while directory.exists():
        directory = base.with_name(f"{base.name}-{suffix}")
        suffix += 1
    return directory


def _export_candidates(
    ipa: Path, app_name: str, candidates: list[Candidate], out: Path
) -> tuple[Path, list[Candidate]]:
    """Export readable candidates for manual review and report failures."""
    out.parent.mkdir(parents=True, exist_ok=True)
    skipped: list[Candidate] = []
    with tempfile.TemporaryDirectory(prefix=".ipa-icon-review-", dir=out.parent) as temp:
        staging = Path(temp) / "candidates"
        staging.mkdir()
        for index, candidate in enumerate(candidates, start=1):
            try:
                data = read_icon(ipa, app_name, candidate)
            except IpaError as exc:
                skipped.append(candidate)
                print(f"  skipped {candidate.label}: {exc}", file=sys.stderr)
                continue
            name = PurePosixPath(candidate.name).name
            stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).stem).strip("._-")
            stem = (stem or "icon")[:100]
            if data.startswith(PNG_SIGNATURE):
                extension = ".png"
            elif data.startswith(b"\xff\xd8"):
                extension = ".jpg"
            else:
                extension = Path(name).suffix.lower() or ".img"
            source = "-assets-car" if candidate.source == "car" else ""
            target = staging / f"{index:02d}-{stem}{source}{extension}"
            target.write_bytes(data)
            print(
                f"  {target.name}\t{candidate.width}x{candidate.height}"
                f"\t{candidate.appearance}\t{candidate.label}",
                file=sys.stderr,
            )
        if not any(staging.iterdir()):
            raise IconError("none of the icon candidates could be decoded for review")
        review_dir = _candidate_review_dir(out)
        staging.rename(review_dir)
    return review_dir, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract an IPA icon, rendering Icon Composer sources or upgrading small icons when possible.",
        epilog=(
            "Pass --repo owner/repo, or save under an app folder with config.toml. "
            "GitHub API authentication uses GITHUB_TOKEN when set."
        ),
    )
    parser.add_argument("ipa", type=Path, help="path to an .ipa file")
    parser.add_argument("--out", type=Path, default=Path("icon.png"), help="output PNG (default: ./icon.png)")
    parser.add_argument("--repo", help="upstream GitHub repository (owner/repo); otherwise inferred from adjacent config.toml")
    parser.add_argument("--list", action="store_true", help="list IPA icon candidates and detect IconImageStack")
    parser.add_argument(
        "--appearance",
        choices=tuple(APPEARANCE_PREFERENCES),
        default="light",
        help="appearance to render or select (default: light)",
    )
    parser.add_argument(
        "--design-generation",
        type=int,
        choices=(26, 27),
        help="Icon Composer generation for rendering (default: ictool's current default)",
    )
    parser.add_argument("--force", action="store_true", help="overwrite the output file if it exists")
    args = parser.parse_args(argv)

    if args.repo and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("--repo must be written as owner/repo")

    try:
        app_name, candidates, has_icon_stack = find_icons_with_metadata(args.ipa)
        top_candidates = top_icon_candidates(candidates, args.appearance)
        best = top_candidates[0] if len(top_candidates) == 1 else None
        ambiguous = top_candidates if best is None else []
        if args.list:
            _report_candidates(candidates, best, args.appearance, ambiguous)
            if has_icon_stack:
                print("note: will try the matching repo .icon source when repo details are available", file=sys.stderr)
            return 0

        if best is None:
            top_candidates, duplicates = _collapse_identical_candidates(
                args.ipa, app_name, top_candidates
            )
            if duplicates:
                duplicate_ids = {id(candidate) for candidate in duplicates}
                candidates = [candidate for candidate in candidates if id(candidate) not in duplicate_ids]
                print(
                    f"note: collapsed {len(duplicates)} byte-identical top candidate(s)",
                    file=sys.stderr,
                )
                best = top_candidates[0] if len(top_candidates) == 1 else None
                ambiguous = top_candidates if best is None else []

        _report_candidates(candidates, best, args.appearance, ambiguous)
        if has_icon_stack:
            print("note: will try the matching repo .icon source when repo details are available", file=sys.stderr)

        out: Path = args.out
        if best is None:
            review_dir, skipped = _export_candidates(args.ipa, app_name, candidates, out)
            skipped_top = {id(candidate) for candidate in skipped} & {
                id(candidate) for candidate in ambiguous
            }
            if skipped_top:
                print(
                    f"error: {len(skipped_top)} top-ranked candidate(s) could not be decoded; "
                    "manual review is incomplete",
                    file=sys.stderr,
                )
                print(review_dir)
                return 1
            readable = len(candidates) - len(skipped)
            print(
                f"note: extracted {readable} readable candidate(s) to {review_dir}; "
                "choose the default icon manually",
                file=sys.stderr,
            )
            print(review_dir)
            return 2

        if out.exists() and not args.force:
            print(f"error: {out} already exists — pass --force to replace it", file=sys.stderr)
            return 1

        _, info = find_main_app(args.ipa)
        repo = args.repo or _configured_repo(out)
        token = os.environ.get("GITHUB_TOKEN")
        needs_repo = has_icon_stack or best.width < 1024 or best.height < 1024
        snapshot = None
        if needs_repo and repo:
            try:
                snapshot = _repo_snapshot(repo, token)
            except RepositoryError as exc:
                if has_icon_stack:
                    print(f"error: cannot inspect {repo}: {exc}; refusing to use the IPA's static stack raster", file=sys.stderr)
                    return 1
                print(f"warning: cannot inspect {repo}: {exc}; using the IPA icon", file=sys.stderr)
        elif needs_repo:
            message = (
                "IconImageStack requires a source repo; pass --repo owner/repo or use an output "
                "folder with config.toml"
                if has_icon_stack
                else "no upstream repo supplied or inferred; pass --repo owner/repo to search for a larger icon"
            )
            if has_icon_stack:
                print(f"error: {message}", file=sys.stderr)
                return 1
            print(f"note: {message}", file=sys.stderr)

        icon_data: bytes | None = None
        dimensions = (best.width, best.height)
        origin = (
            f"{app_name}.app/Assets.car: {best.name}"
            if best.source == "car"
            else f"{app_name}.app/{best.name}"
        )

        if has_icon_stack:
            if snapshot is None:
                print("error: IconImageStack has no readable source repo; refusing to use its IPA raster", file=sys.stderr)
                return 1
            root = _icon_source_root(snapshot, info, app_name)
            if root is None:
                print("note: no unambiguous matching .icon source; searching repo raster assets instead", file=sys.stderr)
            else:
                try:
                    rendered = _render_repo_icon(
                        snapshot,
                        root,
                        token,
                        args.appearance,
                        args.design_generation,
                    )
                    with Image.open(io.BytesIO(rendered)) as image:
                        image.load()
                        dimensions = image.size
                    icon_data = rendered
                    origin = f"{repo}:{root} (Icon Composer)"
                except (RepositoryError, OSError, ValueError) as exc:
                    print(f"note: {exc}; searching repo raster assets instead", file=sys.stderr)

            if icon_data is None:
                try:
                    repo_icon = _repository_raster(snapshot, _primary_icon_name(info), (0, 0), token)
                except RepositoryError as exc:
                    print(f"error: repository icon search failed: {exc}", file=sys.stderr)
                    return 1
                if repo_icon is None:
                    print(
                        "error: IconImageStack could not be rendered and no suitable raster icon was found in the repo; "
                        "the IPA's static raster was not used",
                        file=sys.stderr,
                    )
                    return 1
                icon_data, dimensions, repo_path = repo_icon
                origin = f"{repo}:{repo_path} (repo raster; IconImageStack render unavailable)"
        else:
            icon_data = read_icon(args.ipa, app_name, best)
            if dimensions[0] < 1024 or dimensions[1] < 1024:
                if snapshot is not None:
                    try:
                        upgraded = _repository_raster(snapshot, _primary_icon_name(info), dimensions, token)
                    except RepositoryError as exc:
                        print(f"note: repository raster search failed: {exc}", file=sys.stderr)
                        upgraded = None
                    if upgraded is not None:
                        icon_data, dimensions, repo_path = upgraded
                        origin = f"{repo}:{repo_path} (larger repo raster)"
                    else:
                        print("note: no larger square icon found in the repository", file=sys.stderr)
                else:
                    print("warning: extracted icon is below 1024x1024 and no repo lookup was available", file=sys.stderr)

        if dimensions[0] < 1024 or dimensions[1] < 1024:
            print(
                f"warning: best available icon is only {dimensions[0]}x{dimensions[1]} after source selection",
                file=sys.stderr,
            )
        if icon_data is None:
            print("error: no icon source produced image data", file=sys.stderr)
            return 1

        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(icon_data)
        appearance_label = APPEARANCE_LABELS.get(best.appearance, best.appearance)
        print(
            f"wrote {out} ({dimensions[0]}x{dimensions[1]}, appearance={appearance_label}, "
            f"from {origin})",
            file=sys.stderr,
        )
        if best.source == "file" and not best.name.lower().endswith(".png") and origin.startswith(f"{app_name}.app/"):
            print(
                f"note: {best.name} is not a PNG — the bytes were copied as-is, so "
                f"{out} keeps that format despite its name",
                file=sys.stderr,
            )
        print(out)
    except IpaError as exc:
        print(f"error: {args.ipa}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
