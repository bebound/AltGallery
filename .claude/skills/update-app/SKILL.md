---
name: update-app
description: Handle a repo migration or app rename for an app already in AltGallery. The user supplies the existing app folder name and the new repo URL; Claude moves the folder with git mv (preserving history), re-extracts the project metadata from the new repo (AltStore source / README / release ipa — description, subtitle, bundle id, developer, icon, screenshots), converts the icon and screenshots to WebP before re-rendering news, re-checks the tag/filename-derived version against the release ipa (version_source = ipa when they differ), updates config.toml (repo, URLs, tint, min_os_version, asset_pattern), deletes and rewrites news.toml from the template when the icon changed (none of the old color pins survive the new artwork) or updates it in place when it did not, always re-renders images/news.webp, regenerates apps.json, and updates the README entry. Use when an app's GitHub repo moves to a new owner/repo, the app is renamed, or both.
---

# Updating an App: Repo Migration or Rename

An app already in the gallery changed its GitHub repo (new owner, new repo
name, or both) and possibly its display name. The goal is to migrate the
existing folder in git — keeping its history — and then refresh every piece of
metadata from the **new** repo, exactly as `/add-app` would extract it for a
new app.

This skill only covers what differs from `/add-app`; the shared details
(extracting fields from an AltStore source, reading a bundle id / icon from an
ipa, tint sampling, news rendering) are in that skill and in AGENTS.md.

## Inputs

Ask for whichever is missing before touching the tree:

- **Old app name** — the existing folder under `apps/` (e.g. `PiliPlus`),
  case-sensitive.
- **New repo URL** — `https://github.com/<owner>/<repo>` (a bare `owner/repo`
  is fine).

Then confirm the folder exists:

```bash
ls -d apps/<OldName>
```

If it is not there, list `apps/` and match case-insensitively — never guess
which app was meant.

## Procedure

1. **Resolve the new name**

   Read the new repo's metadata first:

   ```bash
   curl -sL "https://api.github.com/repos/<owner>/<repo>" \
     | jq '{full_name, default_branch, description, homepage, archived}'
   ```

   Derive the display name, in this order:
   1. `apps[0].name` from the new repo's own AltStore source (locate it the
      same way as `/add-app` step 2 — README JSON links, `altstore/` folder,
      or a dedicated branch);
   2. the app name used in the new README / latest release title;
   3. the repo name.

   The **folder name** normally mirrors the new repo name or the display
   name, matching the repo's casing; the two may differ — existing examples:
   folder `Venera-Next` → display `VeneraNext`, folder `Suwayomi-Tsumiru` →
   display `Tsumiru`, folder `AirCard` → display `AirCard-iOS`. Reuse the old
   folder name when the app was not renamed (repo migration only).

   If the new display name is ambiguous (repo name and README/source disagree,
   or the repo name is not a plausible app name), ask the user which name to
   use before moving anything.

2. **Move the folder in git**

   ```bash
   git mv apps/<OldName> apps/<NewName>
   ```

   Use `git mv`, never `mv` + `git add`: it keeps rename detection and the
   tracked `apps.json` inside the folder moves with it. The rename is staged;
   **do not commit** (AGENTS.md).

   - Name unchanged? Skip the move and continue with step 3.
   - Case-only rename on macOS (case-insensitive filesystem) needs two steps:
     ```bash
     git mv apps/Foo apps/Foo-rename && git mv apps/Foo-rename apps/foo
     ```
   - If a screenshot or image file name contains the old app name, rename it
     too and update its `[app] screenshots` entry.

