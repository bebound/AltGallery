---
name: update-app
description: Handle a repo migration or app rename for an app already in AltGallery. The user supplies the existing app folder name and the new repo URL; Claude moves the folder with git mv (preserving history), re-extracts the project metadata from the new repo (AltStore source / GitHub repository description / README / release ipa — description, subtitle, bundle id, developer, icon, screenshots), converts the icon and screenshots to WebP before re-rendering news, re-checks `version` and `buildVersion` from stable tag/release-name/release-body/filename metadata independently against the release ipa (`version_source = "ipa"` only when the short version differs and stable metadata cannot derive it), updates config.toml (repo, URLs, tint, min_os_version, asset_pattern), deletes and rewrites news.toml from the template when the icon changed (none of the old color pins survive the new artwork) or updates it in place when it did not, always re-renders images/news.webp, regenerates apps.json, and updates both bilingual README entries with `tools/manage_readme_entry.py --update-existing`. Use when an app's GitHub repo moves to a new owner/repo, the app is renamed, or both.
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
   - No source: derive description/subtitle from both the new repo's GitHub
     API `description` and README. Preserve a specifically named service or
     product even if the README uses a generic headline. Get `bundle_identifier`
     / `min_os_version` from a release ipa with `uv run tools/ipa_bundle_id.py`.
     Never invent an identifier.
   - **Re-verify the bundle identifier.** A rename or ownership change can
     ship a different identifier; silently carrying the old one over makes
     the gallery install a different app (or fail). If the new repo offers no
     way to verify it, keep the existing value and say in the report that it
     was not re-verified.
   - **Re-check version and build separately — always** (the `/add-app` step 2f
     check, against the **new** repo). Download the latest release ipa (it is
     not optional here, even when a source supplied the metadata: its
     `versions[0]` values reflect only what its own generator read), then
     compare the IPA's `.version` (`CFBundleShortVersionString`) and `.build`
     (`CFBundleVersion`) from `uv run tools/ipa_bundle_id.py --json` with the
     new AltStore source's `versions[0].version` and `versions[0].buildVersion`
     independently. Never accept a combined value such as `5.6.4+175` in
     `version` as a match for version `5.6.4` plus build `175`.
     A `version` mismatch → first check stable tag/release-name/release-body/
     filename patterns, then use `version_source = "ipa"` only if none can derive
     the IPA short version; matching `version` → omit `version_source`. A
     `buildVersion` mismatch → fix `build_version_source` /
     `build_version_pattern` independently; never use `version_source = "ipa"`
     or append the build number to `version` to fix it. Never fake a match by
     rewriting the tag or `strip_v_prefix`. Keep the ipa until the icon decision
     below is settled, then delete it.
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
   - All regex-valued config fields (`asset_pattern`, `version_pattern`, and
     `build_version_pattern`) use single-quoted TOML literal strings;
     backslashes are literal there. `asset_pattern` is a **regex**, not a glob —
     the exact new ipa filename
     (e.g. `'^NewName\.ipa$'`) or `'.*\.ipa$'` for any ipa;
   - `strip_v_prefix`, `version_pattern`, `build_version_pattern`, and
     `include_prereleases` only when the new tags/assets need them — drop
     stale patterns that encode the old repo's scheme. With `version_pattern`,
     `strip_v_prefix` affects only the non-match tag fallback, not the regex
     input or successful match; omit it unless that fallback should strip `v`;
   - ⚠️ a version regex must accept **both `1.2.3` and `1.2`**: write the
     patch part optional, `(\d+\.\d+(?:\.\d+)?)`, not `(\d+\.\d+\.\d+)`
     — releases without a patch number would otherwise be dropped. Keep the
     anchors/affixes the new repo's tags need derivable from them;
   - derive `version` and `buildVersion` independently: `version_pattern` /
     `version_source` produce `version` (including `release_body` when the release
     description carries it), while `build_version_pattern` /
     `build_version_source` produce `buildVersion`. Compare them separately
     with IPA `CFBundleShortVersionString` / `CFBundleVersion`. For a tag like
     `v5.6.4+175`, use a version pattern that yields `5.6.4` and a separate
     `build_version_source = "tag"`, `build_version_pattern = '\+(\d+)$'`
     that yields build `175`; never leave `5.6.4+175` in `version`;
   - `version_source = "ipa"` is **re-decided, never inherited blindly**: keep
     it only when step 3's check finds a `version` mismatch that stable
     tag/release-name/release-body/filename metadata cannot resolve; add it when the new repo
     differs; drop it (and its comment) when stable metadata derives the IPA
     short version. Rewrite its comment with the new repo's values — an
     inherited one names the old tag;
   - update any comment that names old assets or tag formats.

