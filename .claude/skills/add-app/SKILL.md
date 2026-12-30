---
name: add-app
description: Add a new app to the AltGallery repo. Checks GitHub repository metadata `description` alongside README when deriving app copy, so named services and product identity are preserved. When the project already ships its own AltStore source (apps.json), extracts the fields it needs from that source to pre-fill config.toml; otherwise reads the bundle identifier and version metadata out of a release .ipa with tools/ipa_bundle_id.py, verifies AltGen's generated `version` and `buildVersion` independently against the IPA's `CFBundleShortVersionString` and `CFBundleVersion`, and uses `version_source = "ipa"` only when stable tag, release-name, release-body, or filename metadata cannot derive the short version; selects an icon in this order: render a complete repo Icon Composer `.icon` bundle with tools/render_icon.py, use a suitable repo raster (default light `AppIcon.png` for `*.appiconset`), or extract from the release ipa with tools/ipa_icon.py (pausing for the user to choose if the default is ambiguous). Creates apps/<AppName>/, writes config.toml and news.toml, downloads icon + screenshots and converts both to WebP with tools/to_webp.py before rendering the news image, samples a tint color from the icon, renders images/news.webp, generates apps.json with altgen (local verification only), and adds ordered bilingual README entries with tools/manage_readme_entry.py. Both apps.json and all-apps.json are generated and committed by the CI workflow — never update or commit them locally. Use whenever the user wants to add a new app / a new IPA source to the gallery.
---

# Adding a New App to AltGallery

End-to-end procedure for adding one IPA project to the gallery. Shared
reference details (icon color sampling, news rendering) live in AGENTS.md —
the key gotchas are inlined here, and links point at the full sections.

When the project already ships its own AltStore source, extract its metadata
first (step 2) so `config.toml` is pre-filled from the source. Without one,
derive app copy from both the GitHub repository description and README.

**Every `config.toml` in this repo follows one template — `apps/PiliPlus/config.toml`.**
Read it and copy it when writing a new one (step 4): header comment, section
order, shared wording, and raw-URL style all come from that file, so the skill
never needs updating when the template changes. Only the values
change between apps.

## Procedure

> **Cost note.** Every tool call costs a full re-read of the prompt and this
> skill, so batch independent probes (one `curl … | jq` for several endpoints,
> one loop over `apps/*/config.toml`) into a single Bash call, and stop probing
> once the remaining questions can no longer change a decision. AGENTS.md →
> [Exploration Cost](../../../AGENTS.md#exploration-cost).

1. **Create the folder**

   ```bash
   mkdir -p apps/<AppName>/images
   ```

   Use the project's display name (match the GitHub repo's casing).