3. **Re-extract the project metadata from the new repo**

   Follow `/add-app` steps 2–3 against the **new** owner/repo, not the old
   URL (GitHub redirects old repo URLs, but the redirect carries stale asset
   names and owner data):

   - Find the project's own AltStore source and map it to the config fields
     (name, bundleIdentifier, developerName, subtitle, localizedDescription,
     iconURL, tintColor, screenshots, minOSVersion, downloadURL).
   - No source: derive description/subtitle from the new README, and get
     `bundle_identifier` / `min_os_version` from a release ipa with
     `uv run tools/ipa_bundle_id.py`. Never invent an identifier.
   - **Re-verify the bundle identifier.** A rename or ownership change can
     ship a different identifier; silently carrying the old one over makes
     the gallery install a different app (or fail). If the new repo offers no
     way to verify it, keep the existing value and say in the report that it
     was not re-verified.
   - **Re-check the version — always** (the `/add-app` step 2f check, against
     the **new** repo). Download the latest release ipa (it is not optional
     here, even when a source supplied the metadata: the source's version is
     only what its own generator read) and compare the ipa's
     `CFBundleShortVersionString` (`uv run tools/ipa_bundle_id.py --json`)
     with the version altgen would derive from the new release **tag** minus a
     leading `v`, or, when `version_pattern` is set, the release **name** /
     asset **filename**. They can disagree (AltStore: tag `v2.3`, ipa `2.3.1`,
     build 63). Mismatch → `version_source = "ipa"` in `[versions]` (step 4);
     agreement → the default, with no `version_source`. Never fake a match by
     rewriting the tag, `strip_v_prefix`, or `version_pattern`. Keep the ipa
     until the icon decision below is settled, then delete it.
   - **Icon:** follow the same three-source order as `/add-app`:
     1. If the new repo includes a complete Icon Composer `.icon` bundle, render
        it with `uv run tools/render_icon.py /path/to/Name.icon --appearance light --out apps/<NewName>/icon.png`.
        Keep the full bundle, including `icon.json` and `Assets/`; this requires
        macOS and Xcode 26 or later.
     2. If no usable `.icon` bundle exists, use a suitable raster from the new
        repo, README, `assets/`, or its AltStore source. For a `*.appiconset`,
        choose the default light `AppIcon.png`, not the Dark/Tinted variants;
        treat a white-on-transparent logo as a logo, not an app icon.
     3. If neither repo source exists, use the already-downloaded release ipa:
        ```bash
        uv run tools/ipa_icon.py /tmp/<NewName>.ipa \
          --appearance light --out apps/<NewName>/icon.png
        ```

        This selects a packaged static raster, not the full Icon Composer layer
        rendering. Convert it to WebP as in `/add-app` step 3b.

     If all three sources fail and the existing `icon.webp` is still valid,
     keep it rather than leaving the migration without an icon; otherwise
     report the extraction failure.
   - **Screenshots:** download the new repo's screenshots when it has them;
     otherwise keep the existing local screenshots (still valid, already
     hosted here). If there are none at all, warn at the end exactly as
     `/add-app` step 10 requires. Convert the artwork to WebP after the
     download (`/add-app` step 3b): `uv run tools/to_webp.py
     apps/<NewName>/icon.png apps/<NewName>/images/*`, the icon **before** the
     news render. Take **only iPhone-sized shots** (portrait,
     height/width roughly 1.7–2.2 — 750×1334, 1170×2532, 1179×2556,
     1290×2796; not iPad 4:3, landscape or Android captures), filtered by
     pixel dimensions with Pillow (`Image.open(p).size`, already a repo tool
     dependency — see `AGENTS.md` → Screenshots for the one-liner), and
     **never view, describe, compare or crop them** — the user picks the
     suitable shots and renames them, so keep every candidate under its
     original stem (now `.webp`) and list them in the final summary.
   - Copy assets into `apps/<NewName>/` and reference them through the
     `bebound/AltGallery` raw URLs — never point `config.toml` at the source's
     remote URLs.

