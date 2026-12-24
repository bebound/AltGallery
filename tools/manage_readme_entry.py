#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Add or update an app in both README catalogs at its display-name position.

Usage (from the repository root):
  uv run tools/manage_readme_entry.py <AppName> [OPTIONS]
  For an existing entry, add --update-existing --old-app-folder <OldName>.

The app name, icon path, and default link come from apps/<AppName>/config.toml
and the icon file. Existing entries are not reordered; update mode replaces the
old entry and reinserts it according to the new display name.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import tomllib
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
APPS_DIR = ROOT / "apps"
README_FILES = (
    (ROOT / "README.md", "## Available Apps"),
    (ROOT / "README_CN.md", "## 可用应用"),
)
ICON_EXTENSIONS = (".webp", ".png", ".jpg", ".jpeg")
APP_HEADING_RE = re.compile(r'^###\s+.*?<a\b[^>]*>(.*?)</a>', re.IGNORECASE)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("app_name", help="app folder under apps/ (for example, MyApp)")
    parser.add_argument(
        "--readme-description",
        required=True,
        help="one-line description for README.md, in the app's own language",
    )
    parser.add_argument(
        "--readme-cn-description",
        required=True,
        help="one-line Chinese description for README_CN.md",
    )
    parser.add_argument(
        "--url",
        help="link for the app name (defaults to [source].website, then the GitHub repo)",
    )
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="replace the existing README entry instead of adding a new one",
    )
    parser.add_argument(
        "--old-app-folder",
        help="old apps/ folder name used to locate the entry in update mode",
    )
    parser.add_argument("--dry-run", action="store_true", help="show placement without writing")
    return parser.parse_args()


def validate_folder_name(folder_name: str) -> None:
    if Path(folder_name).name != folder_name or folder_name in {".", ".."}:
        raise ValueError("app folder must be a single folder name under apps/")


def folder_path_prefixes(folder_name: str) -> tuple[str, ...]:
    validate_folder_name(folder_name)
    raw = f"apps/{folder_name}/"
    encoded = quote(raw, safe="/!$&'()*+,;=:@-._~")
    return (raw,) if raw == encoded else (raw, encoded)


