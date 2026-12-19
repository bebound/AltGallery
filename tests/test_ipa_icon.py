import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from ipa_icon import (
    Candidate,
    IconError,
    PNG_SIGNATURE,
    _car_appearance,
    _collapse_identical_candidates,
    _export_candidates,
    _matches_primary_icon_name,
    select_icon,
    top_icon_candidates,
)


def candidate(name: str, appearance: str, *, width: int = 1024, size: int = 100) -> Candidate:
    return Candidate(name, width, width, size, "car", appearance=appearance)


class AppearanceSelectionTests(unittest.TestCase):
    def test_light_prefers_any_over_larger_dark_variant(self):
        any_icon = candidate("brand-any", "any", size=10)
        dark_icon = candidate("brand-dark", "dark", size=1000)
        self.assertIs(select_icon([dark_icon, any_icon], "light"), any_icon)

    def test_dark_and_tinted_select_exact_appearance(self):
        any_icon = candidate("brand-any", "any")
        dark_icon = candidate("brand-dark", "dark")
        tinted_icon = candidate("brand-tinted", "tinted")
        candidates = [any_icon, dark_icon, tinted_icon]
        self.assertIs(select_icon(candidates, "dark"), dark_icon)
        self.assertIs(select_icon(candidates, "tinted"), tinted_icon)

    def test_dark_and_tinted_fall_back_to_any_then_neutral(self):
        any_icon = candidate("brand-any", "any")
        neutral_icon = candidate("legacy-icon", "neutral")
        self.assertIs(select_icon([neutral_icon, any_icon], "dark"), any_icon)
        self.assertIs(select_icon([neutral_icon], "tinted"), neutral_icon)

    def test_unrecognized_variants_use_legacy_global_rank(self):
        small = candidate("small", "other", width=512, size=1)
        large = candidate("large", "other", width=1024, size=1)
        self.assertIs(select_icon([small, large], "light"), large)

    def test_canonical_1024_rendition_beats_generic_larger_icon(self):
        canonical = candidate("App-Icon-1024x1024_1x.png", "neutral")
        larger = candidate("OtherIcon.png", "neutral", width=2048)
        self.assertIs(select_icon([larger, canonical], "light"), canonical)

    def test_primary_metadata_beats_canonical_filename(self):
        canonical = candidate("App-Icon-1024x1024_1x.png", "neutral")
        primary = Candidate("BrandIcon.png", 512, 512, 1, "file", is_primary=True)
        self.assertIs(select_icon([canonical, primary], "light"), primary)

    def test_equal_top_candidates_are_reported_as_ambiguous(self):
        first = candidate("BrandOneIcon.png", "neutral", size=10)
        second = candidate("BrandTwoIcon.png", "neutral", size=900)
        self.assertEqual(top_icon_candidates([first, second], "light"), [first, second])

    def test_single_legacy_candidate_works_for_each_appearance(self):
        icon = candidate("AppIcon.png", "neutral")
        for appearance in ("light", "dark", "tinted"):
            with self.subTest(appearance=appearance):
                self.assertIs(select_icon([icon], appearance), icon)

    def test_primary_name_matches_rendition_suffix_but_not_alternate_set(self):
        self.assertTrue(_matches_primary_icon_name("App-Icon-1024x1024_1x.png", "AppIcon"))
        self.assertFalse(_matches_primary_icon_name("AppIconAlternate-1024x1024_1x.png", "AppIcon"))

    def test_compiled_appearance_markers_are_recognized(self):
        self.assertEqual(_car_appearance("App1024_UIAppearanceAny_id.png"), "any")
        self.assertEqual(_car_appearance("App1024_UIAppearanceDark_id.png"), "dark")
        self.assertEqual(_car_appearance("App1024_ISAppearanceTintable_id.png"), "tinted")
        self.assertEqual(_car_appearance("AppIcon-1024.png"), "neutral")


class CandidateExportTests(unittest.TestCase):
    def test_identical_tied_candidates_collapse_but_unreadable_candidate_remains(self):
        first = Candidate("FirstIcon.png", 1024, 1024, 1, "car", offset=10)
        duplicate = Candidate("DuplicateIcon.png", 1024, 1024, 1, "car", offset=20)
        unreadable = Candidate("UnreadableIcon.png", 1024, 1024, 1, "car", offset=30)
        with patch(
            "ipa_icon.read_icon",
            side_effect=[b"same-image", b"same-image", IconError("bad rendition")],
        ):
            unique, duplicates = _collapse_identical_candidates(
                Path("fake.ipa"), "App", [first, duplicate, unreadable]
            )
        self.assertEqual(unique, [first, unreadable])
        self.assertEqual(duplicates, [duplicate])

    def test_distinct_tied_candidates_remain_ambiguous(self):
        first = Candidate("FirstIcon.png", 1024, 1024, 1, "car", offset=10)
        second = Candidate("SecondIcon.png", 1024, 1024, 1, "car", offset=20)
        with patch("ipa_icon.read_icon", side_effect=[b"image-one", b"image-two"]):
            unique, duplicates = _collapse_identical_candidates(
                Path("fake.ipa"), "App", [first, second]
            )
        self.assertEqual(unique, [first, second])
        self.assertEqual(duplicates, [])

    def test_review_export_skips_an_unreadable_lower_ranked_candidate(self):
        broken = Candidate("AboutIcon.png", 512, 512, 1, "car", offset=10)
        readable = Candidate("AppIcon.png", 1024, 1024, 1, "car", offset=20)

        def read_candidate(_ipa, _app_name, candidate):
            if candidate is broken:
                raise IconError("bad rendition")
            return PNG_SIGNATURE + b"valid test bytes"

        with tempfile.TemporaryDirectory() as temporary:
            with patch("ipa_icon.read_icon", side_effect=read_candidate):
                review_dir, skipped = _export_candidates(
                    Path("fake.ipa"), "App", [broken, readable], Path(temporary) / "icon.png"
                )
            self.assertEqual(skipped, [broken])
            self.assertEqual(
                [path.name for path in review_dir.iterdir()],
                ["02-AppIcon-assets-car.png"],
            )


if __name__ == "__main__":
    unittest.main()
