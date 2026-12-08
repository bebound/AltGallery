import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import render_icon
from render_icon import IconRenderError, build_command, find_ictool, render_icon as render, rendition_for


class RenditionMappingTests(unittest.TestCase):
    def test_appearance_maps_to_composer_renditions(self):
        self.assertEqual(rendition_for("light"), "Default")
        self.assertEqual(rendition_for("dark"), "Dark")
        self.assertEqual(rendition_for("tinted"), "TintedDark")

    def test_unknown_appearance_is_rejected(self):
        with self.assertRaises(IconRenderError):
            rendition_for("clear")

    def test_command_uses_native_renderer_arguments(self):
        command = build_command(
            Path("/Xcode/ictool"),
            Path("source.icon"),
            Path("out.png"),
            "dark",
            26,
        )
        self.assertEqual(command[:3], ["/Xcode/ictool", "source.icon", "--export-image"])
        self.assertEqual(command[command.index("--rendition") + 1], "Dark")
        self.assertEqual(command[command.index("--design-generation") + 1], "26")
        self.assertEqual(command[command.index("--width") + 1], "512")
        self.assertEqual(command[command.index("--scale") + 1], "2")

    def test_design_generation_is_omitted_by_default(self):
        command = build_command(
            Path("/Xcode/ictool"), Path("source.icon"), Path("out.png"), "light", None
        )
        self.assertNotIn("--design-generation", command)

    def test_non_macos_reports_native_dependency(self):
        with patch.object(render_icon.sys, "platform", "linux"):
            with self.assertRaisesRegex(IconRenderError, "requires macOS and Xcode"):
                find_ictool()


class RenderOutputTests(unittest.TestCase):
    def _source(self, root: Path) -> Path:
        source = root / "DuskJade.icon"
        source.mkdir()
        (source / "icon.json").write_text("{}", encoding="utf-8")
        return source

    def test_existing_output_is_not_overwritten_without_force(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self._source(root)
            output = root / "icon.png"
            output.write_bytes(b"keep")
            with patch.object(render_icon, "find_ictool") as find:
                with self.assertRaisesRegex(IconRenderError, "already exists"):
                    render(source, output)
            find.assert_not_called()
            self.assertEqual(output.read_bytes(), b"keep")

    def test_successful_render_writes_native_output_atomically(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self._source(root)
            output = root / "out" / "icon.png"

            def fake_ictool(command, capture_output, text):
                self.assertTrue(capture_output)
                self.assertTrue(text)
                png_path = Path(command[command.index("--output-file") + 1])
                png_path.write_bytes(b"rendered png")
                return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

            with patch.object(render_icon, "find_ictool", return_value=Path("/xcode/ictool")):
                with patch.object(render_icon.subprocess, "run", side_effect=fake_ictool) as run:
                    result = render(source, output, appearance="dark", design_generation=27)

            self.assertEqual(result, output)
            self.assertEqual(output.read_bytes(), b"rendered png")
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--rendition") + 1], "Dark")
            self.assertEqual(command[command.index("--design-generation") + 1], "27")
            self.assertFalse(any(root.glob("out/.render-icon-*")))

    def test_ictool_failure_does_not_create_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self._source(root)
            output = root / "icon.png"
            failed = subprocess.CompletedProcess(["ictool"], 1, stdout="", stderr="bad source")
            with patch.object(render_icon, "find_ictool", return_value=Path("/xcode/ictool")):
                with patch.object(render_icon.subprocess, "run", return_value=failed):
                    with self.assertRaisesRegex(IconRenderError, "bad source"):
                        render(source, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
