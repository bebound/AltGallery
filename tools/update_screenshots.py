#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Synchronize an app's AltStore screenshot URLs with its local WebP images.

Usage (from the repository root):
  uv run tools/update_screenshots.py <AppName>

Every non-news WebP under apps/<AppName>/images/ is included, recursively.
Raster screenshots must be converted to WebP before running this script.
"""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
RASTER_EXTENSIONS = {".avif", ".bmp", ".gif", ".heic", ".jpeg", ".jpg", ".png", ".tif", ".tiff"}
SCREENSHOTS_PATTERN = re.compile(r"(?m)^screenshots[ \t]*=[ \t]*\[[^\]]*\][ \t]*(?:#.*)?")


def screenshot_paths(images_dir: Path) -> list[Path]:
    files = sorted(
        (path for path in images_dir.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(images_dir).as_posix().casefold(),
    )
    raster_files = [
        path
        for path in files
        if path.suffix.casefold() in RASTER_EXTENSIONS and path.stem.casefold() != "news"
        and not any(part.startswith(".") for part in path.relative_to(images_dir).parts)
    ]
    if raster_files:
        names = ", ".join(path.relative_to(images_dir).as_posix() for path in raster_files)
        raise ValueError(f"Convert raster screenshots to WebP first: {names}")

    return [
        path
        for path in files
        if path.suffix.casefold() == ".webp"
        and path.stem.casefold() != "news"
        and not any(part.startswith(".") for part in path.relative_to(images_dir).parts)
    ]


def raw_screenshot_url(icon_url: str, app_name: str, relative_path: str) -> str:
    parsed = urlsplit(icon_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("[app].icon_url must be an absolute HTTP(S) URL")

    parts = parsed.path.split("/")
    app_index = next(
        (
            index
            for index in range(len(parts) - 1)
            if parts[index] == "apps" and unquote(parts[index + 1]) == app_name
        ),
        None,
    )
    if app_index is None:
        raise ValueError(
            f"[app].icon_url must contain /apps/{app_name}/ so screenshot URLs can use the same raw host"
        )

    apps_path = "/".join(parts[: app_index + 1])
    app_segment = quote(app_name, safe="-._~")
    image_segment = quote(relative_path, safe="/-._~")
    image_path = f"{apps_path}/{app_segment}/images/{image_segment}"
    return urlunsplit((parsed.scheme, parsed.netloc, image_path, "", ""))


def replace_screenshots(config_text: str, urls: list[str]) -> str:
    table_match = re.search(r"(?m)^\[app\][ \t]*(?:\r?\n|$)", config_text)
    if table_match is None:
        raise ValueError("config.toml has no [app] table")

    body_start = table_match.end()
    next_table = re.search(r"(?m)^\[[^\]]+\][ \t]*(?:#.*)?$", config_text[body_start:])
    body_end = body_start + next_table.start() if next_table else len(config_text)
    app_body = config_text[body_start:body_end]

    lines = ["screenshots = ["]
    lines.extend(f"  {json.dumps(url, ensure_ascii=False)}," for url in urls)
    lines.append("]")
    assignment = "\n".join(lines)

    match = SCREENSHOTS_PATTERN.search(app_body)
    if match:
        app_body = app_body[: match.start()] + assignment + app_body[match.end() :]
    else:
        icon_match = re.search(r"(?m)^icon_url[ \t]*=[^\r\n]*(?:\r?\n|$)", app_body)
        if icon_match is None:
            raise ValueError("[app] has neither screenshots nor icon_url to anchor the new setting")
        app_body = app_body[: icon_match.end()] + assignment + "\n" + app_body[icon_match.end() :]

    updated = config_text[:body_start] + app_body + config_text[body_end:]
    tomllib.loads(updated)
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app_name", help="folder name under apps/")
    args = parser.parse_args()

    app_dir = ROOT / "apps" / args.app_name
    config_path = app_dir / "config.toml"
    images_dir = app_dir / "images"
    if not config_path.is_file():
        parser.error(f"missing config: {config_path.relative_to(ROOT)}")
    if not images_dir.is_dir():
        parser.error(f"missing images directory: {images_dir.relative_to(ROOT)}")

    try:
        config_text = config_path.read_text(encoding="utf-8")
        config = tomllib.loads(config_text)
        icon_url = config["app"]["icon_url"]
        paths = screenshot_paths(images_dir)
        urls = [
            raw_screenshot_url(
                icon_url,
                args.app_name,
                path.relative_to(images_dir).as_posix(),
            )
            for path in paths
        ]
        updated = replace_screenshots(config_text, urls)
    except (KeyError, OSError, tomllib.TOMLDecodeError, ValueError) as exc:
        parser.error(str(exc))

    config_path.write_text(updated, encoding="utf-8")
    print(f"Updated {config_path.relative_to(ROOT)} with {len(urls)} screenshot(s).")
    for path in paths:
        print(f"  {path.relative_to(app_dir).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
