(() => {
  "use strict";

  const RAW_HOST = "https://raw.githubusercontent.com/";
  const RELEASE_DOWNLOAD = /^https:\/\/github\.com\/[^/]+\/[^/]+\/releases\/(?:latest\/)?download\//;
  const DEFAULT_PROXY_PREFIX = "https://gh-proxy.com/";
  const STORE_KEY = { lang: "altgallery.lang", mode: "altgallery.mode" };
  const SVG_NS = "http://www.w3.org/2000/svg";
  const RECENT_LIMIT = 12; // apps in the "recently updated" rail
  const RECENT_SPEED = 34; // px per second the rail drifts while idle
  const RECENT_RESTART_MS = 800;

  // Filled by boot() from catalog.json; null while the page is loading.
  let data = null;
  let appById = new Map();

  // preview.html inlines the full source; the deployed page fetches a compact catalog.
  const EMBEDDED = window.__ALTGALLERY_DATA__ || null;
  const ICON_CACHE = "altgallery-icons-v3";
  const ICON_CACHE_LIMIT = 512;
  const iconRefreshes = new Map();
  const appDetailsInFlight = new Map();
  let catalogSnapshot = "";

  const state = {
    lang: "en",
    mirror: false,
    query: "",
    category: "all",
    sort: "updated",
    modalId: null,
    lastFocus: null,
    sheetPushed: false,
    locked: false,
    recentDrawn: false,
    gridDrawn: false
  };

  const STRINGS = {
    en: {
      "lang.label": "Language",
      "mode.label": "Connection",
      "mode.direct": "Direct",
      "mode.mirror": "Mirror",
      "nav.label": "Sections",
      "nav.overview": "Overview",
      "nav.library": "Library",
      "hero.eyebrow": "AltStore sources",
      "hero.sub": "Curated AltStore sources for open-source iOS apps on GitHub.",
      "hero.clients": "Works with AltStore, SideStore, LiveContainer and other compatible clients.",
      "hero.addAll": "Add all sources",
      "hero.repo": "Star on GitHub",
      "hero.starNote": "Like AltGallery? Star it to help others find it.",
      "hero.scroll": "Browse the library",
      "hero.modeDirect": "Links and downloads use github.com directly.",
      "hero.modeMirror": "Links and downloads go through gh-proxy.com.",
      "stats.apps": "{n} apps",
      "stats.updated": "Updated {d}",
      "updates.title": "Recently updated",
      "updates.badge": "New update",
      "rail.prev": "Previous updates",
      "rail.next": "Next updates",
      "search.placeholder": "Search apps, developers or keywords",
      "search.label": "Search apps",
      "apps.collection": "The collection",
      "apps.title": "All apps",
      "apps.sortLabel": "Sort",
      "sort.updated": "Recently updated",
      "sort.name": "Name A–Z",
      "category.label": "Category",
      "category.all": "All",
      "category.developer": "Developer",
      "category.entertainment": "Entertainment",
      "category.games": "Games",
      "category.lifestyle": "Lifestyle",
      "category.photo-video": "Photo & Video",
      "category.social": "Social",
      "category.utilities": "Utilities",
      "apps.count": "{n} apps",
      "apps.empty": "No apps match your filters.",
      "load.loading": "Loading the catalog…",
      "load.error": "Could not load the catalog. Check your connection and reload.",
      "card.add": "Add source",
      "card.addShort": "Add",
      "card.open": "View details for {name}",
      "card.version": "v{v}",
      "card.minOS": "iOS {v}+",
      "card.updated": "Updated {d}",
      "card.about": "About",
      "card.screenshots": "Screenshots",
      "card.screenshotAlt": "Screenshot {n}",
      "card.shotsPrev": "Previous screenshots",
      "card.shotsNext": "More screenshots",
      "card.notes": "Release notes",
      "card.github": "GitHub",
      "card.download": "Download IPA",
      "card.installOptions": "Install with…",
      "card.installAltStore": "Install with AltStore",
      "card.installSideStore": "Install with SideStore",
      "card.installFeather": "Install with Feather",
      "card.installLiveContainer": "Install with LiveContainer",
      "modal.close": "Close",
      "footer.note": "Catalog generated from GitHub Releases with AltGen; sources refresh every 6 hours.",
      "footer.request": "Request an app"
    },
    zh: {
      "lang.label": "语言",
      "mode.label": "连接方式",
      "mode.direct": "直连",
      "mode.mirror": "镜像",
      "nav.label": "页面导航",
      "nav.overview": "概览",
      "nav.library": "应用库",
      "hero.eyebrow": "AltStore 软件源",
      "hero.sub": "精选 AltStore 软件源：汇聚 GitHub 上的开源 iOS 应用",
      "hero.clients": "兼容 AltStore、SideStore、LiveContainer 等客户端。",
      "hero.addAll": "添加全部源",
      "hero.repo": "在 GitHub 点个 Star",
      "hero.starNote": "喜欢 AltGallery？点个 Star，让更多人发现它。",
      "hero.scroll": "浏览应用库",
      "hero.modeDirect": "链接和下载直连 GitHub。",
      "hero.modeMirror": "链接和下载经由 gh-proxy.com 镜像。",
      "stats.apps": "{n} 个 App",
      "stats.updated": "更新于 {d}",
      "updates.title": "最近更新",
      "updates.badge": "最近更新",
      "rail.prev": "上一组更新",
      "rail.next": "下一组更新",
      "search.placeholder": "搜索 App、开发者或关键词",
      "search.label": "搜索 App",
      "apps.collection": "精选合集",
      "apps.title": "全部 App",
      "apps.sortLabel": "排序",
      "sort.updated": "最近更新",
      "sort.name": "名称 A–Z",
      "category.label": "分类",
      "category.all": "全部",
      "category.developer": "开发者",
      "category.entertainment": "娱乐",
      "category.games": "游戏",
      "category.lifestyle": "生活",
      "category.photo-video": "照片与视频",
      "category.social": "社交",
      "category.utilities": "工具",
      "apps.count": "{n} 个 App",
      "apps.empty": "没有匹配的 App。",
      "load.loading": "正在加载目录…",
      "load.error": "无法加载目录，请检查网络后刷新。",
      "card.add": "添加源",
      "card.addShort": "添加",
      "card.open": "查看 {name} 详情",
      "card.version": "v{v}",
      "card.minOS": "iOS {v}+",
      "card.updated": "更新于 {d}",
      "card.about": "简介",
      "card.screenshots": "截图",
      "card.screenshotAlt": "截图 {n}",
      "card.shotsPrev": "上一组截图",
      "card.shotsNext": "下一组截图",
      "card.notes": "发布说明",
      "card.github": "GitHub",
      "card.download": "下载 IPA",
      "card.installOptions": "选择安装方式",
      "card.installAltStore": "用 AltStore 安装",
      "card.installSideStore": "用 SideStore 安装",
      "card.installFeather": "用 Feather 安装",
      "card.installLiveContainer": "用 LiveContainer 安装",
      "modal.close": "关闭",
      "footer.note": "目录由 AltGen 从 GitHub Releases 生成，每 6 小时更新一次。",
      "footer.request": "请求添加 App"
    }
  };

  function t(key, vars) {
    const table = STRINGS[state.lang] || STRINGS.en;
    let text = table[key] !== undefined ? table[key] : (STRINGS.en[key] || key);
    if (vars) {
      for (const [name, value] of Object.entries(vars)) {
        text = text.replaceAll("{" + name + "}", String(value));
      }
    }
    return text;
  }

  function storeRead(key) {
    try { return window.localStorage.getItem(key); } catch (error) { return null; }
  }
  function storeWrite(key, value) {
    try { window.localStorage.setItem(key, value); } catch (error) { /* private mode */ }
  }

  function reduceMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function h(tag, attrs, ...children) {
    const element = document.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === undefined || value === null || value === false) continue;
        if (key === "class") element.className = value;
        else if (key === "text") element.textContent = value;
        else if (key === "style") element.style.cssText = value;
        else if (key.startsWith("on") && typeof value === "function") {
          element.addEventListener(key.slice(2).toLowerCase(), value);
        } else {
          element.setAttribute(key, value === true ? "" : value);
        }
      }
    }
    for (const child of children.flat()) {
      if (child === undefined || child === null || child === false) continue;
      element.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return element;
  }

  function svgIcon(pathData, size) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("width", size || 14);
    svg.setAttribute("height", size || 14);
    svg.setAttribute("aria-hidden", "true");
    for (const d of pathData) {
      const path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", d);
      path.setAttribute("fill", "none");
      path.setAttribute("stroke", "currentColor");
      path.setAttribute("stroke-width", "1.7");
      path.setAttribute("stroke-linecap", "round");
      path.setAttribute("stroke-linejoin", "round");
      svg.append(path);
    }
    return svg;
  }
  const PLUS_ICON = ["M8 3.4v9.2", "M3.4 8h9.2"];
  const CHEV_RIGHT = ["M6.4 3.6 10.8 8l-4.4 4.4"];
  const CHEV_LEFT = ["M9.6 3.6 5.2 8l4.4 4.4"];
  const CHEV_DOWN = ["M3.6 5.2 8 9.6l4.4-4.4"];
  const INSTALL_CLIENTS = [
    { scheme: "livecontainer", label: "card.installLiveContainer", event: "Install with LiveContainer" },
    { scheme: "altstore", label: "card.installAltStore", event: "Install with AltStore" },
    { scheme: "sidestore", label: "card.installSideStore", event: "Install with SideStore" },
    { scheme: "feather", urlFormat: "path", label: "card.installFeather", event: "Install with Feather" }
  ];

  function proxyPrefix() {
    return (data && data.proxyPrefix) || DEFAULT_PROXY_PREFIX;
  }

  function proxyURL(url) {
    if (!state.mirror || !url) return url;
    if (url.startsWith(RAW_HOST) || RELEASE_DOWNLOAD.test(url)) return proxyPrefix() + url;
    return url;
  }

  // Generated catalog/detail records point directly at local media/ paths;
  // non-local fallback images still follow the Direct/Mirror setting.
  function assetURL(url) {
    return proxyURL(url);
  }

  function displayIconBlob(image, blob) {
    const objectURL = URL.createObjectURL(blob);
    const release = () => URL.revokeObjectURL(objectURL);
    image.addEventListener("load", release, { once: true });
    image.addEventListener("error", release, { once: true });
    image.src = objectURL;
  }

  function iconCacheKey(bundleID) {
    const key = ".altgallery-icon-cache/" + encodeURIComponent(bundleID);
    return new URL(key, window.location.href).href;
  }

  function fetchIcon(url) {
    const pending = iconRefreshes.get(url);
    if (pending) return pending;

    const task = fetch(url, { cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error(url + ": HTTP " + response.status);
      return {
        blob: await response.blob(),
        contentType: response.headers.get("content-type") || ""
      };
    }).finally(() => iconRefreshes.delete(url));
    iconRefreshes.set(url, task);
    return task;
  }

  function storeCachedIcon(cache, key, hash, asset) {
    if (!cache) return;
    const headers = new Headers({ "X-AltGallery-Icon-Hash": hash });
    if (asset.contentType) headers.set("Content-Type", asset.contentType);
    cache.put(key, new Response(asset.blob, { headers })).then(async () => {
      const keys = await cache.keys();
      const excess = keys.length - ICON_CACHE_LIMIT;
      if (excess > 0) {
        await Promise.all(keys.slice(0, excess).map((request) => cache.delete(request)));
      }
    }).catch(() => {});
  }

  async function loadCachedIcon(image, bundleID, hash, url) {
    let cache = null;
    let key = null;
    let hasCachedIcon = false;
    try {
      cache = await window.caches.open(ICON_CACHE);
      key = iconCacheKey(bundleID);
      const cached = await cache.match(key);
      if (cached) {
        const cachedHash = cached.headers.get("X-AltGallery-Icon-Hash");
        displayIconBlob(image, await cached.blob());
        hasCachedIcon = true;
        // Matching content hashes mean the cached bytes are already current.
        if (cachedHash === hash) return;
      }
    } catch (error) {
      // Cache Storage may be unavailable or full; network loading still works.
    }

    try {
      const asset = await fetchIcon(url);
      storeCachedIcon(cache, key, hash, asset);
      displayIconBlob(image, asset.blob);
    } catch (error) {
      if (!hasCachedIcon) image.src = url;
    }
  }

  let iconObserver = null;
  if ("IntersectionObserver" in window) {
    iconObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        iconObserver.unobserve(entry.target);
        const url = entry.target.dataset.iconCacheUrl;
        delete entry.target.dataset.iconCacheUrl;
        if (url) {
          loadCachedIcon(
            entry.target,
            entry.target.dataset.bundleID,
            entry.target.dataset.iconHash,
            url
          );
        }
      });
    }, { rootMargin: "300px" });
  }

  function queueIconLoad(image, bundleID, source, hash) {
    if (typeof hash !== "string" || !/^[0-9a-f]{16}$/.test(hash)) {
      image.src = source;
      return;
    }
    let url;
    try {
      url = new URL(source, window.location.href);
      // Keep the on-disk filename stable while giving CDNs a versioned cache key.
      url.searchParams.set("v", hash);
    } catch (error) {
      image.src = source;
      return;
    }
    if (!("caches" in window) || url.origin !== window.location.origin) {
      image.src = url.href;
      return;
    }
    if (image.loading === "lazy" && iconObserver) {
      image.dataset.iconCacheUrl = url.href;
      image.dataset.iconHash = hash;
      image.dataset.bundleID = bundleID;
      iconObserver.observe(image);
    } else {
      loadCachedIcon(image, bundleID, hash, url.href);
    }
  }

  function addSourceLink(url) {
    return "https://altdirect.app/?url=" + encodeURIComponent(url);
  }

  function clientInstallURL(scheme, url, format) {
    if (!url) return "";
    try {
      const download = new URL(proxyURL(url));
      if (download.protocol !== "https:") return "";
      if (format === "path") return scheme + "://install/" + download.href;
      return scheme + "://install?url=" + encodeURIComponent(download.href);
    } catch (error) {
      return "";
    }
  }

  // Mirror subscription points at the prepared *-proxy.json files, whose
  // assets and downloads are already rewritten to gh-proxy.com. Prefixing the
  // plain source instead would leave AltStore fetching GitHub directly.
  function subscribeURL(app) {
    if (!state.mirror) return app.source || data.allSource;
    return proxyPrefix() + (app.sourceProxy || data.allSourceProxy);
  }

  function safeTint(value) {
    return typeof value === "string" && /^#[0-9a-fA-F]{3,8}$/.test(value) ? value : "";
  }

  function tintStyle(value) {
    const tint = safeTint(value);
    return tint ? "--tint:" + tint : "";
  }

  function dateValue(value) {
    if (!value) return null;
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
      const parts = value.split("-").map(Number);
      return new Date(parts[0], parts[1] - 1, parts[2]);
    }
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }

  // One date formatter and one collator per language, built on first use.
  // Constructing a DateTimeFormat costs about half a millisecond, and a render
  // asks for one per card: rebuilt per keystroke in the search field, that is
  // tens of milliseconds of nothing but locale setup.
  const intl = { lang: "", date: null, collator: null };

  function intlFor() {
    if (intl.lang !== state.lang) {
      intl.lang = state.lang;
      intl.date = new Intl.DateTimeFormat(state.lang === "zh" ? "zh-CN" : "en-US", {
        year: "numeric",
        month: "short",
        day: "numeric"
      });
      intl.collator = new Intl.Collator(state.lang === "zh" ? "zh-CN" : "en", {
        sensitivity: "base",
        numeric: true
      });
    }
    return intl;
  }

  function fmtDate(value) {
    const date = dateValue(value);
    if (!date) return "";
    return intlFor().date.format(date);
  }

  function fmtSize(bytes) {
    if (!bytes || bytes <= 0) return "";
    const mb = bytes / (1024 * 1024);
    if (mb >= 1) return mb.toFixed(1) + " MB";
    return Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  function collator() {
    return intlFor().collator;
  }

  // AltStore sources carry one language per app, so the page's Chinese text
  // lives in site/i18n/zh.json, keyed by bundle identifier. An app with no
  // entry keeps its catalog text — the Chinese-only projects already ship
  // theirs in Chinese, and the English projects keep the English original
  // until a translation is added.
  function localizedField(app, field) {
    const table = app.i18n && app.i18n[state.lang];
    const value = table && table[field];
    return (value && String(value).trim()) || app[field] || "";
  }

  function appSubtitle(app) {
    return localizedField(app, "subtitle");
  }

  function appDescription(app) {
    return localizedField(app, "description") || appSubtitle(app);
  }

  const CATEGORY_ORDER = ["developer", "entertainment", "games", "lifestyle", "photo-video", "social", "utilities"];

  function categoryLabel(category) {
    if (!category) return "";
    const key = "category." + category;
    const value = t(key);
    return value === key ? category : value;
  }

  function categories() {
    const seen = new Set();
    for (const app of data.apps) {
      if (app.category) seen.add(app.category);
    }
    return CATEGORY_ORDER.filter((category) => seen.has(category));
  }

  function matches(app) {
    if (state.category !== "all" && app.category !== state.category) return false;
    const terms = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return true;
    const texts = [app.name, app.developer, app.subtitle, app.description, app.bundleID, categoryLabel(app.category)];
    // Every language is searchable, so a Chinese query finds an English app.
    for (const table of Object.values(app.i18n || {})) {
      texts.push(table.subtitle, table.description);
    }
    const haystack = texts.filter(Boolean).join("\n").toLowerCase();
    return terms.every((term) => haystack.includes(term));
  }

  // An app whose name matches the query ranks above one that only matched its
  // description, so the obvious candidate is never buried by the default
  // date order. The rank is a prefix to the normal sort, not a replacement:
  // within each group the chosen sort still applies.
  function nameRank(app) {
    const query = state.query.trim().toLowerCase();
    if (!query) return 0;
    const name = String(app.name || "").toLowerCase();
    if (!name) return 2;
    if (name.includes(query)) return 0;
    const terms = query.split(/\s+/).filter(Boolean);
    return terms.some((term) => name.includes(term)) ? 1 : 2;
  }

  function visibleApps() {
    const list = data.apps.filter(matches);
    const compare = collator();
    const rank = new Map(list.map((app) => [app, nameRank(app)]));
    if (state.sort === "name") {
      list.sort((a, b) => rank.get(a) - rank.get(b) || compare.compare(a.name, b.name));
    } else {
      list.sort((a, b) => rank.get(a) - rank.get(b) || (b.date || "").localeCompare(a.date || "") || compare.compare(a.name, b.name));
    }
    return list;
  }

  const $ = (selector) => document.querySelector(selector);
  const grid = $("#grid");
  const modal = $("#modal");
  const modalPanel = modal.querySelector(".modal-panel");
  const modalBody = $("#modal-body");
  const updatesTrack = $("#updates-track");
  const railViewport = $("#rail-viewport");
  const categoryFilters = $("#category-filters");
  let closeTimer = 0;
  let scrollFrame = 0;
  // The recent rail is a native horizontal scroller over repeated card sets.
  let railApps = [];
  let railResizeTimer = 0;
  let railHover = false;
  let railInView = true;
  let nativeRecycle = null;
  let nativeRailFingerDown = false;
  let nativeRailInteractedSinceBuild = false;
  let nativeRailDrifting = false;
  let nativeRailDriftFrame = 0;
  let nativeRailDriftLastFrame = 0;
  let nativeRailDriftPosition = 0;
  let nativeRailRestartTimer = 0;
  let nativeRailSettleTimer = 0;
  let nativeRailInitialFrame = 0;
  let nativeRailScrolling = false;
  let nativeRailExpectedScrollLeft = null;
  let nativeRailLastPosition = 0;
  const SUPPORTS_NATIVE_SCROLLEND = "onscrollend" in updatesTrack;

  function applyLabels() {
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    // The title the search results and the browser tab show. site/index.html
    // carries the English one for crawlers that never run this script; a
    // language switch re-labels it here.
    document.title = state.lang === "zh"
      ? "AltGallery — GitHub 开源 iOS 应用 AltStore 软件源"
      : "AltGallery — AltStore Sources for iOS Apps on GitHub";

    document.querySelectorAll("[data-i18n]").forEach((element) => {
      element.textContent = t(element.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      element.setAttribute("placeholder", t(element.dataset.i18nPlaceholder));
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((element) => {
      element.setAttribute("aria-label", t(element.dataset.i18nAria));
    });
    document.querySelectorAll("#lang-seg button").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.lang === state.lang));
    });
    document.querySelectorAll("#mode-seg button").forEach((button) => {
      button.setAttribute("aria-pressed", String((button.dataset.mode === "mirror") === state.mirror));
    });
    document.querySelectorAll("#sort-seg button").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.sort === state.sort));
      button.disabled = !data;
    });
    $("#mode-note").textContent = t(state.mirror ? "hero.modeMirror" : "hero.modeDirect");
    syncUmamiMode();
    if (!data) $("#hero-meta").textContent = t("load.loading");
  }

  function applyData() {
    const parts = [
      t("stats.apps", { n: data.apps.length }),
      data.updated ? t("stats.updated", { d: fmtDate(data.updated) }) : ""
    ].filter(Boolean);
    const metaNodes = [];
    parts.forEach((part, index) => {
      if (index > 0) metaNodes.push(h("span", { class: "sep", text: "·" }));
      metaNodes.push(h("span", { text: part }));
    });
    $("#hero-meta").replaceChildren(...metaNodes);

    $("#brand").href = data.repo || "#";
    $("#repo-btn").href = data.repo || "#";
    $("#brand-mark").src = assetURL(data.icon);
    $("#hero-icon").src = assetURL(data.icon);
    $("#add-all").href = addSourceLink(state.mirror ? proxyPrefix() + data.allSourceProxy : data.allSource);
    $("#add-all").removeAttribute("aria-disabled");
    $("#add-all-icon").replaceChildren(svgIcon(PLUS_ICON, 14));
    $("#footer-source").href = data.allSource;
    $("#footer-source").textContent = "all-apps.json";
    $("#footer-proxy").href = proxyPrefix() + data.allSourceProxy;
    $("#footer-proxy").textContent = "all-apps-proxy.json";

    $("#search").disabled = false;
    grid.setAttribute("aria-busy", "false");
  }


  function watchIconImage(icon, tile) {
    // The letter is only a placeholder: hide it as soon as the real icon is
    // painted, or it shows through a transparent icon. A failed load keeps
    // the letter and drops the image.
    const showIcon = () => tile.classList.add("has-icon");
    icon.addEventListener("load", showIcon);
    icon.addEventListener("error", () => icon.remove());
    // A cached image can finish before the listener above is attached.
    if (icon.complete && icon.naturalWidth > 0) showIcon();
  }

  function iconTile(app, className) {
    const tile = h("span", { class: "icon-tile " + className, style: tintStyle(app.tint) });
    tile.append(h("span", { class: "icon-letter", "aria-hidden": "true", text: (app.name || "?").slice(0, 1).toUpperCase() }));
    if (app.icon) {
      const icon = h("img", { alt: "", loading: "lazy", decoding: "async" });
      watchIconImage(icon, tile);
      tile.append(icon);
      queueIconLoad(icon, app.bundleID, assetURL(app.icon), app.iconHash);
    }
    return tile;
  }

  // The rail renders its own promo tile in markup instead of loading the
  // generated news.webp: a pale tint gradient with the two radial glows, the
  // rounded icon with a "NEW UPDATE" badge, and the name + tagline — the same
  // language as tools/render_news.py, but sharp at any size and cheap to load.
  function recentCard(app, index) {
    const tint = tintStyle(app.tint) || tintStyle(data.tint);
    const tintAlt = safeTint(data.tint) ? "--tint-alt:" + safeTint(data.tint) : "";
    const style = [tint, tintAlt, state.recentDrawn ? "" : "--i:" + index].filter(Boolean).join(";");
    const tagline = appSubtitle(app).trim();
    const meta = [app.version ? t("card.version", { v: app.version }) : "", fmtDate(app.date)].filter(Boolean).join(" · ");

    const promo = h(
      "span",
      { class: "recent-media promo" },
      h(
        "span",
        { class: "promo-left" },
        iconTile(app, "promo-icon"),
        h("span", { class: "promo-badge", text: t("updates.badge") })
      ),
      h(
        "span",
        { class: "promo-copy" },
        h("span", { class: "promo-name", text: app.name }),
        tagline ? h("span", { class: "promo-tagline", text: tagline }) : null
      )
    );

    const chevron = svgIcon(CHEV_RIGHT, 14);
    chevron.classList.add("recent-chev");

    return h(
      "button",
      {
        type: "button",
        class: "recent-card" + (state.recentDrawn ? "" : " enter"),
        style,
        "data-id": app.bundleID,
        "aria-haspopup": "dialog",
        "aria-label": t("card.open", { name: app.name })
      },
      promo,
      h("span", { class: "recent-caption" }, h("span", { class: "recent-meta", text: meta }), chevron)
    );
  }


  function nativeRailSetWidth() {
    return nativeRecycle ? nativeRecycle.setWidth : 0;
  }

  function measureNativeRailSetWidth() {
    if (!nativeRecycle) return 0;
    const firstCard = updatesTrack.querySelector(".recent-card");
    if (!firstCard) return 0;
    const cardWidth = firstCard.getBoundingClientRect().width;
    const gap = parseFloat(window.getComputedStyle(updatesTrack).columnGap) || 0;
    nativeRecycle.setWidth = nativeRecycle.cardCount * (cardWidth + gap);
    return nativeRecycle.setWidth;
  }

  function writeNativeRailPosition(position) {
    nativeRailExpectedScrollLeft = position;
    updatesTrack.scrollLeft = position;
    nativeRailLastPosition = position;
  }

  function placeNativeRailAtStart() {
    if (!nativeRecycle || nativeRailFingerDown || nativeRailScrolling || nativeRailInteractedSinceBuild || nativeRailDrifting) return;
    const width = nativeRailSetWidth();
    if (!width) return;
    const position = nativeRecycle.sideCopies * width;
    writeNativeRailPosition(position);
    nativeRailDriftPosition = position;
  }

  function stopNativeRailDrift() {
    window.clearTimeout(nativeRailRestartTimer);
    nativeRailRestartTimer = 0;
    window.cancelAnimationFrame(nativeRailDriftFrame);
    nativeRailDriftFrame = 0;
    nativeRailDriftLastFrame = 0;
    nativeRailDrifting = false;
    if (nativeRecycle) {
      nativeRailDriftPosition = updatesTrack.scrollLeft;
      nativeRailLastPosition = updatesTrack.scrollLeft;
    }
  }

  function nativeRailCanDrift() {
    return Boolean(
      nativeRecycle &&
      railInView &&
      !railHover &&
      !nativeRailFingerDown &&
      !nativeRailScrolling &&
      !state.modalId &&
      !document.hidden &&
      !reduceMotion() &&
      !updatesTrack.contains(document.activeElement)
    );
  }

  function startNativeRailDrift() {
    if (!nativeRailCanDrift() || nativeRailDriftFrame) return;
    nativeRailInteractedSinceBuild = true;
    nativeRailDriftPosition = updatesTrack.scrollLeft;
    nativeRailDriftLastFrame = 0;
    nativeRailDrifting = true;
    const tick = (now) => {
      nativeRailDriftFrame = 0;
      if (!nativeRailCanDrift()) {
        nativeRailDrifting = false;
        nativeRailDriftLastFrame = 0;
        return;
      }
      if (nativeRailDriftLastFrame) {
        const elapsed = Math.min(now - nativeRailDriftLastFrame, 50);
        nativeRailDriftPosition += RECENT_SPEED * elapsed / 1000;
        let next = Math.round(nativeRailDriftPosition);
        const width = nativeRailSetWidth();
        const max = updatesTrack.scrollWidth - updatesTrack.clientWidth;
        const center = max / 2;
        if (width > 0 && next > center + width / 2) {
          nativeRailDriftPosition -= width;
          next = Math.round(nativeRailDriftPosition);
        } else if (width > 0 && next < center - width / 2) {
          nativeRailDriftPosition += width;
          next = Math.round(nativeRailDriftPosition);
        }
        if (next !== updatesTrack.scrollLeft) updatesTrack.scrollLeft = next;
      }
      nativeRailDriftLastFrame = now;
      nativeRailDriftFrame = window.requestAnimationFrame(tick);
    };
    nativeRailDriftFrame = window.requestAnimationFrame(tick);
  }

  function syncNativeRailDrift() {
    if (!nativeRecycle || !nativeRailCanDrift()) {
      stopNativeRailDrift();
      return;
    }
    if (nativeRailDriftFrame || nativeRailRestartTimer) return;
    nativeRailRestartTimer = window.setTimeout(() => {
      nativeRailRestartTimer = 0;
      startNativeRailDrift();
    }, RECENT_RESTART_MS);
  }

  function cloneNativeRailSet() {
    const fragment = document.createDocumentFragment();
    nativeRecycle.realCards.forEach((realCard) => {
      const clone = realCard.cloneNode(true);
      clone.setAttribute("aria-hidden", "true");
      clone.inert = true;
      clone.tabIndex = -1;
      const app = appById.get(clone.dataset.id);
      clone.querySelectorAll(".icon-tile img").forEach((icon) => {
        watchIconImage(icon, icon.closest(".icon-tile"));
        if (!icon.getAttribute("src") && app && app.icon) {
          queueIconLoad(icon, app.bundleID, assetURL(app.icon), app.iconHash);
        }
      });
      fragment.append(clone);
    });
    return fragment;
  }

  function buildNativeRailCopies() {
    if (railApps.length < 2) return;
    const realCards = [...updatesTrack.querySelectorAll(".recent-card")];
    realCards.forEach((card) => card.classList.remove("enter"));
    const sideCopies = window.matchMedia("(hover: none) and (pointer: coarse)").matches ? 2 : 4;
    nativeRecycle = {
      cardCount: realCards.length,
      realCards,
      setWidth: 0,
      sideCopies
    };
    measureNativeRailSetWidth();

    const fragment = document.createDocumentFragment();
    for (let copy = 0; copy < sideCopies * 2 + 1; copy += 1) {
      if (copy === sideCopies) fragment.append(...realCards);
      else fragment.append(cloneNativeRailSet());
    }
    updatesTrack.replaceChildren(fragment);
    nativeRailFingerDown = false;
    nativeRailScrolling = false;
    nativeRailInteractedSinceBuild = false;
    placeNativeRailAtStart();
    nativeRailInitialFrame = window.requestAnimationFrame(() => {
      nativeRailInitialFrame = 0;
      placeNativeRailAtStart();
    });
    updateRailButtons();
  }

  window.addEventListener("load", () => {
    if (nativeRecycle) placeNativeRailAtStart();
  }, { once: true });

  function normalizeNativeRail() {
    if (!nativeRecycle || nativeRailFingerDown || nativeRailScrolling) return;
    const w = nativeRailSetWidth();
    if (!w) return;
    const max = updatesTrack.scrollWidth - updatesTrack.clientWidth;
    const k = Math.round((max / 2 - updatesTrack.scrollLeft) / w);
    const next = updatesTrack.scrollLeft + k * w;
    if (k !== 0 && next >= 0 && next <= max) writeNativeRailPosition(next);
    nativeRailDriftPosition = updatesTrack.scrollLeft;
    nativeRailLastPosition = updatesTrack.scrollLeft;
  }

  function finishNativeRailScroll() {
    if (!nativeRecycle) return;
    window.clearTimeout(nativeRailSettleTimer);
    nativeRailSettleTimer = 0;
    nativeRailScrolling = false;
    if (nativeRailFingerDown) return;
    normalizeNativeRail();
    updateRailButtons();
    syncNativeRailDrift();
  }

  function scheduleNativeRailSettleFallback() {
    window.clearTimeout(nativeRailSettleTimer);
    nativeRailSettleTimer = window.setTimeout(finishNativeRailScroll, 150);
  }

  function releaseNativeRailFinger() {
    if (!nativeRecycle || !nativeRailFingerDown) return;
    nativeRailFingerDown = false;
    if (SUPPORTS_NATIVE_SCROLLEND && nativeRailScrolling) return;
    scheduleNativeRailSettleFallback();
  }

  function pressNativeRailFinger() {
    if (!nativeRecycle) return;
    nativeRailInteractedSinceBuild = true;
    if (!nativeRailFingerDown) nativeRailLastPosition = updatesTrack.scrollLeft;
    nativeRailFingerDown = true;
    window.clearTimeout(nativeRailSettleTimer);
    nativeRailSettleTimer = 0;
    syncRailAuto();
  }

  function renderRecent() {
    if (!data) return;
    const compare = collator();
    // The rail shows the newest apps in a repeated native scroll track.
    railApps = data.apps
      .slice()
      .sort((a, b) => (b.date || "").localeCompare(a.date || "") || compare.compare(a.name, b.name))
      .slice(0, RECENT_LIMIT);
    $("#updates").hidden = railApps.length === 0;
    layoutRail();
    state.recentDrawn = true;
  }

  // A long app name has to stay on one line: shrink it until it fits the
  // promo column instead of wrapping (HermesEnabler, LiveContainer+SideStore).
  function fitPromoNames(cards) {
    const names = [];
    for (const card of cards) {
      if (!card.isConnected) continue;
      const name = card.querySelector(".promo-name");
      if (!name) continue;
      name.style.removeProperty("font-size");
      names.push(name);
    }
    // Reset every name before reading any of them: a write interleaved with a
    // read would force a layout per card.
    const sizes = names.map((name) => parseFloat(window.getComputedStyle(name).fontSize) || 0);
    names.forEach((name, index) => {
      let size = sizes[index];
      if (!size) return;
      // scrollWidth/clientWidth are whole pixels, so one scale can leave a
      // pixel or two over; a second pass settles it.
      for (let pass = 0; pass < 3; pass += 1) {
        name.style.fontSize = size.toFixed(1) + "px";
        const room = name.clientWidth;
        if (!room || name.scrollWidth <= room) break;
        size = Math.max(size * (room / name.scrollWidth) * 0.99, 9);
      }
    });
  }

  function layoutRail() {
    destroyRail();
    updatesTrack.replaceChildren();
    railApps.forEach((app, index) => updatesTrack.append(recentCard(app, index)));
    fitPromoNames([...updatesTrack.children]);
    updateRailButtons();
    if (railApps.length < 2) return;
    buildNativeRailCopies();
    syncRailAuto();
  }

  function destroyRail() {
    stopNativeRailDrift();
    window.cancelAnimationFrame(nativeRailInitialFrame);
    nativeRailInitialFrame = 0;
    window.clearTimeout(nativeRailSettleTimer);
    nativeRailSettleTimer = 0;
    nativeRecycle = null;
    nativeRailFingerDown = false;
    nativeRailInteractedSinceBuild = false;
    nativeRailScrolling = false;
    nativeRailExpectedScrollLeft = null;
  }

  function syncRailAuto() {
    syncNativeRailDrift();
  }

  function updateRailButtons() {
    const disabled = railApps.length < 2;
    $("#rail-prev").disabled = disabled;
    $("#rail-next").disabled = disabled;
  }

  function scrollRail(direction) {
    if (nativeRecycle) {
      nativeRailInteractedSinceBuild = true;
      stopNativeRailDrift();
    }
    const step = Math.max(updatesTrack.clientWidth * 0.8, 160) * direction;
    updatesTrack.scrollBy({ left: step, behavior: reduceMotion() ? "auto" : "smooth" });
  }

  function appendInline(parent, text) {
    const pattern = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`|(https?:\/\/[^\s<>()]+)/g;
    let last = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > last) parent.append(text.slice(last, match.index));
      if (match[1] !== undefined) {
        parent.append(h("a", { href: match[2], target: "_blank", rel: "noopener", text: match[1] }));
      } else if (match[3] !== undefined) {
        parent.append(h("strong", { text: match[3] }));
      } else if (match[4] !== undefined) {
        parent.append(h("code", { text: match[4] }));
      } else if (match[5] !== undefined) {
        const url = match[5].replace(/[.,;:!?]+$/, "");
        parent.append(h("a", { href: url, target: "_blank", rel: "noopener", text: url }));
      }
      last = pattern.lastIndex;
    }
    if (last < text.length) parent.append(text.slice(last));
  }

  // Minimal Markdown for release notes: headings, lists, links, bold, code,
  // fenced blocks and tables reduced to plain rows. Built from DOM nodes, so
  // nothing in the source text can inject markup.
  function markdown(text) {
    const root = h("div", { class: "md" });
    const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    let paragraph = [];
    let list = null;
    let listType = "";
    let codeLines = null;

    const flushParagraph = () => {
      if (!paragraph.length) return;
      const node = h("p");
      appendInline(node, paragraph.join(" ").trim());
      root.append(node);
      paragraph = [];
    };
    const flushList = () => {
      if (list) root.append(list);
      list = null;
      listType = "";
    };

    for (const rawLine of lines) {
      const line = rawLine.replace(/\s+$/, "");
      if (codeLines !== null) {
        if (/^\s*```/.test(line)) {
          root.append(h("pre", null, h("code", { text: codeLines.join("\n") })));
          codeLines = null;
        } else {
          codeLines.push(line);
        }
        continue;
      }
      if (/^\s*```/.test(line)) {
        flushParagraph();
        flushList();
        codeLines = [];
        continue;
      }
      if (!line.trim()) {
        flushParagraph();
        flushList();
        continue;
      }
      const heading = /^\s*#{1,6}\s+(.*)$/.exec(line);
      if (heading) {
        flushParagraph();
        flushList();
        const title = h("p", { class: "md-title" });
        appendInline(title, heading[1].replace(/\s*#+\s*$/, ""));
        root.append(title);
        continue;
      }
      if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
        flushParagraph();
        flushList();
        root.append(h("hr"));
        continue;
      }
      const bullet = /^\s*[-*+]\s+(.*)$/.exec(line);
      const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
      if (bullet || numbered) {
        flushParagraph();
        const type = bullet ? "ul" : "ol";
        if (listType !== type) {
          flushList();
          list = h(type);
          listType = type;
        }
        const item = h("li");
        appendInline(item, (bullet || numbered)[1]);
        list.append(item);
        continue;
      }
      if (list && /^\s{2,}\S/.test(line)) {
        const item = list.lastElementChild;
        if (item) {
          item.append(" ");
          appendInline(item, line.trim());
        }
        continue;
      }
      const quote = /^\s*>\s?(.*)$/.exec(line);
      if (quote) {
        flushList();
        paragraph.push(quote[1]);
        continue;
      }
      if (/^\s*\|.*\|\s*$/.test(line)) {
        flushParagraph();
        flushList();
        const cells = line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
        if (cells.every((cell) => /^:?-{2,}:?$/.test(cell))) continue;
        const row = h("p", { class: "md-row" });
        appendInline(row, cells.join("  ·  "));
        root.append(row);
        continue;
      }
      flushList();
      paragraph.push(line.trim());
    }
    if (codeLines !== null) {
      root.append(h("pre", null, h("code", { text: codeLines.join("\n") })));
    }
    flushParagraph();
    flushList();
    return root;
  }

  // Re-run by the window resize handler and by every image that finishes
  // loading: the strip's overflow is not known until the shots have laid out.
  let shotsSync = null;

  function notesPlaceholder(app) {
    const length = Math.max(0, Number(app.notesLength) || 0);
    if (!length) return null;
    // The sheet is hidden when this skeleton is first built, so estimate the
    // text width from the viewport rather than measuring its zero-width box.
    const padding = Math.max(22, Math.min(36, window.innerWidth * 0.032));
    const contentWidth = Math.max(0, window.innerWidth - padding * 2);
    const charsPerLine = Math.max(28, Math.min(68, Math.floor(contentWidth / 7.25)));
    const lineCount = Math.max(2, Math.min(12, Math.ceil(length / charsPerLine)));
    const lines = Array.from({ length: lineCount }, () => h("span"));
    return h(
      "section",
      { class: "m-section m-notes m-notes-placeholder" },
      h("h3", null, t("card.notes"), app.version ? h("span", { text: " · v" + app.version }) : null),
      h("div", { class: "notes-skeleton", "aria-hidden": "true" }, ...lines)
    );
  }

  function screenshotsBlock(app) {
    const list = (app.screenshots || []).slice(0, 20);
    const pendingCount = app.detailsLoaded ? 0 : Number(app.screenshotCount) || 0;
    const count = Math.min(20, Math.max(list.length, pendingCount));
    if (!count) return null;
    // A mouse wheel does not scroll a horizontal box, and macOS draws its
    // overlay scrollbar only once something is already moving, so the strip
    // carries the same arrow pair as the recently-updated rail.
    const prev = h(
      "button",
      { type: "button", class: "rail-btn", "aria-label": t("card.shotsPrev") },
      svgIcon(CHEV_LEFT, 15)
    );
    const next = h(
      "button",
      { type: "button", class: "rail-btn", "aria-label": t("card.shotsNext") },
      svgIcon(CHEV_RIGHT, 15)
    );
    const tools = h("div", { class: "shots-tools" }, prev, next);
    const strip = h("div", { class: "shots" });

    const sync = () => {
      const max = strip.scrollWidth - strip.clientWidth;
      // A strip that fits has nowhere to go: hide the pair rather than show two
      // dead buttons.
      tools.hidden = max <= 4;
      prev.disabled = strip.scrollLeft <= 4;
      next.disabled = strip.scrollLeft >= max - 4;
    };
    const step = (direction) => {
      const distance = Math.max(strip.clientWidth * 0.8, 160) * direction;
      strip.scrollBy({ left: distance, behavior: reduceMotion() ? "auto" : "smooth" });
    };
    prev.addEventListener("click", () => step(-1));
    next.addEventListener("click", () => step(1));
    strip.addEventListener("scroll", sync, { passive: true });

    for (let index = 0; index < count; index += 1) {
      const url = list[index];
      if (!url) {
        // Reserve the screenshot row from catalog metadata while its URLs are
        // still in the deferred detail JSON.
        strip.append(
          h("div", { class: "shot", style: "--shot-i:" + index, "aria-hidden": "true" })
        );
        continue;
      }
      const image = h("img", {
        src: assetURL(url),
        alt: t("card.screenshotAlt", { n: index + 1 }),
        loading: "lazy",
        decoding: "async"
      });
      // The wrapper holds the shot's box before the picture arrives (see the
      // `.shots .shot` rules), so the strip is its final width from the first
      // frame. Its `--shot-ar` guess is replaced by the decoded ratio the
      // moment the image can supply one, and `.ready` is what starts the
      // reveal — the class, not the element, so a lazy shot that decodes late
      // still animates in instead of arriving already finished.
      const shot = h("div", { class: "shot", style: "--shot-i:" + index }, image);
      const reveal = () => {
        if (image.naturalWidth && image.naturalHeight) {
          shot.style.setProperty("--shot-ar", (image.naturalWidth / image.naturalHeight).toFixed(4));
        }
        shot.classList.add("ready");
        sync();
      };
      image.addEventListener("load", reveal);
      image.addEventListener("error", () => {
        shot.remove();
        sync();
      });
      // A cached shot can already be complete by the time the element is in
      // the tree; its load event may have fired, and the reveal would never
      // start.
      if (image.complete && image.naturalWidth) reveal();
      strip.append(shot);
    }

    sync();
    shotsSync = sync;
    // The first sync runs before the images have given the strip its width.
    requestAnimationFrame(sync);
    return h(
      "section",
      { class: "m-section" },
      h("div", { class: "shots-head" }, h("h3", { text: t("card.screenshots") }), tools),
      strip
    );
  }

  function appCard(app, index) {
    const tint = tintStyle(app.tint);
    const add = h(
      "a",
      {
        class: "btn-mini",
        href: addSourceLink(subscribeURL(app)),
        target: "_blank",
        rel: "noopener",
        "data-subscribe": app.bundleID,
        "data-umami-event": "Add single source",
        "data-umami-event-app": app.name,
        "data-umami-event-category": app.category || "",
        "data-umami-event-mode": state.mirror ? "mirror" : "direct",
        "aria-label": t("card.add") + " — " + app.name
      },
      svgIcon(PLUS_ICON, 12),
      h("span", { text: t("card.addShort") })
    );

    const meta = [];
    if (app.category) meta.push(h("span", { class: "card-category", text: categoryLabel(app.category) }));
    if (app.minOS) meta.push(h("span", { text: t("card.minOS", { v: app.minOS }) }));
    const size = fmtSize(app.size);
    if (size) meta.push(h("span", { text: size }));
    if (app.date) meta.push(h("span", { text: fmtDate(app.date) }));
    const subtitle = appSubtitle(app);

    const open = h(
      "button",
      {
        type: "button",
        class: "card-open",
        "data-id": app.bundleID,
        "aria-haspopup": "dialog",
        "aria-label": t("card.open", { name: app.name })
      },
      h(
        "span",
        { class: "card-top" },
        iconTile(app, "card-icon"),
        h(
          "span",
          { class: "card-heading" },
          h("span", { class: "card-name", text: app.name }),
          h("span", { class: "card-dev", text: app.developer || " " })
        ),
        h("span", { class: "ver", text: t("card.version", { v: app.version }) })
      ),
      subtitle ? h("span", { class: "card-sub", text: subtitle }) : null
    );

    return h(
      "article",
      {
        class: "card" + (state.gridDrawn ? "" : " enter"),
        style: [tint, state.gridDrawn ? "" : "--i:" + index].filter(Boolean).join(";"),
        "data-id": app.bundleID
      },
      open,
      h("div", { class: "card-foot" }, h("span", { class: "card-meta" }, ...meta), add)
    );
  }

  function renderCategoryFilters() {
    if (!data || !categoryFilters) return;
    const counts = { all: data.apps.length };
    for (const app of data.apps) {
      if (app.category) counts[app.category] = (counts[app.category] || 0) + 1;
    }
    const items = ["all", ...categories()];
    if (state.category !== "all" && !items.includes(state.category)) state.category = "all";
    categoryFilters.replaceChildren(
      ...items.map((category) => {
        const active = state.category === category;
        const key = category === "all" ? "category.all" : "category." + category;
        const label = category === "all" ? t(key) : categoryLabel(category);
        const count = counts[category] || 0;
        return h(
          "button",
          {
            type: "button",
            class: "filter-chip" + (active ? " active" : ""),
            "data-category": category,
            "aria-pressed": String(active),
            text: label + " (" + count + ")"
          }
        );
      })
    );
  }

  function renderApps() {
    if (!data) return;
    const list = visibleApps();
    grid.replaceChildren(...list.map((app, index) => appCard(app, index)));
    $("#apps-count").textContent = t("apps.count", { n: list.length });
    $("#empty").hidden = list.length > 0;
    state.gridDrawn = true;
  }

  // The subscription URLs carry the connection mode. Switching it rewrites the
  // ones already on screen instead of rebuilding the grid, which would throw
  // away the reader's place in it (and restart the rail's drift).
  function refreshSubscriptions() {
    const mode = state.mirror ? "mirror" : "direct";
    for (const link of document.querySelectorAll("[data-subscribe]")) {
      const app = appById.get(link.dataset.subscribe);
      if (app) link.href = addSourceLink(subscribeURL(app));
      link.setAttribute("data-umami-event-mode", mode);
    }
  }

  function modalActions(app) {
    const actions = h("div", { class: "m-actions" });
    actions.append(
      h(
        "a",
        {
          class: "btn btn-primary",
          href: addSourceLink(subscribeURL(app)),
          target: "_blank",
          rel: "noopener",
          "data-subscribe": app.bundleID,
          "data-umami-event": "Add single source",
          "data-umami-event-app": app.name,
          "data-umami-event-category": app.category || "",
          "data-umami-event-mode": state.mirror ? "mirror" : "direct"
        },
        svgIcon(PLUS_ICON, 14),
        h("span", { text: t("card.add") })
      )
    );
    const installLinks = [];
    for (const target of INSTALL_CLIENTS) {
      const href = clientInstallURL(target.scheme, app.download, target.urlFormat);
      if (!href) continue;
      installLinks.push(h("a", {
        class: "btn btn-ghost",
        href,
        "data-umami-event": target.event,
        "data-umami-event-app": app.name,
        "data-umami-event-category": app.category || "",
        "data-umami-event-mode": state.mirror ? "mirror" : "direct",
        text: t(target.label)
      }));
    }
    if (installLinks.length) {
      const installMenuID = "install-options-menu";
      actions.append(
        h("button", {
          type: "button",
          class: "btn btn-ghost install-options-trigger",
          popovertarget: installMenuID
        },
          h("span", { text: t("card.installOptions") }),
          svgIcon(CHEV_DOWN, 12)
        ),
        h("div", { id: installMenuID, popover: "auto", class: "install-options-menu" },
          h("ul", { class: "install-options-list" }, ...installLinks.map((link) => h("li", null, link)))
        )
      );
    }
    if (app.repo) {
      actions.append(h("a", { class: "btn btn-ghost", href: app.repo, target: "_blank", rel: "noopener", "data-umami-event": "View on GitHub", "data-umami-event-app": app.name, "data-umami-event-category": app.category || "", text: t("card.github") }));
    }
    if (app.download) {
      actions.append(h("a", { class: "btn btn-ghost", href: proxyURL(app.download), target: "_blank", rel: "noopener", text: t("card.download") }));
    }
    return actions;
  }

  function renderModalBody() {
    const app = state.modalId ? appById.get(state.modalId) : null;
    shotsSync = null;
    if (!app) {
      modalBody.replaceChildren();
      return;
    }

    const pills = [];
    if (app.category) pills.push(h("span", { class: "pill-category", text: categoryLabel(app.category) }));
    if (app.version) pills.push(h("span", { text: t("card.version", { v: app.version }) }));
    if (app.minOS) pills.push(h("span", { text: t("card.minOS", { v: app.minOS }) }));
    const size = fmtSize(app.size);
    if (size) pills.push(h("span", { text: size }));
    if (app.date) pills.push(h("span", { text: t("card.updated", { d: fmtDate(app.date) }) }));

    const subtitle = appSubtitle(app);
    const description = appDescription(app);
    const head = h(
      "div",
      { class: "m-head", style: tintStyle(app.tint) },
      iconTile(app, "m-icon"),
      h(
        "div",
        { class: "m-titles" },
        h("p", { class: "m-dev", text: app.developer || "AltStore" }),
        h("h2", { class: "m-title", id: "modal-title", text: app.name }),
        subtitle ? h("p", { class: "m-sub", text: subtitle }) : null,
        pills.length ? h("div", { class: "m-pills" }, ...pills) : null
      )
    );

    const sections = [];
    const shots = screenshotsBlock(app);
    if (shots) sections.push(shots);
    sections.push(
      h("section", { class: "m-section" }, h("h3", { text: t("card.about") }), markdown(description))
    );
    if (app.notes && app.notes !== description && app.notes !== app.description && app.notes !== app.subtitle) {
      sections.push(
        h(
          "section",
          { class: "m-section m-notes" },
          h("h3", null, t("card.notes"), app.version ? h("span", { text: " · v" + app.version }) : null),
          markdown(app.notes)
        )
      );
    } else if (!app.detailsLoaded) {
      const placeholder = notesPlaceholder(app);
      if (placeholder) sections.push(placeholder);
    }

    modalBody.replaceChildren(head, modalActions(app), ...sections);
  }

  // The sheet owns a history entry, so the back button — and the edge swipe on
  // iOS, which is the reflex way to dismiss a sheet there — closes it instead of
  // leaving the page. The hash doubles as a deep link: #app=<bundle id>.
  const SHEET_HASH = "#app=";

  function sheetIdFromHash() {
    const hash = window.location.hash;
    if (!hash.startsWith(SHEET_HASH)) return "";
    try {
      return decodeURIComponent(hash.slice(SHEET_HASH.length));
    } catch (error) {
      return "";
    }
  }

  function clearSheetHash() {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }

  // aria-modal is not honoured by every screen reader, so what the sheet covers
  // is taken out of the tab order and the accessibility tree by hand.
  function setBackgroundInert(inert) {
    for (const element of [document.querySelector(".nav"), document.querySelector("main")]) {
      if (!element) continue;
      if (inert) element.setAttribute("inert", "");
      else element.removeAttribute("inert");
    }
  }

  // The page behind the sheet must not scroll — but it must not move either.
  // Pinning the body with `position: fixed` is the old iOS trick, and it is what
  // made the catalog flash: the scroll offset is destroyed on open and restored
  // on close, so the frame that un-pins asks the compositor for a brand new tile
  // set of the whole viewport. `overflow: hidden` alone holds wheel and keyboard
  // scrolling everywhere, and iOS, which scrolls the document under a finger
  // regardless, is held by a touchmove guard on the sheet's backdrop.
  function lockPage() {
    state.locked = true;
    document.documentElement.classList.add("is-locked");
  }

  function unlockPage() {
    state.locked = false;
    document.documentElement.classList.remove("is-locked");
  }

  function openModal(id, opener, fromHistory) {
    const app = appById.get(id);
    if (!app) return;
    window.clearTimeout(closeTimer);
    closeTimer = 0;
    state.modalId = id;
    state.lastFocus = opener || document.activeElement;
    // One entry per opening; closing pops it again (see closeModal).
    if (!fromHistory) {
      window.history.pushState({ sheet: id }, "", SHEET_HASH + encodeURIComponent(id));
      state.sheetPushed = true;
    }
    // The sheet covers the rail: park the drift while it is open.
    syncRailAuto();
    renderModalBody();
    void ensureAppDetails(app);
    modal.hidden = false;
    modal.removeAttribute("inert");
    modal.classList.remove("closing");
    modalBody.scrollTop = 0;
    setBackgroundInert(true);
    if (!state.locked) lockPage();
    // Force a layout pass so the sheet transitions in from its closed state.
    void modalPanel.offsetHeight;
    requestAnimationFrame(() => {
      modal.classList.add("open");
      modalPanel.focus({ preventScroll: true });
    });
  }

  function closeModal(fromHistory) {
    if (!state.modalId) return;
    state.modalId = null;
    modal.classList.remove("open");
    modal.classList.add("closing");
    modal.setAttribute("inert", "");
    // Release the catalog as soon as dismissal starts. The sheet can keep
    // fading visually, but it no longer intercepts scrolling or keyboard input.
    setBackgroundInert(false);
    unlockPage();
    const opener = state.lastFocus;
    state.lastFocus = null;
    if (opener && opener.isConnected && typeof opener.focus === "function") {
      opener.focus({ preventScroll: true });
    }
    // Closing by hand pops the entry the sheet pushed; the popstate handler
    // then finds nothing left to close. A sheet opened from an #app= link has
    // no entry of its own, so its hash is cleared instead.
    const pushed = state.sheetPushed;
    state.sheetPushed = false;
    if (!fromHistory) {
      if (pushed) window.history.back();
      else if (sheetIdFromHash()) clearSheetHash();
    }
    const finish = () => {
      closeTimer = 0;
      modal.hidden = true;
      modal.classList.remove("closing");
      modalBody.replaceChildren();
      // Back where it was: the rail picks up again once the sheet is gone.
      syncRailAuto();
    };
    // The panel exits in 500ms; keep it mounted briefly for the final frame.
    if (reduceMotion()) finish();
    else closeTimer = window.setTimeout(finish, 540);
  }

  function trapFocus(event) {
    const items = [...modalPanel.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])')]
      .filter((element) => element.getClientRects().length > 0);
    if (!items.length) {
      event.preventDefault();
      modalPanel.focus();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === modalPanel || !modalPanel.contains(active))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (active === last || !modalPanel.contains(active))) {
      event.preventDefault();
      first.focus();
    }
  }

  function prepare(source, config) {
    const rawBase = config.rawBase || deriveRawBase(source.iconURL);
    const proxyPrefixValue = config.proxyPrefix || DEFAULT_PROXY_PREFIX;
    const repoParts = rawBase ? rawBase.split("/") : [];
    const repo =
      config.repo ||
      (repoParts.length > 4 ? "https://github.com/" + repoParts[3] + "/" + repoParts[4] : "");
    const allSource = config.allSource || (rawBase ? rawBase + "all-apps.json" : "");
    const allSourceProxy =
      config.allSourceProxy || (rawBase ? rawBase + "all-apps-proxy.json" : "");
    // Language -> { bundle identifier -> { subtitle, description } }. The
    // catalog itself carries one language per app, so the page's other
    // languages come from site/i18n/, folded into config.json by the build.
    const overlay = config.i18n && typeof config.i18n === "object" ? config.i18n : {};

    const apps = [];
    for (const app of source.apps || []) {
      const versions = app.versions || [];
      if (!versions.length) continue;
      const latest = versions[0];
      const icon = app.iconURL || "";
      const folderMatch = icon.match(/\/apps\/([^/]+)\//);
      const folder = folderMatch ? decodeURIComponent(folderMatch[1]) : "";
      const download = latest.downloadURL || "";
      const repoMatch = download.match(/^https:\/\/github\.com\/([^/]+\/[^/]+)\//);
      const bundleID = app.bundleIdentifier || app.name || "";
      // The file:// preview embeds the full source, including screenshots and release notes.
      const detailURL = !EMBEDDED && bundleID
        ? "app-details/" + encodeURIComponent(bundleID) + ".json"
        : "";
      const i18n = {};
      for (const [lang, table] of Object.entries(overlay)) {
        const entry = table && table[bundleID];
        if (entry && typeof entry === "object") i18n[lang] = entry;
      }
      apps.push({
        bundleID,
        name: app.name || "",
        developer: app.developerName || "",
        subtitle: app.subtitle || "",
        description: app.localizedDescription || "",
        category: app.category || "",
        tint: app.tintColor || "",
        icon,
        iconHash: app.iconHash || "",
        detailURL,
        screenshotCount: detailURL
          ? Math.max(0, Number(app.screenshotCount) || 0)
          : (Array.isArray(app.screenshots) ? app.screenshots.length : 0),
        notesLength: detailURL ? Math.max(0, Number(app.notesLength) || 0) : 0,
        screenshots: detailURL ? [] : (Array.isArray(app.screenshots) ? app.screenshots.slice() : []),
        version: latest.version || "",
        date: latest.date || "",
        minOS: latest.minOSVersion || "",
        size: latest.size || 0,
        notes: detailURL ? "" : (latest.localizedDescription || ""),
        detailsLoaded: !detailURL,
        download,
        repo: repoMatch ? "https://github.com/" + repoMatch[1] : "",
        source: folder ? rawBase + "apps/" + folder + "/apps.json" : "",
        sourceProxy: folder ? rawBase + "apps/" + folder + "/apps-proxy.json" : "",
        i18n
      });
    }

    const byId = new Map(apps.map((app) => [app.bundleID, app]));
    const news = (source.news || [])
      .map((item) => {
        const app = byId.get(item.appID) || null;
        return {
          id: item.identifier || item.title || "",
          title: item.title || "",
          caption: item.caption || "",
          date: item.date || "",
          url: item.url || "",
          image: item.imageURL || "",
          tint: item.tintColor || (app ? app.tint : ""),
          appID: item.appID || "",
          app: app ? app.name : ""
        };
      })
      .sort((a, b) => b.date.localeCompare(a.date));

    const dates = apps
      .map((app) => app.date)
      .filter(Boolean)
      .concat(news.map((item) => (item.date || "").slice(0, 10)).filter(Boolean));
    if (source.latestNewsDate) dates.push(String(source.latestNewsDate).slice(0, 10));

    return {
      name: source.name || "AltGallery",
      icon: source.iconURL || "",
      tint: source.tintColor || "",
      proxyPrefix: proxyPrefixValue,
      repo,
      allSource,
      allSourceProxy,
      updated: dates.length ? dates.reduce((max, value) => (value > max ? value : max), dates[0]) : "",
      apps,
      news
    };
  }

  function deriveRawBase(iconURL) {
    const match = String(iconURL || "").match(
      /^(https:\/\/raw\.githubusercontent\.com\/[^/]+\/[^/]+\/(?:refs\/heads\/[^/]+\/|master\/))/
    );
    return match ? match[1] : "";
  }

  async function fetchJSON(url) {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error(url + ": HTTP " + response.status);
    return response.json();
  }

  function skeletonCard() {
    return h(
      "div",
      { class: "card skeleton", "aria-hidden": "true" },
      h(
        "div",
        { class: "card-open" },
        h(
          "div",
          { class: "card-top" },
          h("div", { class: "sk-icon" }),
          h("div", { class: "sk-lines" }, h("div", { class: "sk-line w50" }), h("div", { class: "sk-line w35" }))
        ),
        h("div", { class: "sk-line w90" }),
        h("div", { class: "sk-line w70" })
      )
    );
  }

  function skeletonRecent() {
    return h(
      "div",
      { class: "recent-card skeleton", "aria-hidden": "true" },
      h("div", { class: "recent-media" }),
      h("div", { class: "recent-caption" }, h("div", { class: "sk-line w50" }))
    );
  }

  function renderSkeleton() {
    const cards = [];
    for (let index = 0; index < 6; index += 1) cards.push(skeletonCard());
    grid.replaceChildren(...cards);

    const rail = [];
    for (let index = 0; index < 4; index += 1) rail.push(skeletonRecent());
    updatesTrack.replaceChildren(...rail);
    $("#updates").hidden = false;
  }

  function showError() {
    grid.replaceChildren();
    grid.setAttribute("aria-busy", "false");
    $("#updates").hidden = true;
    const status = $("#status");
    status.textContent = t("load.error");
    status.hidden = false;
  }

  function render() {
    applyLabels();
    if (!data) return;
    applyData();
    renderCategoryFilters();
    renderRecent();
    renderApps();
    if (state.modalId) renderModalBody();
  }

  // A connection switch changes hrefs and nothing else: the rail's promo tiles
  // carry no proxy URLs, so it is left alone, and the grid keeps its cards.
  function renderMode() {
    applyLabels();
    if (!data) return;
    applyData();
    refreshSubscriptions();
    if (state.modalId) renderModalBody();
  }

  function syncUmamiMode() {
    const mode = state.mirror ? "mirror" : "direct";
    const addAll = $("#add-all");
    if (addAll) addAll.setAttribute("data-umami-event-mode", mode);
  }

  function initState() {
    const storedLang = storeRead(STORE_KEY.lang);
    if (storedLang === "zh" || storedLang === "en") {
      state.lang = storedLang;
    } else {
      state.lang = String(navigator.language || "en").toLowerCase().startsWith("zh") ? "zh" : "en";
    }
    state.mirror = storeRead(STORE_KEY.mode) === "mirror";
  }

  function watchSections() {
    const links = [...document.querySelectorAll(".nav-links a")];
    if (!links.length || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const hash = "#" + entry.target.id;
          for (const link of links) link.classList.toggle("active", link.hash === hash);
        }
      },
      { rootMargin: "-45% 0px -45% 0px", threshold: 0 }
    );
    for (const id of ["overview", "library"]) {
      const section = document.getElementById(id);
      if (section) observer.observe(section);
    }
  }

  function watchReveals() {
    const items = [...document.querySelectorAll("[data-reveal]")];
    if (!items.length) return;
    if (!("IntersectionObserver" in window) || reduceMotion()) {
      items.forEach((item) => item.classList.add("in"));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("in");
          observer.unobserve(entry.target);
        }
      },
      { rootMargin: "0px 0px -6% 0px", threshold: 0.04 }
    );
    items.forEach((item) => observer.observe(item));
  }

  // The browser resolves a #hash before the catalog exists, so a section it
  // jumped to has been reshaped by the cards that land after it. The sheet
  // links are left alone: openModal() owns those.
  function realignToHash() {
    const hash = window.location.hash;
    if (!hash || hash.startsWith(SHEET_HASH)) return;
    let target = null;
    try {
      target = document.querySelector(hash);
    } catch (error) {
      return; // not a selector: there is nothing to align to
    }
    if (!target) return;
    window.scrollTo({
      top: target.getBoundingClientRect().top + (window.scrollY || 0),
      behavior: "instant"
    });
  }

  function installCatalog(source, config) {
    const snapshot = JSON.stringify([source, config]);
    if (snapshot === catalogSnapshot) return;
    const previousApps = appById;
    const nextData = prepare(source, config);
    for (const app of nextData.apps) {
      const previous = previousApps.get(app.bundleID);
      if (previous && previous.detailsLoaded && previous.detailURL === app.detailURL) {
        app.screenshots = previous.screenshots;
        app.notes = previous.notes;
        app.detailsLoaded = true;
      }
    }
    data = nextData;
    appById = new Map(data.apps.map((app) => [app.bundleID, app]));
    render();
    catalogSnapshot = snapshot;
  }

  function applyAppDetails(bundleID, detailURL, details) {
    const app = appById.get(bundleID);
    if (!app || app.detailURL !== detailURL) return;
    app.screenshots = Array.isArray(details.screenshots) ? details.screenshots.slice() : [];
    app.notes = typeof details.notes === "string" ? details.notes : "";
    app.detailsLoaded = true;
    if (state.modalId === bundleID) {
      const scrollTop = modalBody.scrollTop;
      renderModalBody();
      modalBody.scrollTop = scrollTop;
    }
  }

  async function ensureAppDetails(app) {
    if (!app.detailURL || app.detailsLoaded) return;
    if (appDetailsInFlight.has(app.bundleID)) return appDetailsInFlight.get(app.bundleID);
    const detailURL = app.detailURL;
    const task = (async () => {
      try {
        const details = await fetchJSON(detailURL);
        applyAppDetails(app.bundleID, detailURL, details);
      } catch (error) {
        console.warn("Could not load app details", error);
      }
    })();
    appDetailsInFlight.set(app.bundleID, task);
    try {
      await task;
    } finally {
      if (appDetailsInFlight.get(app.bundleID) === task) appDetailsInFlight.delete(app.bundleID);
    }
  }

  async function boot() {
    applyLabels();
    renderSkeleton();
    if ("caches" in window) {
      window.caches.delete("altgallery-json-v1").catch(() => {});
      window.caches.delete("altgallery-icons-v1").catch(() => {});
      window.caches.delete("altgallery-icons-v2").catch(() => {});
    }
    try {
      const [source, config] = EMBEDDED
        ? [EMBEDDED.source, EMBEDDED.config || {}]
        : await Promise.all([
            fetchJSON("catalog.json"),
            fetchJSON("config.json").catch(() => ({}))
          ]);
      installCatalog(source, config);
    } catch (error) {
      console.error(error);
      showError();
    }
    realignToHash();
    // A deep link (#app=<bundle id>) opens straight onto that app.
    const deepLink = sheetIdFromHash();
    if (deepLink && appById.has(deepLink)) openModal(deepLink, null, true);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        document.documentElement.classList.remove("catalog-loading");
      });
    });
  }

  document.querySelectorAll("#lang-seg button").forEach((button) => {
    button.addEventListener("click", () => {
      state.lang = button.dataset.lang;
      storeWrite(STORE_KEY.lang, state.lang);
      render();
    });
  });

  document.querySelectorAll("#mode-seg button").forEach((button) => {
    button.addEventListener("click", () => {
      state.mirror = button.dataset.mode === "mirror";
      storeWrite(STORE_KEY.mode, state.mirror ? "mirror" : "direct");
      renderMode();
    });
  });

  document.querySelectorAll("#sort-seg button").forEach((button) => {
    button.addEventListener("click", () => {
      if (!data || state.sort === button.dataset.sort) return;
      state.sort = button.dataset.sort;
      applyLabels();
      renderApps();
    });
  });

  $("#search").addEventListener("input", (event) => {
    state.query = event.target.value;
    renderApps();
  });

  categoryFilters.addEventListener("click", (event) => {
    const button = event.target.closest("[data-category]");
    if (!button || !data) return;
    const category = button.dataset.category;
    if (state.category === category) return;
    state.category = category;
    renderCategoryFilters();
    renderApps();
  });

  grid.addEventListener("click", (event) => {
    const card = event.target.closest(".card");
    if (!card || event.target.closest("a, button:not(.card-open)")) return;
    const button = card.querySelector(".card-open");
    if (button) openModal(button.dataset.id, button);
  });

  updatesTrack.addEventListener("click", (event) => {
    const card = event.target.closest(".recent-card");
    if (card && !card.inert) openModal(card.dataset.id, card);
  });
  updatesTrack.addEventListener("focusin", () => syncRailAuto());
  updatesTrack.addEventListener("focusout", () => window.setTimeout(syncRailAuto, 0));

  const clearRailHover = () => {
    if (!railHover) return;
    railHover = false;
    syncRailAuto();
  };
  updatesTrack.addEventListener("pointerdown", pressNativeRailFinger, { passive: true });
  railViewport.addEventListener("pointerenter", (event) => {
    if (event.pointerType === "touch") return;
    railHover = true;
    syncRailAuto();
  });
  railViewport.addEventListener("pointerleave", clearRailHover);
  railViewport.addEventListener("pointercancel", clearRailHover);
  window.addEventListener("pointerup", releaseNativeRailFinger, true);
  window.addEventListener("pointercancel", releaseNativeRailFinger, true);
  updatesTrack.addEventListener("touchstart", pressNativeRailFinger, { passive: true });
  window.addEventListener("touchend", releaseNativeRailFinger, { capture: true, passive: true });
  window.addEventListener("touchcancel", releaseNativeRailFinger, { capture: true, passive: true });

  railViewport.addEventListener("wheel", (event) => {
    if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
      nativeRailInteractedSinceBuild = true;
      stopNativeRailDrift();
    }
  }, { passive: true });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && nativeRecycle) {
      if (!nativeRailFingerDown) {
        nativeRailScrolling = false;
        window.clearTimeout(nativeRailSettleTimer);
        nativeRailSettleTimer = 0;
      }
      normalizeNativeRail();
    }
    syncRailAuto();
  });
  $("#rail-prev").addEventListener("click", () => scrollRail(-1));
  $("#rail-next").addEventListener("click", () => scrollRail(1));

  updatesTrack.addEventListener("scroll", () => {
    if (!nativeRecycle) return;
    const position = updatesTrack.scrollLeft;
    if (nativeRailDrifting) {
      nativeRailLastPosition = position;
      return;
    }
    if (nativeRailExpectedScrollLeft !== null) {
      const expected = nativeRailExpectedScrollLeft;
      nativeRailExpectedScrollLeft = null;
      if (Math.abs(position - expected) < 1) {
        nativeRailLastPosition = position;
        return;
      }
    }
    nativeRailInteractedSinceBuild = true;
    nativeRailLastPosition = position;
    nativeRailScrolling = true;
    if (SUPPORTS_NATIVE_SCROLLEND || nativeRailFingerDown) {
      window.clearTimeout(nativeRailSettleTimer);
      nativeRailSettleTimer = 0;
    } else {
      scheduleNativeRailSettleFallback();
    }
  }, { passive: true });

  updatesTrack.addEventListener("scrollend", () => {
    if (nativeRecycle && !nativeRailDrifting) finishNativeRailScroll();
  }, { passive: true });

  window.addEventListener("resize", () => {
    window.clearTimeout(railResizeTimer);
    railResizeTimer = window.setTimeout(() => {
      fitPromoNames([...updatesTrack.children]);
      if (nativeRecycle) {
        measureNativeRailSetWidth();
        nativeRailDriftPosition = updatesTrack.scrollLeft;
        nativeRailLastPosition = updatesTrack.scrollLeft;
      }
      updateRailButtons();
      syncRailAuto();
      if (shotsSync) shotsSync();
    }, 180);
  });

  const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (motionQuery.addEventListener) motionQuery.addEventListener("change", syncRailAuto);

  // Only drift while the section is on screen.
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(
      (entries) => {
        railInView = entries[0].isIntersecting;
        syncRailAuto();
      },
      { threshold: 0.15 }
    ).observe($("#updates"));
  }

  $("#modal-close").addEventListener("click", () => closeModal());
  modal.addEventListener("click", (event) => {
    if (modalPanel.contains(event.target)) return;
    closeModal();
  });
  // Keep the non-passive guard off the scrolling body so touch scrolling can
  // stay on the browser's native path. Only gestures over the backdrop or close
  // button can expose the page underneath the sheet.
  const preventPageTouchScroll = (event) => {
    if (event.cancelable) event.preventDefault();
  };
  for (const target of [modal.querySelector(".modal-backdrop"), $("#modal-close")]) {
    target.addEventListener("touchmove", preventPageTouchScroll, { passive: false });
  }
  document.addEventListener("keydown", (event) => {
    if (!state.modalId) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeModal();
    } else if (event.key === "Tab") {
      trapFocus(event);
    }
  });
  // A history step either leaves the sheet or lands on one: the hash says which
  // app the entry belongs to. Closing by hand pops back here with no sheet id,
  // and finds nothing left to do.
  window.addEventListener("popstate", () => {
    const id = sheetIdFromHash();
    if (state.modalId) {
      if (id !== state.modalId) closeModal(true);
      return;
    }
    if (id && appById.has(id)) openModal(id, null, true);
  });

  window.addEventListener(
    "scroll",
    () => {
      if (scrollFrame) return;
      scrollFrame = requestAnimationFrame(() => {
        scrollFrame = 0;
        $("#nav").classList.toggle("scrolled", (window.scrollY || 0) > 6);
      });
    },
    { passive: true }
  );

  const scrollCue = $(".scroll-cue");
  const scrollCueFab = $(".scroll-cue-fab");
  const overviewSection = $("#overview");
  const librarySection = $("#library");
  if (
    scrollCue &&
    scrollCueFab &&
    overviewSection &&
    librarySection &&
    window.matchMedia("(max-width: 560px)").matches &&
    "IntersectionObserver" in window
  ) {
    let overviewCurrent = false;
    let libraryCurrent = false;
    let fullCueVisible = false;
    const syncCueForms = () => {
      const overviewIsCurrent = overviewCurrent && !libraryCurrent;
      const fullCueFocused = scrollCue.matches(":focus");
      scrollCue.classList.toggle(
        "is-current",
        fullCueVisible || (overviewIsCurrent && fullCueFocused)
      );
      scrollCueFab.classList.toggle(
        "is-current",
        overviewIsCurrent && !fullCueVisible && !fullCueFocused
      );
    };
    document.documentElement.classList.add("mobile-cue-enhanced");
    const sectionObserver = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.target === overviewSection) overviewCurrent = entry.isIntersecting;
        if (entry.target === librarySection) libraryCurrent = entry.isIntersecting;
      }
      syncCueForms();
    }, { rootMargin: "-45% 0px -45% 0px", threshold: 0 });
    sectionObserver.observe(overviewSection);
    sectionObserver.observe(librarySection);
    new IntersectionObserver(([entry]) => {
      fullCueVisible = entry.isIntersecting;
      syncCueForms();
    }, { threshold: 0 }).observe(scrollCue);
    scrollCue.addEventListener("focus", syncCueForms);
    scrollCue.addEventListener("blur", syncCueForms);
  }

  initState();
  watchSections();
  watchReveals();
  boot();
})();
