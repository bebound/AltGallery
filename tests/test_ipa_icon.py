import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from ipa_icon import Candidate, _car_appearance, select_icon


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

    def test_single_legacy_candidate_works_for_each_appearance(self):
        icon = candidate("AppIcon.png", "neutral")
        for appearance in ("light", "dark", "tinted"):
            with self.subTest(appearance=appearance):
                self.assertIs(select_icon([icon], appearance), icon)

    def test_compiled_appearance_markers_are_recognized(self):
        self.assertEqual(_car_appearance("App1024_UIAppearanceAny_id.png"), "any")
        self.assertEqual(_car_appearance("App1024_UIAppearanceDark_id.png"), "dark")
        self.assertEqual(_car_appearance("App1024_ISAppearanceTintable_id.png"), "tinted")
        self.assertEqual(_car_appearance("AppIcon-1024.png"), "neutral")


if __name__ == "__main__":
    unittest.main()
