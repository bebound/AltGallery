#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Render a layered Apple Icon Composer .icon bundle to a PNG with ictool.

This uses the renderer bundled with Xcode's Icon Composer app. It is an
optional macOS/Xcode path for repositories that publish the original .icon
source bundle; tools/ipa_icon.py remains the portable fallback for IPA files.

Usage (uv reads the inline PEP 723 metadata):
  uv run tools/render_icon.py Source.icon --out apps/Foo/icon.png
  uv run tools/render_icon.py Source.icon --appearance dark --out /tmp/icon-dark.png
  uv run tools/render_icon.py Source.icon --design-generation 26 --out icon.png

Stdout is the output path alone; diagnostics go to stderr. Existing output files
are not overwritten unless --force is passed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


RENDITIONS = {
    "light": "Default",
    "dark": "Dark",
    "tinted": "TintedDark",
}
ICON_COMPOSER_RELATIVE_PATH = Path(
    "Applications/Icon Composer.app/Contents/Executables/ictool"
)


class IconRenderError(Exception):
    """A source icon cannot be rendered with the installed Apple tools."""


def rendition_for(appearance: str) -> str:
    """Map a user-facing appearance to an Icon Composer rendition name."""
    try:
        return RENDITIONS[appearance]
    except KeyError as exc:
        raise IconRenderError(f"unsupported appearance: {appearance}") from exc


def supports_icon_composer_cli(candidate: Path) -> bool:
    """Check that an ictool executable supports Icon Composer rendering."""
    try:
        result = subprocess.run(
            [str(candidate), "--help"],
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return "--export-image" in result.stdout + result.stderr


def find_ictool() -> Path:
    """Find Icon Composer's ictool in the active Xcode installation."""
    if sys.platform != "darwin":
        raise IconRenderError("rendering .icon bundles requires macOS and Xcode")

    developer_dir: Path | None = None
    try:
        result = subprocess.run(
            ["xcode-select", "-p"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass
    else:
        developer_dir = Path(result.stdout.strip())
        candidate = developer_dir.parent / ICON_COMPOSER_RELATIVE_PATH
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate

    on_path = shutil.which("ictool")
    if on_path:
        candidate = Path(on_path)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            if supports_icon_composer_cli(candidate):
                return candidate

    if developer_dir is None:
        raise IconRenderError(
            "cannot locate Xcode; install Xcode 26 or later and select it with xcode-select"
        )
    raise IconRenderError(
        f"Icon Composer's ictool was not found under the active Xcode ({developer_dir}) "
        "or as a compatible ictool on PATH; install Xcode 26 or later and select it with xcode-select"
    )


def build_command(
    ictool: Path,
    source: Path,
    output: Path,
    appearance: str,
    design_generation: int | None,
) -> list[str]:
    """Build an argument vector for ictool without invoking a shell."""
    command = [
        str(ictool),
        str(source),
        "--export-image",
        "--output-file",
        str(output),
        "--platform",
        "iOS",
        "--rendition",
        rendition_for(appearance),
        "--width",
        "512",
        "--height",
        "512",
        "--scale",
        "2",
    ]
    if design_generation is not None:
        command += ["--design-generation", str(design_generation)]
    return command


def render_icon(
    source: Path,
    output: Path,
    appearance: str = "light",
    design_generation: int | None = None,
    force: bool = False,
) -> Path:
    """Render an Icon Composer source and atomically create the output PNG."""
    if not source.is_dir() or not (source / "icon.json").is_file():
        raise IconRenderError(f"{source} is not an Icon Composer .icon bundle (missing icon.json)")
    if output.exists() and not force:
        raise IconRenderError(f"{output} already exists — pass --force to replace it")

    ictool = find_ictool()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".render-icon-", dir=output.parent) as temp_dir:
        temporary_png = Path(temp_dir) / "rendered.png"
        command = build_command(
            ictool,
            source,
            temporary_png,
            appearance,
            design_generation,
        )
        try:
            result = subprocess.run(command, capture_output=True, text=True)
        except OSError as exc:
            raise IconRenderError(f"could not start ictool: {exc}") from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            suffix = f": {detail}" if detail else ""
            raise IconRenderError(f"ictool failed with exit code {result.returncode}{suffix}")
        if not temporary_png.is_file():
            raise IconRenderError("ictool reported success but did not create a PNG")

        try:
            if force:
                os.replace(temporary_png, output)
            else:
                os.link(temporary_png, output)
        except FileExistsError as exc:
            raise IconRenderError(f"{output} already exists — pass --force to replace it") from exc
        except OSError as exc:
            raise IconRenderError(f"could not save {output}: {exc}") from exc

    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render a layered .icon bundle using Apple's Icon Composer renderer.",
        epilog="Stdout is the written path alone; diagnostics go to stderr.",
    )
    parser.add_argument("source", type=Path, help="path to the source .icon bundle directory")
    parser.add_argument("--out", type=Path, default=Path("icon.png"), help="output PNG (default: ./icon.png)")
    parser.add_argument(
        "--appearance",
        choices=tuple(RENDITIONS),
        default="light",
        help="rendition to render (default: light)",
    )
    parser.add_argument(
        "--design-generation",
        type=int,
        choices=(26, 27),
        help="Icon Composer design generation (default: ictool's current default)",
    )
    parser.add_argument("--force", action="store_true", help="overwrite the output file if it exists")
    args = parser.parse_args(argv)

    try:
        output = render_icon(
            args.source,
            args.out,
            appearance=args.appearance,
            design_generation=args.design_generation,
            force=args.force,
        )
    except IconRenderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    rendition = rendition_for(args.appearance)
    generation = (
        f", design generation {args.design_generation}"
        if args.design_generation is not None
        else ""
    )
    print(f"rendered {output} (rendition={rendition}{generation})", file=sys.stderr)
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