5. **Reset `news.toml` when the icon changed, otherwise update it in place**

   After a successful render, `render_news.py` refreshes the commented default
   palette in `news.toml` from the current `config.toml` tints and app icon.
   These comments are informational; only active `[colors]` values override
   the defaults.

   - **Icon updated** (step 3 replaced `icon.png` from the new repo or via
     `uv run tools/ipa_icon.py`, then converted to `icon.webp`): delete the old
     `news.toml` and write a fresh one with `name` and `tagline`. Do not carry
     over old active color pins or manually write the generated comments; step
     6's render refreshes them from the new icon and config.
   - **Icon unchanged:** update the header `--out` path, `name` and `tagline`.
     Keep only intentional active color overrides; update or remove any whose
     reason is stale. Do not edit the generated comment block. If this app's
     rendered colors need more contrast, add or adjust only the necessary
     active `[colors]` entries in `news.toml`, then render again.

   For icon tint selection, follow the AGENTS.md guidance: greys-only icons
   have no brand tint to recover, so use a neutral palette; when the histogram
   has several plausible hues, ask the user rather than searching for another
   accent color (AGENTS.md → [Deciding the tint](../../../AGENTS.md#deciding-the-tint--one-histogram-then-stop)).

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

8. **Update the README entry with the helper** — do not edit or move the
   headings by hand. After the new folder, config and icon are ready, write the
   refreshed one-line descriptions, then run from the repository root:

   ```bash
   uv run tools/manage_readme_entry.py <NewName> \
     --update-existing --old-app-folder <OldName> \
     --readme-description "One-line description in the app's own language" \
     --readme-cn-description "一行中文描述"
   ```

   `<NewName>` is the current folder under `apps/`; `<OldName>` is the folder
   name whose icon path is still in the READMEs (use the same value when the
   folder was not renamed). The helper finds that old entry by its repo-relative
   `apps/<OldName>/` icon path, replaces the heading and both descriptions, and
   reinserts it before the first display name that sorts after the new name.
   It checks that the README heading orders match, refuses missing or duplicate
   entries, and does not reorder unrelated apps. It reads the new display name,
   icon filename and default link from the refreshed config/folder; pass
   `--url <URL>` if the link should differ from `[source].website` or the GitHub
   repo fallback. Use `--dry-run` to preview the placement.

   The helper preserves the README heading format: local icon outside the link,
   actual icon extension, repo-relative path and `align="top"`. Refresh the
   one-line descriptions from the new repo while preserving any named
   service/product identity. Re-anchor each line on the new `config.toml`
   `[app] subtitle`: it starts with that subtitle, then may add at most one
   concrete detail after ` — ` (AGENTS.md → [Three texts, one
   anchor](../AGENTS.md#three-texts-one-anchor)). `README.md` keeps the app's
   own language; `README_CN.md` is always Chinese.

   Update the app's entry in `site/i18n/zh.json`: it is keyed by **bundle
   identifier**, so a changed identifier needs the key renamed, and a changed
   `subtitle` / `description` needs the entry retranslated. An app whose
   catalog text is already Chinese has no entry there.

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
- [ ] metadata re-extracted from the **new** repo, not the old redirect; GitHub API `description` checked alongside README for app identity/copy
- [ ] bundle identifier re-verified (or explicitly reported as unverified)
- [ ] IPA `CFBundleShortVersionString` and `CFBundleVersion` re-checked independently against generated `versions[0].version` and `versions[0].buildVersion`; no build number appended to `version`
- [ ] `version_source = "ipa"` added, kept, or dropped based only on whether stable tag/release-name/release-body/filename metadata derives the IPA short version
- [ ] icon refreshed from the new repo when available; existing icon kept when not
- [ ] new screenshots downloaded when available; existing kept otherwise; missing screenshots warned about
- [ ] icon/screenshots converted to WebP before the news render; `icon_url`, README `src` and `[app] screenshots` name the `.webp` files
- [ ] only iPhone-sized screenshots downloaded (portrait, ratio ~1.7–2.2), filtered by pixel dimensions — never viewed, analyzed or cropped; candidates listed for the user to pick and rename
- [ ] `config.toml`: repo, source/app names, developer, URLs, tint, min OS and `[versions]` patterns all updated; every `apps/<OldName>/` URL gone
- [ ] `news.toml`: reset when the icon changed; name, tagline and header path current; only intentional active color overrides retained; generated commented defaults refreshed by rendering
- [ ] `images/news.webp` re-rendered after the news.toml reset, with the new icon and name
- [ ] `apps.json` regenerated via `./update.sh <NewName>`, never hand-edited, not committed
- [ ] `all-apps.json` left modified in the working tree, not committed
- [ ] `uv run tools/manage_readme_entry.py --update-existing --old-app-folder <OldName>` updated both README entries and placed them for the new display name
- [ ] `site/i18n/zh.json` entry renamed when the bundle identifier changed, retranslated when the subtitle/description changed — no local `build_site.py` / `make_proxy.py` run, CI builds both
- [ ] stale-reference grep clean or hits explained
