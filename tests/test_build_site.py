import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build_site


class LocalDisplayImageTests(unittest.TestCase):
    def test_catalog_and_details_name_local_staged_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in (
                "assets/logo.webp",
                "apps/Sample/icon.png",
                "apps/Sample/images/home.webp",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"image")

            raw_base = "https://raw.githubusercontent.com/owner/repo/refs/heads/main/"
            source = {
                "name": "AltGallery",
                "iconURL": raw_base + "assets/logo.webp",
                "apps": [
                    {
                        "bundleIdentifier": "org.example.Sample",
                        "name": "Sample",
                        "iconURL": raw_base + "apps/Sample/icon.png",
                        "screenshots": [raw_base + "apps/Sample/images/home.webp"],
                        "versions": [{"version": "1.0", "localizedDescription": "Notes"}],
                    }
                ],
            }
            # The icon's source is still .png in the metadata, while staging
            # emitted its WebP copy. The other images keep their existing paths.
            staged = {"apps/Sample/icon.png": "apps/Sample/icon.webp"}
            with patch.object(build_site, "REPO_ROOT", root):
                localized = build_site.localize_display_images(source, raw_base, staged)
                catalog, details = build_site.build_web_catalog(localized)

            self.assertEqual(localized["iconURL"], "media/assets/logo.webp")
            self.assertEqual(catalog["apps"][0]["iconURL"], "media/apps/Sample/icon.webp")
            detail_path = "app-details/org.example.Sample.json"
            self.assertNotIn("detailURL", catalog["apps"][0])
            self.assertIn(detail_path, details)
            detail = details[detail_path]
            self.assertEqual(detail["screenshots"], ["media/apps/Sample/images/home.webp"])
            self.assertEqual(source["apps"][0]["iconURL"], raw_base + "apps/Sample/icon.png")

    def test_external_and_missing_images_keep_their_original_urls(self):
        raw_base = "https://raw.githubusercontent.com/owner/repo/refs/heads/main/"
        external = "https://example.com/icon.webp"
        missing = raw_base + "apps/Missing/icon.webp"
        source = {"iconURL": external, "apps": [{"iconURL": missing}]}
        with patch.object(build_site, "REPO_ROOT", Path("/nonexistent")):
            localized = build_site.localize_display_images(source, raw_base, {})
        self.assertEqual(localized["iconURL"], external)
        self.assertEqual(localized["apps"][0]["iconURL"], missing)

    def test_already_sized_webp_skips_reencoding(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "small.webp"
            Image.new("RGB", (128, 128), "blue").save(path, "WEBP")
            self.assertIsNone(build_site.optimized_bytes("icon", path))


if __name__ == "__main__":
    unittest.main()