2. **Extract fields from the project's AltStore source, or from a release ipa**

   Many projects maintain their own AltStore source — an `apps.json` — in the
   repo (repo root, an `altstore`/`AltStore` folder, or a dedicated branch) or
   hosted and linked from the README (often an "AltStore" / "Add to AltStore"
   badge). When one exists, prefer it as the source of truth for the fields
   below over hand-deriving them. **altgen regenerates the version list from
   GitHub Releases, so only the app-level metadata and the latest version are
   needed — not the full version history.**

   **Also inspect the GitHub repository description, not just the README.**
   Fetch the API `description` field:

   ```bash
   curl -sL https://api.github.com/repos/<owner>/<repo> | jq -r '.description'
   ```

   Use it alongside the README when deriving `[app] subtitle` / `description`
   and the README/i18n copy. Preserve a named upstream service or product even
   when the README uses only a generic category. If an AltStore source provides
   those fields, its structured app metadata remains primary; use the repository
   description and README to cross-check the product identity.

   a. **Locate it** — grep the README for a source URL or `apps.json` path, or
      list the repo tree:

      ```bash
      # any JSON links in the README (source URL, altstore badge)
      curl -sL https://raw.githubusercontent.com/<owner>/<repo>/<default-branch>/README.md \
        | grep -oE 'https?://[^ )">]+\.json' | sort -u
      ```

   b. **Fetch and inspect** it (pick the `.apps[]` entry matching the app):

      ```bash
      curl -sL <source-url> \
        | jq '.apps[0] | {name, bundleIdentifier, developerName, category, subtitle, localizedDescription, iconURL, tintColor, minOSVersion: .versions[0].minOSVersion, downloadURL: .versions[0].downloadURL}'
      ```

   c. **Map to `config.toml`** (AltStore JSON key → TOML key):

      | AltStore source field | `config.toml` |
      | --- | --- |
      | `apps[0].name` | `[app] name` (and the folder name) |
      | `apps[0].bundleIdentifier` | `[app] bundle_identifier` |
      | `apps[0].developerName` | `[app] developer_name` |
      | `apps[0].subtitle` | `[app] subtitle` |
      | `apps[0].localizedDescription` | `[app] description` (trim long release-note blobs) |
      | `apps[0].category` | `[app] category` — use the source's value when present and it is one of `developer`, `entertainment`, `games`, `lifestyle`, `other`, `photo-video`, `social`, `utilities`; otherwise choose it yourself (step 4) |
      | `apps[0].tintColor` | `[app] tint_color` — ⚠️ AltStore stores it **without** `#` (e.g. `ff375f`); write it as `#ff375f` |
      | `apps[0].screenshots` (objects' `imageURL`, or strings) | download to `images/*` (step 3) |
      | `apps[0].versions[0].minOSVersion` | `[app] min_os_version` |
      | `apps[0].versions[0].downloadURL` | ipa filename → `[versions] asset_pattern` |
      | `apps[0].versions[0].version` | comparison target for `[versions]` version extraction; validate against IPA `CFBundleShortVersionString` |
      | `apps[0].versions[0].buildVersion` | comparison target for independent `buildVersion` extraction; validate against IPA `CFBundleVersion` |
      | root `name` / `subtitle` / `description` / `website` | `[source] *` |

   d. **Caveats**
      - **A missing `bundleIdentifier`** — no source at all, or one that omits
        it — comes from the release ipa (step e); never invent one.
        `com.example.*` in an existing `config.toml` means someone guessed.
      - Still download the icon/screenshots into `apps/<AppName>/` and point
        `icon_url` / `screenshots` at the
        `raw.githubusercontent.com/bebound/AltGallery/...` URLs — **never** copy
        the source's remote asset URLs into `config.toml`; AltGallery hosts its
        own copies.
      - `localizedDescription` is often a release-note-style blob; shorten it
        for `[app] description` (a one-to-two sentence summary reads better).
      - When the source has no `tintColor`, sample one from the icon instead
        (step 5).
      - No source (or stale/broken)? Derive app copy from both the GitHub
        repository description and README, preserving any specifically named
        service or product; take `bundle_identifier`/`min_os_version` from the
        ipa (step e).

   e. **When no source provides the identifier — read it from a release ipa**

      AltStore installs fail when the identifier does not match the app, so
      never write a placeholder or copy one from a README:

      ```bash
      # 1. latest ipa asset — also the exact filename for asset_pattern
      curl -sL "https://api.github.com/repos/<owner>/<repo>/releases/latest" \
        | jq -r '.assets[] | select(.name|endswith(".ipa")) | .browser_download_url' | head -1
      # 2. download it (often tens of MB) and read it — keep the file for
      #    step 2f (version check) and step 3 (icon fallback)
      curl -sL -o /tmp/<AppName>.ipa "<url-from-1>"
      uv run tools/ipa_bundle_id.py /tmp/<AppName>.ipa --json
      ```

      Use `bundle_id` and `min_os_version`; `asset_pattern` must match the
      asset name from step 1. A uv script with no dependencies (nothing to
      install); exit 1 when unreadable. Delete the ipa only after steps 2f and
      3 are done. AGENTS.md → [Reading an IPA's Bundle
      ID](../AGENTS.md#reading-an-ipas-bundle-id).

   f. **Confirm the version altgen will generate matches the ipa — always**

      Do this for **every** new app, even when a source supplied the
      metadata: a source's `versions[0].version` is only what *its* generator
      read, not what the ipa itself reports. Download the latest release ipa
      if step 2e did not already (any release with a newer tag works too —
      the check is about the tag-vs-ipa relationship, not a specific build),
      then compare:

      ```bash
      uv run tools/ipa_bundle_id.py /tmp/<AppName>.ipa --json \
        | jq '{ipa_version: .version, ipa_build: .build}'
      ```

      - **What altgen would put in `apps.json`:** with no
        `version_pattern`, the tag is used and a leading `v` is removed when
        `strip_v_prefix = true`. With `version_pattern`, the regex is searched
        against raw tag text by default; `version_source` can instead select
        the release **name** (`"release"`), release **body** (`"release_body"`),
        or IPA asset **filename** (`"filename"`). Group 1 (or the full match
        without a capture group) becomes the version; no match falls back to the
        tag-derived value. The release-body source searches the body as returned
        by GitHub, including Markdown; match a distinctive label or phrase.
        In tag mode the regex sees the leading `v`, if present;
        `strip_v_prefix` affects only the fallback, not regex input or matches.
        When `version_pattern` is set, omit `strip_v_prefix` unless the intended
        non-match fallback should remove a leading `v`; it never changes a
        successful regex match. `version_source = "ipa"` reads
        `CFBundleShortVersionString` from the main app's `Info.plist` (falling
        back to `CFBundleVersion`), ignores `version_pattern`, and falls back to
        the tag-derived value if unreadable.
      - **`buildVersion` is independent:** `build_version_pattern` is paired
        with `build_version_source`, which defaults to `"filename"` and can
        select `"tag"` or `"release"`. No pattern or no match omits
        `buildVersion`. For a tag `v5.6.4+175`, use
        `version_pattern = '^v?(\d+\.\d+(?:\.\d+)?)'` to derive
        `version = "5.6.4"`, and `build_version_source = "tag"` with
        `build_version_pattern = '\+(\d+)$'` to derive
        `buildVersion = "175"`. Never combine these as `version = "5.6.4+175"`.
      - **Compare both fields separately against the IPA:** its JSON `.version`
        is `CFBundleShortVersionString` and `.build` is `CFBundleVersion`.
        Generated `versions[0].version` must match `.version`; generated
        `versions[0].buildVersion` must independently match `.build` when a
        build number is available from stable release metadata. A mismatch in
        `version` may require a different version source/pattern; a mismatch in
        `buildVersion` requires fixing its own pattern/source, never changing
        `version_source` or appending the build number to `version`. These
        values can disagree with an existing AltStore source even on the newest
        release (for example, tag `v2.3`, IPA version `2.3.1`, build `63`).
      Prefer a regex over stable release metadata before using IPA mode. If
      the default tag-derived version differs, first check whether a
      `version_pattern` over the raw tag can extract the IPA version. If the
      tag does not carry it, check the release name, release body, or IPA
      filename and select that source with a matching pattern. For a labeled
      body line such as `Version: v1.2` or `Version: v1.2.3`, a suitable pattern
      is `(?im)^Version:\s*v?(\d+\.\d+(?:\.\d+)?)` with
      `version_source = "release_body"`. A regex miss falls back to the tag; fix
      the pattern/source rather than treating a miss alone as a reason to use IPA
      mode. Set `version_source = "ipa"` only when none of the stable tag,
      release-name, release-body, or filename values can reliably derive the
      IPA's `CFBundleShortVersionString` (for example, a rolling `nightly`
      release).
      This is the last resort because CI must download each IPA to read its
      version. Never fake a match by rewriting the tag or `strip_v_prefix`.