def load_app(app_folder: str, url_override: str | None) -> tuple[str, str, str]:
    validate_folder_name(app_folder)

    app_dir = APPS_DIR / app_folder
    config_path = app_dir / "config.toml"
    if not config_path.is_file():
        raise ValueError(f"missing app config: {config_path.relative_to(ROOT)}")

    with config_path.open("rb") as stream:
        config = tomllib.load(stream)

    name = config.get("app", {}).get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"[app].name is missing or empty in {config_path.relative_to(ROOT)}")
    name = name.strip()

    icons = [app_dir / f"icon{extension}" for extension in ICON_EXTENSIONS]
    icons = [path for path in icons if path.is_file()]
    if len(icons) != 1:
        found = ", ".join(path.name for path in icons) or "none"
        raise ValueError(
            f"expected exactly one supported icon file in "
            f"{app_dir.relative_to(ROOT)}; found {found}"
        )
    icon_path = quote(f"apps/{app_folder}/{icons[0].name}", safe="/!$&'()*+,;=:@-._~")

    source = config.get("source", {})
    github_repo = config.get("github", {}).get("repo")
    url = url_override or source.get("website")
    if not url and isinstance(github_repo, str) and github_repo.strip():
        url = f"https://github.com/{github_repo.strip()}"
    if not isinstance(url, str) or not url.strip():
        raise ValueError("pass --url or set [source].website / [github].repo in config.toml")
    url = url.strip()
    parsed_url = urlsplit(url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError(f"app link must be an absolute http(s) URL: {url!r}")

    return name, icon_path, url


def clean_description(description: str, option: str) -> str:
    cleaned = description.strip()
    if not cleaned:
        raise ValueError(f"{option} must not be empty")
    if "\n" in cleaned or "\r" in cleaned:
        raise ValueError(f"{option} must be a single line")
    return cleaned


def section_bounds(lines: list[str], expected_heading: str, path: Path) -> tuple[int, int]:
    starts = [
        index
        for index, line in enumerate(lines)
        if line.rstrip("\r\n") == expected_heading
    ]
    if len(starts) != 1:
        raise ValueError(
            f"expected one {expected_heading!r} section in "
            f"{path.relative_to(ROOT)}; found {len(starts)}"
        )
    start = starts[0]
    end = next(
        (
            index
            for index in range(start + 1, len(lines))
            if re.match(r"^##\s", lines[index])
        ),
        len(lines),
    )
    return start, end


def app_headings(lines: list[str], start: int, end: int, path: Path) -> list[tuple[int, str, str]]:
    entries: list[tuple[int, str, str]] = []
    for index in range(start + 1, end):
        line = lines[index]
        if not line.startswith("### "):
            continue
        match = APP_HEADING_RE.match(line.rstrip("\r\n"))
        if not match:
            raise ValueError(f"cannot parse app heading in {path.relative_to(ROOT)}:{index + 1}")
        display_name = html.unescape(match.group(1)).strip()
        entries.append((index, display_name, line))
    return entries


def insert_entry(
    text: str,
    path: Path,
    section_heading: str,
    app_folder: str,
    app_name: str,
    icon_path: str,
    url: str,
    description: str,
) -> tuple[str, str | None]:
    lines = text.splitlines(keepends=True)
    start, end = section_bounds(lines, section_heading, path)
    entries = app_headings(lines, start, end, path)

    name_key = app_name.casefold()
    folder_prefixes = folder_path_prefixes(app_folder)
    for _, existing_name, heading in entries:
        if existing_name.casefold() == name_key or any(
            prefix in heading for prefix in folder_prefixes
        ):
            raise ValueError(f"{app_name!r} already has an entry in {path.relative_to(ROOT)}")

    before: str | None = None
    insertion_index = end
    for index, existing_name, _ in entries:
        if existing_name.casefold() > name_key:
            insertion_index = index
            before = existing_name
            break

    escaped_name = html.escape(app_name, quote=True)
    escaped_url = html.escape(url, quote=True)
    heading = (
        f'### <img src="{icon_path}" alt="{escaped_name} icon" width="24" align="top"> '
        f'<a href="{escaped_url}">{escaped_name}</a>\n'
    )
    block = heading + description + "\n\n"
    lines[insertion_index:insertion_index] = [block]
    return "".join(lines), before


def remove_existing_entry(
    text: str,
    path: Path,
    section_heading: str,
    old_app_folder: str,
) -> tuple[str, str]:
    lines = text.splitlines(keepends=True)
    start, end = section_bounds(lines, section_heading, path)
    entries = app_headings(lines, start, end, path)
    prefixes = folder_path_prefixes(old_app_folder)
    matches = [
        entry
        for entry in entries
        if any(prefix in entry[2] for prefix in prefixes)
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected one README entry using apps/{old_app_folder}/ in "
            f"{path.relative_to(ROOT)}; found {len(matches)}"
        )

    entry_index, old_display_name, _ = matches[0]
    next_entry_index = next(
        (index for index, _, _ in entries if index > entry_index),
        end,
    )
    description_index = entry_index + 1
    if description_index >= next_entry_index or not lines[description_index].strip():
        raise ValueError(
            f"README entry for apps/{old_app_folder}/ has no one-line description "
            f"in {path.relative_to(ROOT)}"
        )
    if any(line.strip() for line in lines[description_index + 1 : next_entry_index]):
        raise ValueError(
            f"README entry for apps/{old_app_folder}/ has unexpected extra content "
            f"in {path.relative_to(ROOT)}"
        )

    del lines[entry_index:next_entry_index]
    return "".join(lines), old_display_name


def main() -> int:
    args = parse_args()
    try:
        if args.old_app_folder and not args.update_existing:
            raise ValueError("--old-app-folder requires --update-existing")
        old_app_folder = args.old_app_folder or args.app_name
        if args.update_existing:
            validate_folder_name(old_app_folder)

        app_name, icon_path, url = load_app(args.app_name, args.url)
        description = clean_description(args.readme_description, "--readme-description")
        description_cn = clean_description(args.readme_cn_description, "--readme-cn-description")

        readmes = [
            (path, heading, path.read_text(encoding="utf-8"))
            for path, heading in README_FILES
        ]
        original_sections = []
        for path, heading, text in readmes:
            lines = text.splitlines(keepends=True)
            start, end = section_bounds(lines, heading, path)
            original_sections.append((path, heading, text, app_headings(lines, start, end, path)))

        english_names = [name for _, name, _ in original_sections[0][3]]
        chinese_names = [name for _, name, _ in original_sections[1][3]]
        if english_names != chinese_names:
            raise ValueError(
                "Available Apps headings are not in the same order "
                "in both README files"
            )

        removed_names = []
        if args.update_existing:
            replaced_readmes = []
            for path, heading, text, _ in original_sections:
                text, old_display_name = remove_existing_entry(
                    text,
                    path,
                    heading,
                    old_app_folder,
                )
                replaced_readmes.append((path, heading, text))
                removed_names.append(old_display_name)
            if removed_names[0] != removed_names[1]:
                raise ValueError("the old app names differ between README files")
            readmes = replaced_readmes
        else:
            readmes = [(path, heading, text) for path, heading, text, _ in original_sections]

        parsed_sections = []
        for path, heading, text in readmes:
            lines = text.splitlines(keepends=True)
            start, end = section_bounds(lines, heading, path)
            parsed_sections.append((path, heading, text, app_headings(lines, start, end, path)))

        english_names = [name for _, name, _ in parsed_sections[0][3]]
        chinese_names = [name for _, name, _ in parsed_sections[1][3]]
        if english_names != chinese_names:
            raise ValueError(
                "Available Apps headings are not in the same order "
                "in both README files"
            )

        updated = []
        placements = []
        descriptions = (description, description_cn)
        for (path, heading, text, _), entry_description in zip(parsed_sections, descriptions):
            new_text, before = insert_entry(
                text,
                path,
                heading,
                args.app_name,
                app_name,
                icon_path,
                url,
                entry_description,
            )
            updated.append((path, new_text))
            placements.append(before)

        if placements[0] != placements[1]:
            raise ValueError("computed README insertion positions differ between languages")

        position = (
            f"before {placements[0]}"
            if placements[0]
            else "at the end of Available Apps"
        )
        if args.dry_run:
            if args.update_existing:
                print(
                    f"Would update {removed_names[0]!r} as {app_name!r} in both "
                    f"README files {position}."
                )
            else:
                print(f"Would add {app_name!r} to both README files {position}.")
            return 0

        for path, new_text in updated:
            path.write_text(new_text, encoding="utf-8")
        if args.update_existing:
            print(
                f"Updated {removed_names[0]!r} as {app_name!r} in both "
                f"README files {position}."
            )
        else:
            print(f"Added {app_name!r} to README.md and README_CN.md {position}.")
        return 0
    except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
