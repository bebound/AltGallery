#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["lzfse", "pillow>=12.3.0"]
# ///
"""Compare current IPA icons with the icons stored in this repository.

The scan mode reads each app's current IPA download URL from all-apps.json,
fetches the IPAs concurrently, and caches them outside the repository. Local
IPA paths can also be supplied for an offline comparison.

The score combines perceptual-hash similarity (65%) and normalized pixel
similarity (35%). It is a heuristic: low scores are candidates for manual
review, not proof that an icon changed.

Usage:
  uv run tools/compare_ipa_icons.py --scan
  uv run tools/compare_ipa_icons.py --scan --app Andarium
  uv run tools/compare_ipa_icons.py path/to/App.ipa another.ipa
  uv run tools/compare_ipa_icons.py --scan --threshold 90 --show-all
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import sys
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps

from ipa_icon import find_icons, read_icon, select_icon
from ipa_bundle_id import find_main_app

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "apps"
SOURCE_FILE = ROOT / "all-apps.json"
ICON_EXTENSIONS = (".webp", ".png", ".jpg", ".jpeg")
DEFAULT_CACHE = Path.home() / ".cache" / "altgallery" / "icon-compare"
IMAGE_SIZE = 128
DOWNLOAD_TIMEOUT = 90
MAX_REDIRECT_HOST_SUFFIXES = (".githubusercontent.com",)


@dataclass(frozen=True)
class Target:
    app: str
    bundle_id: str
    url: str | None = None
    ipa: Path | None = None
    icon: Path | None = None


@dataclass
class Result:
    app: str
    bundle_id: str
    ipa: str
    similarity: float
    phash_similarity: float
    pixel_similarity: float
    likely_changed: bool


def load_app_configs() -> dict[str, tuple[str, Path]]:
    """Return bundle ID -> (folder name, repository icon path)."""
    configs: dict[str, tuple[str, Path]] = {}
    for config_path in sorted(APP_DIR.glob("*/config.toml")):
        try:
            with config_path.open("rb") as stream:
                config = tomllib.load(stream)
            bundle_id = config.get("app", {}).get("bundle_identifier")
            if not isinstance(bundle_id, str) or not bundle_id:
                continue
            icon_path = next(
                (config_path.parent / f"icon{suffix}" for suffix in ICON_EXTENSIONS
                 if (config_path.parent / f"icon{suffix}").is_file()),
                None,
            )
            if icon_path is None:
                continue
            if bundle_id in configs:
                print(
                    f"warning: duplicate bundle identifier {bundle_id!r}; "
                    f"ignoring {config_path.parent.name}",
                    file=sys.stderr,
                )
                continue
            configs[bundle_id] = (config_path.parent.name, icon_path)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            print(f"warning: cannot read {config_path}: {exc}", file=sys.stderr)
    return configs


def load_scan_targets(configs: dict[str, tuple[str, Path]], app_filter: str | None) -> tuple[list[Target], list[str]]:
    """Join current catalog IPA URLs to local apps by bundle identifier."""
    if not SOURCE_FILE.is_file():
        raise RuntimeError(f"{SOURCE_FILE.name} is missing; generate the app sources first")
    try:
        source = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read {SOURCE_FILE}: {exc}") from exc

    source_apps = source.get("apps", [])
    by_bundle: dict[str, dict[str, Any]] = {}
    for entry in source_apps:
        if not isinstance(entry, dict):
            continue
        bundle_id = entry.get("bundleIdentifier")
        if isinstance(bundle_id, str):
            by_bundle[bundle_id] = entry

    targets: list[Target] = []
    skipped: list[str] = []
    for bundle_id, (app_name, icon_path) in configs.items():
        if app_filter and app_name.casefold() != app_filter.casefold():
            continue
        entry = by_bundle.get(bundle_id)
        if entry is None:
            skipped.append(f"{app_name}: no matching entry in all-apps.json")
            continue
        versions = entry.get("versions", [])
        ipa_url = next(
            (version.get("downloadURL") for version in versions
             if isinstance(version, dict)
             and isinstance(version.get("downloadURL"), str)
             and urllib.parse.urlparse(version["downloadURL"]).path.lower().endswith(".ipa")),
            None,
        ) if isinstance(versions, list) else None
        if not ipa_url:
            skipped.append(f"{app_name}: no IPA download URL in all-apps.json")
            continue
        parsed = urllib.parse.urlparse(ipa_url)
        if parsed.scheme != "https" or parsed.hostname != "github.com":
            skipped.append(f"{app_name}: refusing non-GitHub or non-HTTPS IPA URL")
            continue
        targets.append(Target(app_name, bundle_id, url=ipa_url, icon=icon_path))

    if app_filter and not any(t.app.casefold() == app_filter.casefold() for t in targets):
        if not any(app_name.casefold() == app_filter.casefold() for app_name, _ in configs.values()):
            raise RuntimeError(f"unknown app folder: {app_filter}")
    return targets, skipped


def _redirect_allowed(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ""
    return parsed.scheme == "https" and (
        host == "github.com" or any(host.endswith(suffix) for suffix in MAX_REDIRECT_HOST_SUFFIXES)
    )


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow GitHub's release-asset redirects, but no downgrade or other hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _redirect_allowed(newurl):
            raise urllib.error.URLError(f"refusing redirect to {newurl!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_ipa(target: Target, cache_dir: Path, max_bytes: int) -> tuple[Target, str | None]:
    """Download one IPA into the external cache, without unpacking it."""
    assert target.url is not None
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(target.url.encode("utf-8")).hexdigest()
    ipa_dir = cache_dir / digest
    ipa_dir.mkdir(exist_ok=True)
    destination = ipa_dir / "download.ipa"
    if destination.is_file() and destination.stat().st_size:
        return Target(target.app, target.bundle_id, target.url, destination, target.icon), None

    request = urllib.request.Request(
        target.url,
        headers={"User-Agent": "AltGallery-icon-comparison/1.0", "Accept": "application/octet-stream"},
    )
    opener = urllib.request.build_opener(SafeRedirectHandler())
    temp_name: str | None = None
    try:
        with opener.open(request, timeout=DOWNLOAD_TIMEOUT) as response:
            length = response.headers.get("Content-Length")
            if length and int(length) > max_bytes:
                return target, f"{target.app}: IPA is larger than the {max_bytes / 1024 / 1024:.0f} MiB limit"
            with tempfile.NamedTemporaryFile(prefix="download.", suffix=".part", dir=ipa_dir, delete=False) as out:
                temp_name = out.name
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        return target, f"{target.app}: download exceeded the {max_bytes / 1024 / 1024:.0f} MiB limit"
                    out.write(chunk)
        os.replace(temp_name, destination)
        return Target(target.app, target.bundle_id, target.url, destination, target.icon), None
    except (OSError, urllib.error.URLError, ValueError) as exc:
        return target, f"{target.app}: download failed: {exc}"
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def prepare_icon(image: Image.Image) -> Image.Image:
    """Fit icons to a common size and composite transparency over white."""
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    background.alpha_composite(rgba)
    return ImageOps.fit(background.convert("RGB"), (IMAGE_SIZE, IMAGE_SIZE), method=Image.Resampling.LANCZOS)


def _phash(image: Image.Image) -> int:
    """Compute a 63-bit perceptual hash using the low-frequency DCT terms."""
    size = 32
    gray = image.convert("L").resize((size, size), Image.Resampling.LANCZOS)
    pixels = list(gray.get_flattened_data())
    cosines = [
        [math.cos((2 * x + 1) * u * math.pi / (2 * size)) for x in range(size)]
        for u in range(8)
    ]
    coeffs: list[float] = []
    for v in range(8):
        for u in range(8):
            if u == 0 and v == 0:
                continue
            value = 0.0
            for y in range(size):
                row = y * size
                cy = cosines[v][y]
                for x in range(size):
                    value += pixels[row + x] * cosines[u][x] * cy
            coeffs.append(value)
    median = sorted(coeffs)[len(coeffs) // 2]
    result = 0
    for value in coeffs:
        result = (result << 1) | int(value > median)
    return result


def compare_images(repo_path: Path, ipa_png: bytes) -> tuple[float, float, float]:
    with Image.open(repo_path) as image:
        repo_image = prepare_icon(image)
    with Image.open(io.BytesIO(ipa_png)) as image:
        ipa_image = prepare_icon(image)

    hash_distance = (_phash(repo_image) ^ _phash(ipa_image)).bit_count()
    phash_similarity = 100.0 * (63 - hash_distance) / 63
    diff = ImageChops.difference(repo_image, ipa_image)
    mean_error = sum(sum(pixel) for pixel in diff.get_flattened_data()) / (IMAGE_SIZE * IMAGE_SIZE * 3)
    pixel_similarity = 100.0 * (1.0 - mean_error / 255.0)
    similarity = 0.65 * phash_similarity + 0.35 * pixel_similarity
    return similarity, phash_similarity, pixel_similarity


def compare_target(target: Target, threshold: float) -> Result:
    assert target.ipa is not None and target.icon is not None
    app_name, candidates = find_icons(target.ipa)
    selected = select_icon(candidates, "light")
    icon_data = read_icon(target.ipa, app_name, selected)
    similarity, phash_similarity, pixel_similarity = compare_images(target.icon, icon_data)
    return Result(
        app=target.app,
        bundle_id=target.bundle_id,
        ipa=str(target.ipa),
        similarity=similarity,
        phash_similarity=phash_similarity,
        pixel_similarity=pixel_similarity,
        likely_changed=similarity <= threshold,
    )


def compare_local_ipa(ipa: Path, configs: dict[str, tuple[str, Path]], app_filter: str | None, threshold: float) -> Result:
    _, info = find_main_app(ipa)
    bundle_id = str(info.get("CFBundleIdentifier", ""))
    if app_filter:
        match = next(
            ((name, icon) for name, icon in configs.values() if name.casefold() == app_filter.casefold()),
            None,
        )
        if match is None:
            raise RuntimeError(f"unknown app folder: {app_filter}")
        app_name, icon_path = match
        configured_bundle_id = next((bid for bid, value in configs.items() if value == match), None)
        if bundle_id and bundle_id != configured_bundle_id:
            print(f"warning: {ipa.name} bundle ID {bundle_id!r} does not match {app_name}", file=sys.stderr)
    else:
        match = configs.get(bundle_id)
        if match is None:
            raise RuntimeError(f"no repository app configured for IPA bundle ID {bundle_id!r}")
        app_name, icon_path = match
    target = Target(app_name, bundle_id, ipa=ipa, icon=icon_path)
    result = compare_target(target, threshold)
    result.ipa = str(ipa)
    return result


def print_report(results: list[Result], skipped: list[str], threshold: float, show_all: bool) -> None:
    ordered = sorted(results, key=lambda item: item.similarity)
    displayed = ordered if show_all else [item for item in ordered if item.likely_changed]
    if displayed:
        print(f"{'STATUS':<8} {'SIMILAR':>8} {'pHash':>8} {'Pixels':>8}  APP")
        for result in displayed:
            marker = "CHECK" if result.likely_changed else "OK"
            print(
                f"{marker:<8} {result.similarity:>7.1f}% {result.phash_similarity:>7.1f}% "
                f"{result.pixel_similarity:>7.1f}%  {result.app} ({result.bundle_id})"
            )
    elif results:
        print(f"No likely icon changes at or below {threshold:.1f}% similarity.")
    print(
        f"Compared {len(results)} IPA(s); {sum(r.likely_changed for r in results)} candidate(s) "
        f"at threshold <= {threshold:.1f}%."
    )
    if skipped:
        print(f"Skipped/failed: {len(skipped)}", file=sys.stderr)
        for item in skipped:
            print(f"  {item}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare IPA icons against this repository's app icons.",
        epilog=(
            "Similarity is a heuristic (65% perceptual hash, 35% normalized pixel similarity). "
            "A low score flags an app for manual review. Scan mode uses download URLs in all-apps.json."
        ),
    )
    parser.add_argument("ipas", nargs="*", type=Path, help="local IPA files; matched by bundle ID")
    parser.add_argument("--scan", action="store_true", help="download and compare the current IPA for every app in all-apps.json")
    parser.add_argument("--app", help="limit scan to an app folder, or force the repo app for local IPA input")
    parser.add_argument("--threshold", type=float, default=92.0, help="flag scores at or below this percent (default: 92)")
    parser.add_argument("--show-all", action="store_true", help="show all comparisons, not only potential changes")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON on stdout")
    parser.add_argument("--workers", type=int, default=4, help="parallel IPA downloads in scan mode (default: 4)")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help=f"IPA cache (default: {DEFAULT_CACHE})")
    parser.add_argument("--max-download-mb", type=int, default=512, help="skip IPAs larger than this (default: 512 MiB)")
    args = parser.parse_args(argv)

    if args.scan == bool(args.ipas):
        parser.error("choose either --scan or one or more local IPA paths")
    if not 0 <= args.threshold <= 100:
        parser.error("--threshold must be between 0 and 100")
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.max_download_mb < 1:
        parser.error("--max-download-mb must be at least 1")

    configs = load_app_configs()
    results: list[Result] = []
    skipped: list[str] = []

    if args.scan:
        try:
            targets, skipped = load_scan_targets(configs, args.app)
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if not targets:
            if args.json:
                print(json.dumps({
                    "threshold": args.threshold,
                    "compared": 0,
                    "candidates": 0,
                    "results": [],
                    "skipped": skipped,
                }, ensure_ascii=False, indent=2))
            else:
                print("No apps with matching IPA download URLs were found.", file=sys.stderr)
                for item in skipped:
                    print(f"  {item}", file=sys.stderr)
            return 1
        max_bytes = args.max_download_mb * 1024 * 1024
        ready: list[Target] = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(download_ipa, target, args.cache_dir, max_bytes): target for target in targets}
            for count, future in enumerate(as_completed(futures), start=1):
                try:
                    target, error = future.result()
                except Exception as exc:
                    target, error = futures[future], f"{futures[future].app}: download failed: {exc}"
                if error:
                    skipped.append(error)
                else:
                    ready.append(target)
                print(f"\rDownloaded/cached {count}/{len(targets)} IPA(s)", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
        for count, target in enumerate(ready, start=1):
            try:
                results.append(compare_target(target, args.threshold))
            except Exception as exc:
                skipped.append(f"{target.app}: cannot compare IPA: {exc}")
            print(f"\rCompared {count}/{len(ready)} IPA(s)", end="", file=sys.stderr, flush=True)
        if ready:
            print(file=sys.stderr)
    else:
        for ipa in args.ipas:
            try:
                if not ipa.is_file():
                    raise RuntimeError("file does not exist")
                results.append(compare_local_ipa(ipa, configs, args.app, args.threshold))
            except Exception as exc:
                skipped.append(f"{ipa}: {exc}")

    if args.json:
        print(json.dumps({
            "threshold": args.threshold,
            "compared": len(results),
            "candidates": sum(result.likely_changed for result in results),
            "results": [asdict(result) for result in sorted(results, key=lambda item: item.similarity)],
            "skipped": skipped,
        }, ensure_ascii=False, indent=2))
    else:
        print_report(results, skipped, args.threshold, args.show_all)
    return 1 if not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