3. **Download icon and screenshots**
   Fetch from the project's GitHub repo (e.g. `raw.githubusercontent.com`, or
   the repo's `assets/` folder) into `apps/<AppName>/icon.png` and
   `apps/<AppName>/images/*` keeping each file's original name and extension.
   When a source was found in step 2, its `iconURL` / `screenshots` tell you
   exactly which files to grab.

   The icon is stored as `icon.webp`: download it as whatever the project
   ships (`icon.png`, `AppIcon.png`, `.jpg`), then convert it in step 3b. Keep
   the stem `icon` and point both `icon_url` fields at the real file, plus the
   README heading (`apps/<AppName>/icon.webp`) — `altgen` copies the URL
   verbatim, and `render_news.py` finds the icon by stem.

   ⚠️ Convert it in step 3b before anything reads it — `render_news.py` finds
   the icon by stem, so it must see `icon.webp`; every URL written later names
   the `.webp` file.

   ⚠️ **Only download iPhone-sized screenshots, and never analyze them.**
   Filter candidates by pixel dimensions alone — portrait, aspect ratio
   (height/width) roughly 1.7–2.2, like 750×1334, 1170×2532, 1179×2556,
   1290×2796. Skip iPad (4:3, ~1024×1366), landscape, Android/tablet captures
   and marketing artwork. Read the size with Pillow — already the repo's tool
   dependency, so nothing extra is installed — rather than by opening the
   image:

   ```bash
   uv run --python 3.11 --with pillow python3 -c "
   import sys; from PIL import Image
   for p in sys.argv[1:]:
       w, h = Image.open(p).size; print(f'{w}x{h}  ratio {h/w:.2f}  {p}')" apps/<AppName>/images/*
   ```

   Never Read, view, describe, compare or crop them — no thumbnails, no
   choosing "the best three". **The user picks the suitable shots and renames
   them**, so keep every downloaded candidate under its original filename
   (the WebP conversion keeps the stem and only moves the extension), list
   what was downloaded with its `.webp` name, and let the user decide which
   files go into `[app] screenshots` (editing that list is the only
   follow-up). Image analysis burns tokens on a decision that is not yours to
   make.

   ⚠️ **Screenshots the user provides are the set to use** (attached files,
   a folder, an unpacked zip): copy them into `apps/<AppName>/images/`
   keeping their original names, convert them in step 3b like any other
   artwork, and point `[app] screenshots` at the `.webp` files. Never rename
   them to `home.png`/`detail.png`. When the user supplies the set, it wins —
   skip the repo hunt, and the missing-screenshots warning (step 10) does not
   apply.

   ⚠️ **If no screenshots can be found** (no `screenshots` field in the source,
   no `images`/`assets` folder in the repo, README links broken, etc.), still
   download the icon and finish the rest of the flow — just remember that the
   screenshots are missing, and output the warning at the end (step 10).

   ⚠️ **If the repo includes a complete Icon Composer `.icon` bundle, use it
   first.** Render the bundle with Apple's `ictool` wrapper:

   ```bash
   uv run tools/render_icon.py /tmp/<AppName>.icon \
     --appearance light --out apps/<AppName>/icon.png
   ```

   Use the complete `.icon` directory (`icon.json` plus its `Assets/` tree), not
   an individual extracted layer. This path requires macOS and Xcode 26 or
   later; `--design-generation 26` or `27` can select a rendering generation.
   Convert the rendered PNG in step 3b.

   ⚠️ **If no usable `.icon` bundle is available, use a suitable direct raster
   from the repo.** When the repo ships an iOS asset catalog, choose its default
   light `AppIcon.png`. A `*.appiconset` folder
   (`iosApp/iosApp/Assets.xcassets/AppIcon.appiconset/` or similar) usually
   holds three 1024x1024 renditions: `AppIcon.png` (default / light),
   `AppIcon-Dark.png` and `AppIcon-Tinted.png`. Use the plain `AppIcon.png` —
   that is the icon iOS shows in light mode, and the gallery's cards, README and
   `news.webp` are all drawn on light backgrounds; the dark or tinted renditions
   read as a different, washed-out icon there. Download the default raster
   directly from the repo (bytes as-is, no re-encoding); it is the second
   choice in the source priority below:

   ```bash
   curl -sL -o apps/<AppName>/icon.png \
     "https://raw.githubusercontent.com/<owner>/<repo>/<default-branch>/<path-to>/AppIcon.appiconset/AppIcon.png"
   ```

   A logo is not an icon: a repo `Logo.png` / `icon.svg` is often white-on-
   transparent or a single flat mark, so it disappears on a light card — check
   it before using it. If there is no usable `.icon` bundle, prefer the
   appiconset's default `AppIcon.png` over a logo.

   ⚠️ **If neither a usable repo `.icon` bundle nor a suitable direct raster
   exists**, take the icon from the release ipa (step 2e) — never leave
   `icon.png` missing, never grab a random web image:

   ```bash
   set +e
   icon_result=$(uv run tools/ipa_icon.py /tmp/<AppName>.ipa \
     --appearance light --out apps/<AppName>/icon.png)
   icon_status=$?
   set -e
   ```

   This is the last fallback: `ipa_icon.py` reads the bundle's loose icons and
   `Assets.car`, usually finding a 1024x1024 raster. Use `--appearance dark` or
   `--appearance tinted` only when that style is specifically desired. Handle
   its exit status before proceeding:

   - **0:** `icon_result` is the selected output path; continue to step 3b.
   - **2:** the default is ambiguous. `icon_result` is the directory containing
     every extracted candidate (the path may have a numeric suffix if an older
     review directory exists). The `?` markers in stderr identify the tied
     top-ranked candidates; the stderr listing gives each candidate's
     dimensions and appearance. Show a visual preview of each tied candidate
     with its filename and details, then ask which file to use (if previews
     cannot be shown in the current interface, give the full paths instead).
     **Do not choose for the user. Stop here and wait for their
     choice** — do not run `to_webp.py`, render news, or otherwise continue the
     add until they choose. Copy only the chosen candidate to
     `apps/<AppName>/icon.png` (or `icon.jpg` if it is a JPEG), keeping the stem
     `icon` and leaving the review folder intact; then resume at step 3b.
   - **Any other non-zero status:** stop and report the extraction error; do not
     continue with a missing icon.

   A layered `IconImageStack` is reduced to its packaged static raster here;
   prefer `render_icon.py` for the full composition whenever the complete repo
   `.icon` source is available and renderable. The script prints the size on
   stderr — if that is below 512px, say so in the final summary, since it looks
   soft at promo size. Don't run it over a repo icon (`--force` is required, on
   purpose). AGENTS.md → [Extracting an App Icon from an
   IPA](../AGENTS.md#extracting-an-app-icon-from-an-ipa).

3b. **Convert the artwork to WebP**

   ```bash
   uv run tools/to_webp.py apps/<AppName>/icon.* apps/<AppName>/images/*
   ```

   The `icon.*` glob selects the single icon input regardless of whether its
   chosen/source extension is `.png` or `.jpg`. Every image in the folder
   becomes `<stem>.webp` beside the original, which is deleted once the WebP
   is written — there is no exception for where it came from. `icon` is encoded
   lossless-or-q92 (whichever is smaller),
   everything else q82; an embedded ICC profile is carried over, so Display P3
   screenshots keep their colours, and resolution is untouched. An already
   WebP file is skipped, so a rerun is harmless.

   Run this **before step 6** (render_news) and before listing screenshots —
   the `.webp` names are the ones every later step references.

1. **Write `config.toml`** — `apps/PiliPlus/config.toml` is the repo's
   reference config. **Read it and copy it**, don't retype a remembered
   skeleton:

   ```bash
   cat apps/PiliPlus/config.toml
   ```

   Copy the file into `apps/<AppName>/config.toml` and replace only the
   app-specific values. Everything the template sets — the header comment,
   the section order, the shared `[source]` wording, `[news]`,
   `strip_v_prefix` / `include_prereleases`, the `[output]` path, the raw-URL
   form — stays exactly as PiliPlus has it, so a future change to the
   template reaches new apps on its own. Never freeze a copy of those values
   into this skill: re-read the file every time.

   What is app-specific:
   - every value naming the app or its repo: `[github] repo`, `[source]`
     `name` / `website`, `[app] name` / `developer_name` / `subtitle` /
     `description`, and the `<AppName>` segment in each `icon_url` /
     `screenshots` / `image_url` path
   - the header comment's description line (one line, English — see AGENTS.md
     → [Comments](#comments))
   - `[app] bundle_identifier` — from the source (2c) or the ipa (2e); never
     a made-up `com.example.*` — and `min_os_version` from the same places
   - `[app] category` — if the project's AltStore source (step 2c) provides
     `apps[0].category` and it is one of `developer`, `entertainment`,
     `games`, `lifestyle`, `other`, `photo-video`, `social`, `utilities`,
     use that value. Otherwise pick the one that fits the app's primary
     purpose: readers/streaming/music/video clients are `entertainment`,
     emulators and games are `games`, chat/forum clients are `social`,
     sideloaders/file managers/device tools/tweaks are `utilities`,
     compilers/dev tooling are `developer`, camera/photo editors are
     `photo-video`, wallpaper/customization are `lifestyle`, and only use
     `other` when none of those fit.
   - the tint colors — `[app] tint_color` from the source's `tintColor` (2c)
     or, when the source has none, the icon sample (step 5);
     `[source] tint_color` normally mirrors it, and diverges only for a
     project with a distinct secondary brand color
   - `[versions]` matching rules: ⚠️ all regex-valued fields — `asset_pattern`,
     `version_pattern`, and `build_version_pattern` — use single-quoted TOML
     literal strings, where backslashes are literal. `asset_pattern` is a regex,
     not a glob: to match any ipa use `'.*\.ipa$'`; `*.ipa` fails with
     `invalid regex`. Narrow it to a specific filename when each release
     ships exactly one ipa (e.g. `'EhPanda\.ipa$'`) — the latest
     `downloadURL` from step 2 gives the exact name. The default
     `version_source` is `"tag"`; omit it unless the version needs to come
     from a release name (`"release"`), release body (`"release_body"`),
     asset filename (`"filename"`), or IPA (`"ipa"`). `version_pattern` is
     optional: when used, it is matched
     against the raw selected text; capture group 1 (or the full match) is
     the version, and a miss falls back to the tag-derived version. For
     `release_body`, the selected text is the release description, including
     Markdown; match a distinctive label or phrase. For example, a body line
     `Version: v1.2` or `Version: v1.2.3` can use
     `version_pattern = '(?im)^Version:\s*v?(\d+\.\d+(?:\.\d+)?)'`.
     `strip_v_prefix` affects only that fallback, so a tag regex must account
     for its raw leading `v` (for example `^v?`). When a pattern is present,
     omit `strip_v_prefix` unless that fallback should strip a leading `v`;
     the flag does not affect a successful regex match.

     ⚠️ **A version regex must accept both `1.2.3` and `1.2`** — releases do
     not all carry a patch number, so write the patch part optional:
     `(\d+\.\d+(?:\.\d+)?)` (`(?:\.\d+)?` is the patch group; an
     optional minor is *not* wanted, a plain `1` is not a version here). A
     pattern like `^(\d+\.\d+\.\d+)` silently drops every two-part
     release. Keep source-appropriate anchors/affixes (`^v?…` for raw tags,
     `…-iOS\.ipa$` for filenames, a trailing `$` when needed); anchor release-body patterns
     to a label or phrase, and leave a release **name** in prose unanchored so the
     number matches wherever it sits.

     Build extraction is independent: `build_version_pattern` is paired with
     `build_version_source`, which defaults to `"filename"` and can be set to
     `"tag"` or `"release"`; no match omits `buildVersion`. For example, when
     a tag is `v5.6.4+175` and the IPA filename is just `Hackers.ipa`, use
     `build_version_source = "tag"` and `build_version_pattern = '\+(\d+)$'` to extract build 175.

     Add `version_source = "ipa"` **only as a last resort**: first use
     `version_pattern` with the tag, release name, release body, or filename
     that actually carries the version. Use IPA mode only when none can reliably
     derive the IPA's `CFBundleShortVersionString`, with a one-line English comment
     naming both values so nobody "fixes" it back:

     ```toml
     # The tag gives 2.3, while the IPA reports 2.3.1 (build 63).
     version_source = "ipa"
     ```

2. **Sample a tint color** (when the project has no official brand color in
   its AltStore source — otherwise reuse the source's `tintColor` directly):
   call the existing sampler in `tools/render_news.py` →
   `extract_icon_color()` instead of re-implementing the PIL sampling (see
   AGENTS.md → [Icon Color Sampling](#icon-color-sampling-pil)):

   ```bash
   PYTHONPATH=tools uv run --python 3.11 --with pillow python3 -c "from render_news import extract_icon_color; from pathlib import Path; print(extract_icon_color(Path('apps/<AppName>/icon.webp')))"
   ```

   Use the icon's real file name — after step 3b that is `icon.webp`; a `.png`
   path against a converted icon returns `None`.

   ⚠️ **Eyeball the result — human confirmation required.** Multi-color or
   pale icons may not have an obvious single brand color.

   ⚠️ **This is a one-decision step, not a research task.** Run the sampler,
   then the histogram at AGENTS.md → [Deciding the
   tint](../../../AGENTS.md#deciding-the-tint--one-histogram-then-stop), and
   branch. **Those two snippets are the whole toolkit** — do not write further
   Pillow code around them (crops at guessed coordinates, a bounding-box hunt
   for the accent colour, `colorsys` hue bucketing, another histogram at a
   different size); they read the same icon and print the same colours:

   - one saturated colour beside black/white → that is the tint;
   - **greys only → the icon is monochrome and the project has no brand
     colour**: pin a neutral grey scale in `news.toml` (step 6) and move on.
     Do **not** go looking for one in the project's site, CSS tokens, theme
     source, logo SVG or asset catalog — the histogram has already answered;
   - **several hues — two saturated colours, or a pastel/illustration or
     mascot icon** → ask the user right away, offering the histogram's
     colours and what each comes from ("the background", "the map pin"). A
     pastel icon's most common colour is usually its background, not a brand
     colour, so the pick is the user's, not another sampling pass.

   Worked examples: `apps/Iridium/`, `apps/iPadn/`, `apps/Orca/`.

3. **Write `news.toml`** with `name` and `tagline`; colors can be omitted.
   After a successful render, `render_news.py` writes the current derived
   palette as comments under `[colors]`. Those comments are informational and
   do not pin any colors. If the rendered palette needs app-specific contrast,
   add only the required active `[colors]` overrides to `news.toml`; all other
   colors remain auto-derived. Do not copy another app's active color pins.

   ⚠️ The `tagline` is the **abbreviated form of `subtitle`** drawn under the
   app name on the image — do not reuse the subtitle verbatim, and do not
   repeat words the name already carries ("PlayStation 3 emulator",
   "iOS/iPadOS"). It must render at full size (72px) in at most two lines
   (AGENTS.md → [The tagline](../AGENTS.md#the-tagline)); measure it with the
   snippet there before rendering.

   Then render the shared promo image (AGENTS.md → [Generating News
   Images](../AGENTS.md#generating-news-images)):

   ```bash
   uv run tools/render_news.py --out apps/<AppName>
   ```

   Renders `apps/<AppName>/images/news.webp` (1600x1200, 4:3, lossy WebP at
   q90) into the working tree (do not auto-commit). It reads the icon by
   stem, so it must run **after** step 3b converted it to `icon.webp`. The
   image is drawn entirely with Pillow — no external rasterizer — and the
   script's inline PEP 723 metadata names Pillow, so `uv run` supplies it;
   bare `python3 tools/render_news.py` skips that metadata and fails with an
   import error.

4. **Generate `apps.json`** — **never hand-edit it**:

   ```bash
   cd apps/<AppName> && uvx altgen -c config.toml
   ```

   ⚠️ **After ANY `config.toml` change, regenerate** — never leave config and
   `apps.json` out of sync. If rate-limited or fetching from a private repo,
   use `GITHUB_TOKEN=$(gh auth token) uvx altgen -c config.toml`. This local
   run only **verifies** `config.toml` — the resulting `apps.json` is
   gitignored (it won't show in `git status`). The workflow
   (`.github/workflows/update.yml`) regenerates and commits the real
   `apps.json` — same as `all-apps.json` — after your change merges.

5. **Do NOT commit `all-apps.json`** — like `apps.json`, the repo-root JSON is
   generated and committed by the CI workflow
   (`.github/workflows/update.yml`) after your change merges; never commit
   either file locally. To verify the new app's source after its `config.toml`
   is written, the single-app form is fine: `./update.sh <AppName>` only
   regenerates this app's `apps.json` (no other app is touched). It still
   rewrites the tracked `all-apps.json`, so an unstaged `M` shows in
   `git status` — leave it for the workflow. Your change ships only
   `apps/<AppName>/` plus the README entry.

6. **Add the README entries with the helper** — do not hand-edit their
   headings or placement. First write the two one-line descriptions, following
   the subtitle anchor rule below, then run from the repository root:

   ```bash
   uv run tools/manage_readme_entry.py <AppName> \
     --readme-description "One-line description in the app's own language" \
     --readme-cn-description "一行中文描述"
   ```

   The helper reads `[app].name`, the actual local `icon.*` filename, and the
   link from `[source].website` (falling back to `[github].repo`). It inserts
   the entry before the first display name that sorts after it, using the same
   position in `README.md` and `README_CN.md`; it does not reorder existing
   entries. It checks that both README heading lists already have the same
   order and refuses duplicates. Pass `--url <URL>` only when the app should
   link somewhere other than the configured website/repository. Use `--dry-run`
   to check placement without writing.

   The generated heading uses the real repo-relative icon path, keeps the icon
   outside the app-name link, and sets `align="top"`:

   ```html
   ### <img src="apps/<AppName>/icon.webp" alt="<AppName> icon" width="24" align="top"> <a href="https://github.com/owner/name"><AppName></a>
   ```

   ⚠️ `config.toml` `[app] subtitle` is the anchor for all three texts
   (AGENTS.md → [Three texts, one
   anchor](../AGENTS.md#three-texts-one-anchor)): the README line **starts
   with the subtitle** and may add one concrete detail after ` — `, drawn from
   the project's own README (a requirement, a platform, a headline feature) —
   never a rewording of the same sentence. `description` stays the upstream
   paragraph.

   ⚠️ The language rule is asymmetric (AGENTS.md → [README
   Entries](../AGENTS.md#readme-entries)): `README.md` keeps each app in its
   **own** language — a Chinese-only project keeps its Chinese description
   there, an English app gets English — while `README_CN.md` is **always
   Chinese**, so an English app's line is a translation. Never invent an
   English blurb for a Chinese-only project. `config.toml` `subtitle` /
   `description` follow `README.md` (the app's own language).

   If the catalog text ends up English (an English app, or a Chinese app whose
   `config.toml` fields are English), add the site's Chinese overlay entry to
   `site/i18n/zh.json`, keyed by bundle identifier:

   ```json
   "app.example.Example": {
     "subtitle": "副标题的翻译（短句，不含 README 的补充）",
     "description": "config.toml 的 description 的翻译"
   }
   ```

   An app whose catalog text is already Chinese needs no entry — the page
   falls back to it. Nothing else is needed for the site: `tools/build_site.py`
   folds the file into `config.json` during the Pages build, so **do not run it
   (or `tools/make_proxy.py`) locally to verify** — CI builds both after the
   change merges, and a key that matches no bundle identifier is reported
   there.

7. **Final warnings** — this is the LAST step. Before finishing, check for
    the conditions below and output an explicit warning for each one that
    applies. These warnings are required — never end the add-app flow silently
    when they apply.

    - **No screenshots found.** If step 3 could not obtain any screenshots
      (empty `apps/<AppName>/images/`, no `screenshots` field in the source, no
      `images`/`assets` folder in the repo, broken URLs, …), warn:

      ```
      ⚠️ Warning: no screenshots found for <AppName> — apps/<AppName>/images/ is
      empty. The app will show without screenshots in the gallery. When you have
      screenshots, drop them into apps/<AppName>/images/ and update the
      `[app] screenshots` list in config.toml (then regenerate apps.json).
      ```

    - **Multiple downloaded screenshot candidates need the user's choice.** If
      step 3 downloaded multiple upstream screenshots and left them for the user
      to review, warn:

      ```
      ⚠️ Warning: downloaded multiple screenshot candidates for <AppName> and
      left them for your review: <file1.webp>, <file2.webp>, … . No screenshots
      were selected automatically. Choose which files to include and update the
      `[app] screenshots` list in apps/<AppName>/config.toml (then regenerate
      apps.json).
      ```

      List the actual `.webp` filenames. This warning does not apply when the
      user supplied the screenshots or when there is only one candidate.

    - **`version_source = "ipa"` was set.** If step 2f/4 set
      `version_source = "ipa"` because the configured tag/release-name/release-body/
      filename version differs from the IPA's `CFBundleShortVersionString`, warn:

      ```
      ⚠️ Warning: <AppName> uses version_source = "ipa" (configured source gives
      <derived>, ipa reports <ipa-version>). Every CI run will download each ipa
      to read its version. This is correct here, but it is a recurring cost — keep
      it only while the mismatch exists.
      ```

      Fill in `<derived>` and `<ipa-version>` with the actual values from step 2f.

## Checklist

- [ ] `config.toml` copied from `apps/PiliPlus/config.toml` (read at run time, not from memory) — shared header/section order/wording/URLs left untouched, only app-specific values replaced
- [ ] GitHub repository `description` checked alongside README for product/service identity; app copy preserves that identity when no AltStore app metadata supplies it
- [ ] fields extracted from the project's own AltStore source (when one exists); `category` taken from `apps[0].category` when present and valid, else chosen manually; `tintColor` normalized to `#RRGGBB`
- [ ] `[app] category` set to one of `developer`, `entertainment`, `games`, `lifestyle`, `other`, `photo-video`, `social`, `utilities`
- [ ] `bundle_identifier` and `min_os_version` from the source or the ipa (`tools/ipa_bundle_id.py`) — no `com.example.*` placeholder
- [ ] `versions[0].version` matches IPA `CFBundleShortVersionString`, and `versions[0].buildVersion` independently matches `CFBundleVersion` when build metadata exists; never append the build number to `version`
- [ ] `version_source = "ipa"` is used only when stable tag/release-name/release-body/filename metadata cannot derive the IPA short version; build-number mismatches are fixed through their own `build_version_source` / `build_version_pattern`
- [ ] every version regex accepts both `1.2.3` and `1.2` — the patch group is optional, `(\d+\.\d+(?:\.\d+)?)`, never a hard `\d+\.\d+\.\d+`
- [ ] ipa deleted afterwards
- [ ] `apps/<AppName>/{config.toml, news.toml, icon.<ext>, images/*}` all present
- [ ] icon and screenshots converted to WebP (step 3b) **before** rendering news; every `icon_url`, README `src` and `[app] screenshots` entry names the `.webp` file
- [ ] `icon.webp` follows the source priority: render a complete repo `.icon` bundle with `tools/render_icon.py`; otherwise use a suitable repo raster (default light `AppIcon.png` from a `*.appiconset`); otherwise extract from the ipa with `tools/ipa_icon.py` — re-check it did not land on `AppIcon-Dark.png`, check size, and report a small icon to the user
- [ ] if `ipa_icon.py` exits 2, showed all candidates and paused for the user's choice; copied only the chosen candidate under the `icon` stem before WebP conversion
- [ ] icon/screenshots hosted locally and referenced via `bebound/AltGallery` raw URLs (never the source's remote URLs)
- [ ] only iPhone-sized screenshots downloaded (portrait, ratio ~1.7–2.2) — filtered by pixel dimensions, never by viewing the images
- [ ] screenshots neither analyzed nor cropped nor culled; every candidate kept under its original stem (now `.webp`) and listed for the user to pick and rename
- [ ] user-supplied screenshots kept under their original names and converted to WebP with everything else, referenced as `.webp` in `[app] screenshots`
- [ ] `apps.json` regenerated after the last config change; never hand-edited; gitignored (not committed)
- [ ] `all-apps.json` NOT touched — CI workflow regenerates and commits it
- [ ] `images/news.webp` rendered; not auto-committed
- [ ] `uv run tools/manage_readme_entry.py` added both README entries in matching
      display-name order, with the real icon path and `align="top"`
- [ ] README line starts with `config.toml` `subtitle`, plus at most one detail clause
- [ ] `README.md` keeps the project's own language, `README_CN.md` carries a Chinese description (translated when the app is English)
- [ ] `site/i18n/zh.json` entry added when the catalog text is English (skipped when it is already Chinese) — no local `build_site.py` / `make_proxy.py` run, CI builds both
- [ ] if no screenshots could be found, the user was explicitly warned (never proceed silently)
- [ ] if multiple upstream screenshot candidates were downloaded for user selection, the final report warned the user and listed their `.webp` filenames
- [ ] if `version_source = "ipa"` was set, the final report included the warning with the derived vs. ipa version values (never proceed silently)
