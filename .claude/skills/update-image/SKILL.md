---
name: update-image
description: Refresh an existing AltGallery app after the user replaces its icon or screenshots by hand
---

# Updating an App's Images

Treat user-supplied replacement screenshots as the final set. Do not inspect
their dimensions or content, and do not search for alternatives.

Convert any raster icon or screenshots to WebP first. For a raster icon, pass
its actual filename to the converter:

```bash
uv run tools/to_webp.py apps/<AppName>/icon.<ext>
```

For screenshots, convert raster files recursively without passing Finder
metadata or other non-image files:

```bash
find apps/<AppName>/images -type f \
  \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.heic' -o -iname '*.tif' -o -iname '*.tiff' -o -iname '*.bmp' -o -iname '*.gif' \) \
  -exec uv run tools/to_webp.py {} +
```

Ensure `apps/<AppName>/images/` contains only the screenshots the user wants
to include, then synchronize the config from those WebP files:

```bash
uv run tools/update_screenshots.py <AppName>
```

This helper recursively includes every non-hidden WebP except `news.webp`,
uses the raw URL base from `[app].icon_url`, and rewrites only
`[app].screenshots`. It does not inspect image contents and errors if
non-news raster images remain. After the config changes, regenerate the app
source:

```bash
(cd apps/<AppName> && uvx altgen -c config.toml)
```

A screenshot-only update does **not** require editing `README.md` or rerendering
the promo image. `render_news.py` also refreshes generated color comments in
`news.toml`, so run it only when the icon, tagline, news colors, or other promo
content changes. If the icon changes, convert it before rendering news and
update the README icon path in both README files to the actual `.webp` file.
