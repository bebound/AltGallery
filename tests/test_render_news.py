import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import render_news


class DefaultColorTests(unittest.TestCase):
    def test_defaults_use_config_tints_and_icon_palette(self):
        colors = render_news.derive_default_colors(
            "#0084ff", "#FF5500", "#4488CC"
        )

        background = render_news.derive_light_background("#4488CC")
        bg_mid, bg_dark = render_news.derive_bg_stops(background)
        self.assertEqual(colors["tint"], "#0084FF")
        self.assertEqual(colors["tint_alt"], "#FF5500")
        self.assertEqual(colors["background"], background)
        self.assertEqual(colors["bg_mid"], bg_mid)
        self.assertEqual(colors["bg_dark"], bg_dark)
        self.assertEqual(colors["text_color"], render_news.auto_text_color(background))
        self.assertEqual(colors["tagline_color"], render_news.derive_tagline_color(background))

    def test_missing_source_tint_falls_back_to_app_tint_and_dark_background(self):
        colors = render_news.derive_default_colors("#0084FF", None, None)

        self.assertEqual(colors["tint_alt"], "#0084FF")
        self.assertEqual(colors["background"], render_news.derive_background("#0084FF"))


class DefaultColorCommentTests(unittest.TestCase):
    def test_appends_commented_defaults_without_pinning_them(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "news.toml"
            path.write_text('name = "Example"\ntagline = "Reader"\n', encoding="utf-8")
            defaults = render_news.derive_default_colors("#0084FF", None, None)

            render_news.write_default_color_comments(path, defaults)
            rendered = path.read_text(encoding="utf-8")
            parsed = tomllib.loads(rendered)

            self.assertEqual(parsed["name"], "Example")
            self.assertEqual(parsed["tagline"], "Reader")
            self.assertEqual(parsed["colors"], {})
            self.assertIn('# tint = "#0084FF"', rendered)
            self.assertIn(render_news._COLOR_DEFAULT_START, rendered)
            self.assertIn(render_news._COLOR_DEFAULT_END, rendered)

    def test_refreshes_comments_but_preserves_explicit_color_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "news.toml"
            path.write_text(
                'name = "Example"\n\n'
                '# Color notes. Shown values are the current result.\n'
                '[colors]\n'
                'tint = "#123456"\n'
                '# tint = "#AAAAAA"  # stale generated default\n'
                '# background = "#BBBBBB"  # stale generated default\n',
                encoding="utf-8",
            )
            defaults = render_news.derive_default_colors("#0084FF", None, None)

            render_news.write_default_color_comments(path, defaults)
            first = path.read_text(encoding="utf-8")
            parsed = tomllib.loads(first)
            self.assertEqual(parsed["colors"]["tint"], "#123456")
            self.assertIn('# tint = "#0084FF"', first)
            self.assertIn('# background = "' + defaults["background"] + '"', first)
            self.assertNotIn("stale generated default", first)
            self.assertIn("auto-derived defaults", first)

            render_news.write_default_color_comments(path, defaults)
            self.assertEqual(path.read_text(encoding="utf-8"), first)

            refreshed = dict(defaults, tint="#112233")
            render_news.write_default_color_comments(path, refreshed)
            second = path.read_text(encoding="utf-8")
            self.assertIn('# tint = "#112233"', second)
            self.assertEqual(tomllib.loads(second)["colors"]["tint"], "#123456")
            self.assertEqual(second.count(render_news._COLOR_DEFAULT_START), 1)


if __name__ == "__main__":
    unittest.main()