4. **Update `config.toml`**

   Re-read the reference config (`apps/PiliPlus/config.toml`) so the section
   order and shared wording stay current, then change the values **in place**
   — this is an existing app, do not rebuild the file from the template.
   Everything that names the app, the repo, or the folder changes:

   | Location | New value |
   |---|---|
   | header comment | new display name / one-line description |
   | `[github] repo` | `<new-owner>/<repo>` |
   | `[source] name`, `subtitle`, `description` | new display name; keep the shared "… AltStore source by AltGallery & AltGen" wording |
   | `[source] website` | new repo URL |
   | `[source] icon_url` | `.../apps/<NewName>/icon.<ext>` (the icon's real extension) |
   | `[source] tint_color` | new brand color when it changed (source `tintColor`, normalized to `#RRGGBB`) |
   | `[app] name` | new display name |
   | `[app] bundle_identifier` | re-verified value (step 3) |
   | `[app] category` | use the new repo's AltStore source `apps[0].category` when present and valid (`developer`, `entertainment`, `games`, `lifestyle`, `other`, `photo-video`, `social`, `utilities`); otherwise keep the existing value, or pick one if missing/clearly wrong for the new app identity |
   | `[app] developer_name` | new owner (or the source's `developerName`) |
   | `[app] subtitle`, `description` | refreshed from the new repo |
   | `[app] icon_url`, `screenshots` | `.../apps/<NewName>/...` |
   | `[app] tint_color`, `min_os_version` | new values when the icon / ipa changed |
   | `[versions]` | re-derive from the new repo's latest release (step 5) |
   | `[news] image_url` | `.../apps/<NewName>/images/news.webp` |

   `[output] path = "apps.json"` never changes.

   ⚠️ **The folder rename does not rewrite URLs** — every `apps/<OldName>/`
   segment in `[source] icon_url`, `[app] icon_url`, `screenshots`, and
   `[news] image_url` must be replaced by hand.

   ⚠️ **Release naming often differs in the new repo.** Check the latest
   release's asset names and re-derive `[versions]`:
   - `asset_pattern` is a **regex**, not a glob — the exact new ipa filename
     (e.g. `"^NewName\\.ipa$"`) or `".*\\.ipa$"` for any ipa;
   - `strip_v_prefix`, `version_pattern`, `build_version_pattern`, and
     `include_prereleases` only when the new tags/assets need them — drop
     stale patterns that encode the old repo's scheme;
   - ⚠️ a version regex must accept **both `1.2.3` and `1.2`**: write the
     patch part optional, `(\\d+\\.\\d+(?:\\.\\d+)?)`, not `(\\d+\\.\\d+\\.\\d+)`
     — releases without a patch number would otherwise be dropped. Keep the
     anchors/affixes the new repo's tags need derivable from them;
   - `version_source = "ipa"` is **re-decided, never inherited blindly**: keep
     it only when step 3's check against the new repo still finds a
     tag/filename-vs-ipa mismatch; add it when the check now differs; drop it
     (and its comment) when the new repo's releases agree. Rewrite its comment
     with the new repo's values — an inherited one names the old tag;
   - update any comment that names old assets or tag formats.

5. **Reset `news.toml` when the icon changed, otherwise update it in place**

   The icon decides the palette: `render_news.py` derives the background from
   the icon's dominant color and the tints from `config.toml`. Pinned
   `[colors]` overrides were chosen for the **old** icon, so once the artwork
   is new they cannot be trusted.

   - **Icon updated** (step 3 replaced `icon.png` from the new repo or via
     `uv run tools/ipa_icon.py`, then converted to `icon.webp`): delete
     `news.toml` and write it fresh, exactly like `/add-app` step 6 — copy `apps/PiliPlus/news.toml` (it
     documents every optional `[colors]` key as a comment), keep every
     `[colors]` key commented out so all colors auto-derive from the new icon,
     and change only `name`, `tagline`, and the header `--out apps/<NewName>`
     path:

     ```bash
     rm apps/<NewName>/news.toml
     ```

     Never copy old pins into the fresh file — a pin sampled from the old icon
     is exactly the stale value this reset removes. Then re-render
     `images/news.webp` (step 6); the old promo image is invalid too.
   - **Icon unchanged:** edit the existing file in place — header `--out`
     path, `name` → new display name, `tagline` → an abbreviation of the new
     `subtitle` that fits two full-size lines on the image and does not repeat
     the name (AGENTS.md → [The
     tagline](../AGENTS.md#the-tagline)). Re-check a pinned color only when the
     brand/tint changed: keep it if it still fits, update it (and its inline
     comment) when it was derived from something stale, delete it when its
     reason no longer exists.

   Either way, refresh the commented "current result" values in the
   `[colors]` block so whoever edits the file next sees the palette actually
   in effect — a fresh copy of the template still carries PiliPlus's values.

   ⚠️ `render_news.py` is a uv script, so importing it as a module means
   recreating its inline metadata: `--python 3.11 --with pillow` plus
   `PYTHONPATH=tools`, never the bare `python3`. Remember the AGENTS.md caveat
   about sampling a dark/monochrome icon — and that it is one decision, not a
   search: when the histogram shows greys only, the mark is monochrome, so pin
   a neutral grey scale instead of hunting the new project's site, CSS tokens
   or theme source for a colour it does not have (AGENTS.md → [Deciding the
   tint](../../../AGENTS.md#deciding-the-tint--one-histogram-then-stop)).
   When it shows several hues — two saturated colours, or a pastel/illustration
   icon — ask the user with the colours already printed rather than writing
   more sampling code; the two snippets in AGENTS.md are the whole toolkit.

   Print the effective palette for the (new or unchanged) icon — run this
   block as-is; it stays at column 0 so the heredoc delimiter works:

```bash
PYTHONPATH=tools uv run --python 3.11 --with pillow python3 - <<'PY'
from pathlib import Path
from render_news import (load_configs, extract_icon_color,
                         derive_light_background, derive_background,
                         derive_bg_stops, auto_text_color,
                         derive_tagline_color, resolve_icon)

out = Path("apps/<NewName>")
news, cfg = load_configs(out)
colors = news.get("colors", {}) or {}
app_tint = (cfg.get("app") or {}).get("tint_color")
src_tint = (cfg.get("source") or {}).get("tint_color")

tint = colors.get("tint") or app_tint or "#73B480"
tint_alt = colors.get("tint_alt") or src_tint or tint
bg = colors.get("background")
if bg is None:
    icon_color = extract_icon_color(resolve_icon(out))
    bg = derive_light_background(icon_color) if icon_color else derive_background(tint)
mid, dark = derive_bg_stops(bg)
print("tint          =", tint.upper())
print("tint_alt      =", tint_alt.upper())
print("background    =", bg.upper())
print("bg_mid        =", (colors.get("bg_mid") or mid).upper())
print("bg_dark       =", (colors.get("bg_dark") or dark).upper())
print("text_color    =", (colors.get("text_color") or auto_text_color(bg)).upper())
print("tagline_color =", (colors.get("tagline_color") or derive_tagline_color(bg)).upper())
PY
```

6. **Render the new promo image** (AGENTS.md → [Generating News
   Images](../AGENTS.md#generating-news-images)):

   ```bash
   uv run tools/render_news.py --out apps/<NewName>
   ```

   Always re-render: the icon and the name are baked into the image, so a
   refreshed icon or a reset `news.toml` (step 5) must produce a new
   `news.webp`. Writes `apps/<NewName>/images/news.webp` into the working
   tree — do not auto-commit it.

7. **Regenerate the source** (never hand-edit `apps.json`):

   ```bash
   ./update.sh <NewName>
   ```

   This regenerates only this app's `apps.json` and re-merges
   `all-apps.json`. Both are gitignored and regenerated/committed by the CI
   workflow (`.github/workflows/update.yml`) — leave the modified
   `all-apps.json` in the working tree, never commit it. If altgen is
   rate-limited or the repo is private, use
   `GITHUB_TOKEN=$(gh auth token) uvx altgen -c config.toml` in the folder.

8. **Update the README entry**

   Replace the app's `###` heading and description line in **Available Apps**:

   ```html
   ### <img src="apps/<NewName>/icon.<ext>" alt="<display name> icon" width="24" align="top"> <a href="https://github.com/<new-owner>/<repo>"><display name></a>
   One-line description.
   ```

   - Keep `align="top"` on the icon (`align="center"` renders ~7px low).
   - Name the icon's real file in `src` — `icon.webp` when the artwork is
     kept as WebP, not a hardcoded `icon.png`.
   - Icon outside the link, repo-relative `src` (no `raw.githubusercontent.com`),
     one space before the linked name.
   - The heading text is the **display name**, which may differ from the
     folder name — do not blindly copy the folder.
   - Move the entry if the new display name changes its alphabetical
     position in the list.
   - Refresh the one-line description when the project's description changed.
   - Re-anchor it on `config.toml` `[app] subtitle` after any subtitle change:
     the line starts with the subtitle, then at most one detail clause
     (AGENTS.md → [Three texts, one
     anchor](../AGENTS.md#three-texts-one-anchor)).
   - Apply the same change to `README_CN.md` — identical heading and icon URL,
     description line in Chinese (`README.md` keeps the app's own language,
     `README_CN.md` is always Chinese). Both READMEs share the same app order.
   - Update the app's entry in `site/i18n/zh.json`: it is keyed by **bundle
     identifier**, so a changed identifier needs the key renamed, and a
     changed `subtitle` / `description` needs the entry retranslated. An app
     whose catalog text is already Chinese has no entry there.

9. **Sweep for stale references**

   ```bash
   grep -rn "<OldName>" --exclude-dir=.git --exclude=apps.json --exclude=all-apps.json .
   grep -rni "<oldname>" --exclude-dir=.git --exclude=apps.json --exclude=all-apps.json .
   ```

   Every remaining hit must be intentional (e.g. a comment that explains the
   old name). Check `git status` shows the folder as a rename (`R`), not a
   delete + untracked add.

10. **Report** — summarize: old → new folder and display name, new repo,
    whether the bundle identifier changed (⚠️ a new identifier is a new app
    for AltStore — existing installs will not upgrade in place), tint/palette
    changes, icon source, screenshots refreshed or kept, any old-name
    references left on purpose, and whether screenshots are missing. Then
    stop — do **not** commit and do **not** ask about committing.

## Checklist

- [ ] inputs confirmed; old folder matched case-sensitively
- [ ] new display name resolved from the new repo's source/README; ambiguity asked about
- [ ] folder moved with `git mv` (two-step for case-only renames), history preserved
- [ ] metadata re-extracted from the **new** repo, not the old redirect
- [ ] bundle identifier re-verified (or explicitly reported as unverified)
- [ ] tag/filename-derived version re-checked against the new repo's release ipa; `version_source = "ipa"` added, kept, or dropped to match
- [ ] icon refreshed from the new repo when available; existing icon kept when not
- [ ] new screenshots downloaded when available; existing kept otherwise; missing screenshots warned about
- [ ] icon/screenshots converted to WebP before the news render; `icon_url`, README `src` and `[app] screenshots` name the `.webp` files
- [ ] only iPhone-sized screenshots downloaded (portrait, ratio ~1.7–2.2), filtered by pixel dimensions — never viewed, analyzed or cropped; candidates listed for the user to pick and rename
- [ ] `config.toml`: repo, source/app names, developer, URLs, tint, min OS and `[versions]` patterns all updated; every `apps/<OldName>/` URL gone
- [ ] `news.toml`: deleted and rewritten from the template when the icon changed (no old pins carried over); updated in place otherwise; name, tagline, header path and commented "current result" palette current
- [ ] `images/news.webp` re-rendered after the news.toml reset, with the new icon and name
- [ ] `apps.json` regenerated via `./update.sh <NewName>`, never hand-edited, not committed
- [ ] `all-apps.json` left modified in the working tree, not committed
- [ ] README entry updated in both `README.md` and `README_CN.md` (href, icon `align="top"`, display name, Chinese description) and re-sorted if needed
- [ ] `site/i18n/zh.json` entry renamed when the bundle identifier changed, retranslated when the subtitle/description changed — no local `build_site.py` / `make_proxy.py` run, CI builds both
- [ ] stale-reference grep clean or hits explained
