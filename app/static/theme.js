/* THEME-01 — shared Zeptosphere theme resolver and picker.
 *
 * Loads ApplicationTheme entities and ThemePreferences from Morpheus, validates the payload,
 * fills missing extension roles from the documented defaults, applies semantic CSS custom
 * properties (plus aliases for existing apps), caches a resolved theme for flash-free startup,
 * and injects a colour-scheme picker into every app. Never throws into the host app.
 */
(function (global) {
  "use strict";

  const THEME_TYPE = "ApplicationTheme";
  const PREFS_ID = "urn:dev:themes:preferences";
  const PREFS_TYPE = "ThemePreferences";
  const ROLE_ORDER = ["background", "surface", "text", "primary", "accent", "onPrimary",
    "mutedText", "border", "controlBorder", "focus", "info", "success", "warning", "error"];
  const CORE_ROLES = ["background", "surface", "text", "primary", "accent"];
  const CSS_ROLES = {
    background: "--color-background", surface: "--color-surface", text: "--color-text",
    primary: "--color-primary", accent: "--color-accent", onPrimary: "--color-on-primary",
    mutedText: "--color-muted-text", border: "--color-border",
    controlBorder: "--color-control-border", focus: "--color-focus",
    info: "--color-info", success: "--color-success", warning: "--color-warning",
    error: "--color-error",
  };
  const EXT_DEFAULTS = {
    light: {
      mutedText: "#526074", border: "#D1D5DB", controlBorder: "#667487",
      success: "#285F9D", warning: "#89560C", error: "#963D53",
    },
    dark: {
      mutedText: "#BAC5D5", border: "#39485D", controlBorder: "#8292A8",
      success: "#9CC5FF", warning: "#FFCA73", error: "#FF9DB0",
    },
  };
  const COLOR_RE = /^#[0-9A-Fa-f]{6}$/;

  /* Bundled safe fallback — Parchment (same values as themes/parchment). */
  function bundledParchment() {
    return {
      "@id": "themes/parchment", "id": "themes/parchment", "name": "Parchment",
      "description": "Warm editorial light theme for personal applications",
      "appearance": "light", "schemaVersion": 1, "bundled": true,
      "colors": {
        background: "#F7F4ED", surface: "#FFFDF8", text: "#20304A",
        primary: "#315B9E", accent: "#995A13", onPrimary: "#F7F4ED",
        mutedText: "#526074", border: "#D1D5DB", controlBorder: "#667487",
        focus: "#315B9E", info: "#315B9E", success: "#285F9D",
        warning: "#89560C", error: "#963D53",
      },
    };
  }

  const SUGGESTED_DEFAULTS = {
    horizon: "themes/parchment", mail: "themes/midnight", portfolio: "themes/glacier",
    dashboard: "themes/graphite", "radar-explorer": "themes/graphite",
    signal: "themes/parchment", daily: "themes/parchment", launchpad: "themes/parchment",
    notes: "themes/porcelain", map: "themes/porcelain", edit: "themes/graphite",
    shell: "themes/graphite", inspire: "themes/parchment", library: "themes/midnight",
    activities: "themes/ink-sand", laws: "themes/parchment", iris: "themes/porcelain",
  };
  const APP_LABELS = {
    horizon: "Horizon", mail: "Mail", portfolio: "Portfolio", dashboard: "Dashboard",
    "radar-explorer": "Radar Explorer", signal: "Signal", daily: "Daily Edition",
    launchpad: "Launchpad", notes: "Notes", map: "Map", edit: "Edit", shell: "Shell",
    inspire: "Inspire", library: "Library", activities: "Activities",
    laws: "Laws of Life", iris: "Iris",
  };

  const PAPER_ALIASES = {
    "--paper": "background", "--paper-deep": "surface", "--ink": "text",
    "--ink-soft": "mutedText", "--rule": "border", "--copper": "primary",
    "--bad": "error", "--loss": "error", "--accent": "primary",
  };
  const NEWS_ALIASES = {
    "--paper": "background", "--ink": "text", "--ink-soft": "mutedText",
    "--muted": "mutedText", "--rule": "border", "--hair": "border",
    "--accent": "primary", "--bad": "error",
  };
  const HORIZON_ALIASES = {
    "--ivory": "background", "--paper": "surface", "--paper-2": "surface",
    "--navy": "primary", "--ink": "text", "--muted": "mutedText",
    "--line": "border", "--line-strong": "controlBorder", "--ultra": "primary",
    "--amber": "accent", "--good": "success", "--danger": "error",
  };
  const MAIL_ALIASES = {
    "--ink": "text", "--muted": "mutedText", "--paper": "background",
    "--card": "surface", "--line": "border", "--accent": "primary",
    "--accent-ink": "onPrimary", "--ok": "success", "--warn": "warning",
    "--list-bg": "surface", "--field": "surface", "--hover": "surface",
    "--active": "surface", "--soft": "surface", "--btn-hover": "surface",
    "--primary-hover": "primary", "--notice-bg": "surface",
    "--notice-ink": "text", "--notice-line": "warning", "--err-bg": "surface",
    "--err-ink": "error", "--err-line": "error",
  };
  const LAUNCHPAD_ALIASES = {
    "--bg": "background", "--panel": "surface", "--panel-2": "surface",
    "--line": "border", "--text": "text", "--muted": "mutedText",
    "--copper": "primary", "--copper-soft": "accent",
    "--green": "success", "--red": "error", "--amber": "warning",
  };
  const DASH_ALIASES = {
    "--ink": "text", "--muted": "mutedText", "--line": "border",
    "--bg": "background", "--card": "surface", "--accent": "primary",
    "--ok": "success", "--bad": "error",
  };
  const EDIT_SHELL_ALIASES = {
    "--bg": "background", "--panel": "surface", "--ink": "text",
    "--body": "text", "--muted": "mutedText", "--line": "border",
    "--accent": "primary", "--on-accent": "onPrimary",
  };
  const ALIASES = {
    horizon: HORIZON_ALIASES, mail: MAIL_ALIASES, "radar-explorer": MAIL_ALIASES,
    launchpad: LAUNCHPAD_ALIASES, dashboard: LAUNCHPAD_ALIASES,
    "radar-dashboard": DASH_ALIASES, "vps-dashboard": LAUNCHPAD_ALIASES,
    signal: NEWS_ALIASES, daily: NEWS_ALIASES,
    notes: PAPER_ALIASES, map: PAPER_ALIASES, activities: PAPER_ALIASES,
    library: PAPER_ALIASES, inspire: PAPER_ALIASES, portfolio: PAPER_ALIASES,
    edit: EDIT_SHELL_ALIASES, shell: EDIT_SHELL_ALIASES,
  };

  // ---------------------------------------------------------------- pure helpers
  function svgPath(pathname) {
    const p = String(pathname || "/");
    const first = p.split("/").filter(Boolean)[0] || "";
    const map = { radars: "radar-explorer", "m1-launchpad": "launchpad" };
    return map[first] || first || "unknown";
  }
  function appIdFromPath(pathname) { return svgPath(pathname); }
  function appLabel(appId) { return APP_LABELS[appId] || appId; }

  function isHex(v) { return typeof v === "string" && COLOR_RE.test(v); }
  function normalizeColor(v) { return isHex(v) ? v.toUpperCase() : null; }

  function luminance(hex) {
    const h = hex.replace("#", "");
    const parts = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
    const lin = parts.map((c) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)));
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
  }
  function contrastRatio(a, b) {
    if (!isHex(a) || !isHex(b)) return 0;
    const l1 = luminance(a), l2 = luminance(b);
    const hi = Math.max(l1, l2), lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }
  function pickOnPrimary(primary, preferred) {
    if (isHex(preferred) && contrastRatio(preferred, primary) >= 4.5) {
      return { color: preferred.toUpperCase(), adjusted: false };
    }
    const white = "#FFFFFF", dark = "#101010";
    const cw = contrastRatio(white, primary), cd = contrastRatio(dark, primary);
    const chosen = cw >= cd ? white : dark;
    return { color: chosen, adjusted: true };
  }

  /** Validate an ApplicationTheme payload; returns a normalized object or null. */
  function validateTheme(raw) {
    if (!raw || typeof raw !== "object") return null;
    if (raw.schemaVersion !== 1) return null;
    if (typeof raw.name !== "string" || !raw.name.trim()) return null;
    if (raw.appearance !== "light" && raw.appearance !== "dark") return null;
    const colors = raw.colors;
    if (!colors || typeof colors !== "object") return null;
    for (const role of CORE_ROLES) if (!isHex(colors[role])) return null;
    const clean = {};
    for (const role of ROLE_ORDER) {
      if (colors[role] !== undefined) {
        if (!isHex(colors[role])) return null;
        clean[role] = colors[role].toUpperCase();
      }
    }
    const id = typeof raw["@id"] === "string" ? raw["@id"] : (typeof raw.id === "string" ? raw.id : "");
    return {
      id, "@id": id, name: raw.name.trim(),
      description: typeof raw.description === "string" ? raw.description : "",
      appearance: raw.appearance, schemaVersion: 1, colors: clean,
      bundled: Boolean(raw.bundled),
    };
  }

  /** Fill missing extension roles and ensure onPrimary contrast. Returns {colors, flags}. */
  function resolveColors(theme) {
    const t = theme && theme.colors ? theme : validateTheme(theme);
    if (!t) return { colors: null, flags: ["invalid-theme"] };
    const flags = [];
    const base = {};
    for (const role of ROLE_ORDER) {
      if (t.colors && t.colors[role] !== undefined) base[role] = t.colors[role].toUpperCase();
    }
    const defaults = EXT_DEFAULTS[t.appearance] || EXT_DEFAULTS.light;
    for (const role of ["mutedText", "border", "controlBorder", "success", "warning", "error"]) {
      if (!base[role]) { base[role] = defaults[role]; flags.push(`default:${role}`); }
    }
    if (!base.focus) { base.focus = base.primary; flags.push("default:focus"); }
    if (!base.info) { base.info = base.primary; flags.push("default:info"); }
    const onp = pickOnPrimary(base.primary, base.onPrimary || base.background);
    base.onPrimary = onp.color;
    if (onp.adjusted) flags.push("adjusted:onPrimary");
    return { colors: base, flags };
  }

  const THEME_ORDER = ["themes/parchment", "themes/glacier", "themes/midnight",
    "themes/graphite", "themes/porcelain", "themes/ink-sand"];
  function normalizeThemeRows(graph) {
    const rows = Array.isArray(graph) ? graph : [];
    const out = [];
    for (const row of rows) {
      const t = validateTheme(row);
      if (t && t.id) out.push(t);
    }
    out.sort((a, b) => {
      const ia = THEME_ORDER.indexOf(a.id), ib = THEME_ORDER.indexOf(b.id);
      return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib) || a.name.localeCompare(b.name);
    });
    return out;
  }

  /** Resolve the theme reference by the THEME-01 precedence order. */
  function resolveTheme(preferences, themes, appId) {
    const prefs = preferences && typeof preferences === "object" ? preferences : {};
    const valid = new Map();
    for (const t of themes || []) { const v = validateTheme(t); if (v && v.id) valid.set(v.id, v); }
    const fallbackRaw = bundledParchment();
    const fallback = validateTheme(fallbackRaw);
    const applications = prefs.applications && typeof prefs.applications === "object" ? prefs.applications : {};
    const explicit = applications[appId];
    if (explicit && valid.has(explicit)) {
      return { theme: valid.get(explicit), source: "app", flags: [] };
    }
    const invalidAppRef = explicit ? "missing:app-reference" : null;
    const global = prefs.globalTheme;
    if (global && valid.has(global)) {
      return { theme: valid.get(global), source: "global", flags: invalidAppRef ? [invalidAppRef] : [] };
    }
    const invalidGlobal = global ? "missing:global-reference" : null;
    const suggested = SUGGESTED_DEFAULTS[appId];
    if (suggested && valid.has(suggested)) {
      const flags = [invalidAppRef, invalidGlobal].filter(Boolean);
      return { theme: valid.get(suggested), source: "suggested", flags };
    }
    const flags = [invalidAppRef, invalidGlobal, "fallback:bundled"].filter(Boolean);
    return { theme: valid.get(fallback.id) || fallback, source: "fallback", flags };
  }

  function resolveCssColors(theme) {
    const res = resolveColors(theme);
    const out = {};
    for (const role of ROLE_ORDER) if (res.colors && res.colors[role]) out[CSS_ROLES[role]] = res.colors[role];
    return out;
  }

  // ---------------------------------------------------------------- browser
  const isBrowser = typeof document !== "undefined" && typeof window !== "undefined";
  const state = {
    appId: null, themes: [], prefs: null, resolved: null, colors: null,
    originalResolved: null, originalColors: null, dialogEl: null, error: "",
  };

  function cacheKey(kind, appId) { return `zepto.theme.${kind}.${appId || "global"}`; }
  function readLocal(key, fallback) {
    try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; }
    catch (_) { return fallback; }
  }
  function writeLocal(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* ignore */ }
  }
  function bundledThemes() {
    return [validateTheme(bundledParchment())].filter(Boolean);
  }
  function applyToDocument(theme) {
    if (!isBrowser) return null;
    const v = validateTheme(theme);
    if (!v) return null;
    const res = resolveColors(v);
    if (!res.colors) return null;
    const root = document.documentElement;
    const c = res.colors;
    for (const role of ROLE_ORDER) root.style.setProperty(CSS_ROLES[role], c[role]);
    const aliases = ALIASES[state.appId] || {};
    for (const [name, role] of Object.entries(aliases)) root.style.setProperty(name, c[role]);
    // Soft washes derived from the semantic roles where apps expect them.
    if (state.appId === "horizon") {
      root.style.setProperty("--ultra-soft", `color-mix(in srgb, ${c.primary} 12%, ${c.surface})`);
      root.style.setProperty("--amber-soft", `color-mix(in srgb, ${c.accent} 14%, ${c.surface})`);
    }
    if (state.appId === "mail" || state.appId === "radar-explorer") {
      root.style.setProperty("--hover", `color-mix(in srgb, ${c.primary} 8%, ${c.surface})`);
      root.style.setProperty("--active", `color-mix(in srgb, ${c.primary} 16%, ${c.surface})`);
      root.style.setProperty("--soft", c.surface);
      root.style.setProperty("--btn-hover", `color-mix(in srgb, ${c.primary} 8%, ${c.surface})`);
      root.style.setProperty("--primary-hover", `color-mix(in srgb, ${c.primary} 86%, ${c.text})`);
      root.style.setProperty("--notice-bg", `color-mix(in srgb, ${c.info} 12%, ${c.surface})`);
      root.style.setProperty("--notice-line", c.info);
      root.style.setProperty("--err-bg", `color-mix(in srgb, ${c.error} 12%, ${c.surface})`);
      root.style.setProperty("--err-line", c.error);
    }
    root.dataset.theme = v.id || "";
    root.dataset.appearance = v.appearance;
    root.style.colorScheme = v.appearance;
    let meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) { meta = document.createElement("meta"); meta.name = "theme-color"; document.head?.appendChild(meta); }
    meta.setAttribute("content", c.background);
    state.resolved = v;
    state.colors = res.colors;
    writeLocal(cacheKey("resolved", state.appId), { theme: v, colors: res.colors, flags: res.flags });
    try {
      window.dispatchEvent(new CustomEvent("zepto:themeapplied", { detail: { app: state.appId, theme: v, colors: res.colors } }));
    } catch (_) {}
    const fab = document.getElementById("zepto-theme-fab");
    if (fab) fab.title = `Colour scheme: ${v.name} (${v.appearance})`;
    return { theme: v, colors: res.colors, flags: res.flags };
  }

  function ensureBaseStyle() {
    if (!isBrowser || document.getElementById("zepto-theme-base-style")) return;
    const s = document.createElement("style");
    s.id = "zepto-theme-base-style";
    s.textContent = `
html, body { background: var(--color-background) !important; }
body { color: var(--color-text) !important; }
::selection { background: var(--color-primary); color: var(--color-on-primary); }
:focus-visible { outline: 2px solid var(--color-focus) !important; outline-offset: 3px !important; }
#zepto-theme-fab { position: fixed; left: max(.7rem, env(safe-area-inset-left)); bottom: calc(.7rem + env(safe-area-inset-bottom)); z-index: 9000; width: 2.45rem; height: 2.45rem; border-radius: 999px; border: 1px solid var(--color-control-border); background: var(--color-surface); color: var(--color-text); font: 700 .78rem/1 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; letter-spacing: .02em; display: grid; place-items: center; box-shadow: 0 3px 12px rgba(0,0,0,.18); cursor: pointer; }
#zepto-theme-fab:hover { border-color: var(--color-primary); }
.zepto-theme-backdrop { position: fixed; inset: 0; z-index: 10000; background: rgba(0,0,0,.42); display: flex; align-items: flex-end; justify-content: center; padding: 0; }
.zepto-theme-backdrop[hidden] { display: none; }
.zepto-theme-dialog { width: min(32rem, 100%); max-height: 92svh; overflow: auto; background: var(--color-surface); color: var(--color-text); border: 1px solid var(--color-border); border-radius: 18px 18px 0 0; padding: 1rem 1rem calc(1.2rem + env(safe-area-inset-bottom)); box-shadow: 0 18px 50px rgba(0,0,0,.35); font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
@media (min-width: 700px) { .zepto-theme-backdrop { align-items: center; } .zepto-theme-dialog { border-radius: 16px; } }
.zepto-theme-dialog h2 { margin: 0; font: 500 1.35rem/1.2 Georgia,"Times New Roman",serif; }
.zepto-theme-dialog h3 { margin: 1rem 0 .35rem; font-size: .68rem; letter-spacing: .12em; text-transform: uppercase; color: var(--color-muted-text); font-weight: 600; }
.zepto-theme-head { display: flex; justify-content: space-between; align-items: center; gap: .6rem; }
.zepto-theme-close { width: 2.1rem; height: 2.1rem; border-radius: 50%; border: 1px solid var(--color-border); background: var(--color-background); color: var(--color-text); font-size: 1.1rem; cursor: pointer; }
.zepto-theme-note { margin: .35rem 0 .2rem; font-size: .8rem; line-height: 1.45; color: var(--color-muted-text); }
.zepto-theme-options { display: flex; flex-direction: column; gap: .35rem; }
.zepto-theme-option { display: flex; align-items: center; gap: .65rem; width: 100%; text-align: left; border: 1px solid var(--color-border); background: var(--color-background); color: var(--color-text); border-radius: 10px; padding: .5rem .6rem; cursor: pointer; }
.zepto-theme-option:hover { border-color: var(--color-control-border); }
.zepto-theme-option[aria-checked="true"] { border-color: var(--color-primary); box-shadow: inset 0 0 0 1px var(--color-primary); }
.zepto-theme-swatch { flex: 0 0 auto; width: 2.4rem; height: 1.6rem; border-radius: 6px; border: 1px solid var(--color-border); overflow: hidden; display: grid; grid-template-columns: 1fr 1fr 1fr; }
.zepto-theme-swatch span { display: block; }
.zepto-theme-option .zepto-theme-label { flex: 1; min-width: 0; }
.zepto-theme-option strong { display: block; font-size: .9rem; font-weight: 600; }
.zepto-theme-option small { display: block; font-size: .72rem; color: var(--color-muted-text); }
.zepto-theme-check { flex: 0 0 auto; width: 1.2rem; text-align: center; font-weight: 700; color: var(--color-primary); visibility: hidden; }
.zepto-theme-option[aria-checked="true"] .zepto-theme-check { visibility: visible; }
.zepto-theme-actions { display: flex; gap: .5rem; justify-content: flex-end; margin-top: 1rem; }
.zepto-theme-actions button { border-radius: 999px; padding: .45rem .9rem; font-size: .8rem; cursor: pointer; border: 1px solid var(--color-control-border); background: var(--color-surface); color: var(--color-text); }
.zepto-theme-actions .zepto-theme-save { background: var(--color-primary); border-color: var(--color-primary); color: var(--color-on-primary); font-weight: 600; }
.zepto-theme-error { color: var(--color-error); font-size: .78rem; margin-top: .5rem; min-height: 1.1em; }
`;
    document.head?.appendChild(s);
  }

  function currentGlobalLabel() {
    const prefs = state.prefs || {};
    if (prefs.globalTheme) {
      const t = (state.themes || []).find((x) => x.id === prefs.globalTheme);
      if (t) return t.name;
    }
    return "not set";
  }

  function optionHTML(scope, value, theme, checked, sub) {
    const c = resolveColors(theme).colors;
    const sw = theme && c ? `<span class="zepto-theme-swatch" aria-hidden="true"><span style="background:${c.background}"></span><span style="background:${c.primary}"></span><span style="background:${c.accent}"></span></span>` : "";
    return `<button type="button" class="zepto-theme-option" role="radio" aria-checked="${checked ? "true" : "false"}" data-scope="${escAttr(scope)}" data-value="${escAttr(value)}">
      ${sw}
      <span class="zepto-theme-label"><strong>${escHtml(theme ? theme.name : value)}</strong><small>${escHtml(sub || (theme ? theme.appearance + (theme.description ? " · " + theme.description : "") : ""))}</small></span>
      <span class="zepto-theme-check" aria-hidden="true">✓</span>
    </button>`;
  }
  function escHtml(v) { return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
  function escAttr(v) { return escHtml(v); }

  function renderDialog() {
    if (!state.dialogEl) return;
    const appId = state.appId;
    const prefs = state.prefs || { applications: {} };
    const draft = state.draft || { applications: {} };
    const appSel = (draft.applications || {})[appId] || "";
    const globalSel = draft.globalTheme || "";
    const resolved = resolveTheme(draft, state.themes, appId);
    const themes = state.themes && state.themes.length ? state.themes : bundledThemes();
    const inheritPrefs = JSON.parse(JSON.stringify(draft));
    if (inheritPrefs.applications) delete inheritPrefs.applications[appId];
    const inheritResolved = resolveTheme(inheritPrefs, state.themes, appId);
    const inheritSub = `Uses ${inheritResolved.theme.name}${inheritResolved.source === "global" ? " (global)" : inheritResolved.source === "suggested" ? " (suggested for this app)" : inheritResolved.source === "fallback" ? " (fallback)" : ""}`;
    const appOptions = [
      optionHTML("app", "", null, appSel === "", inheritSub).replace(">", ">").replace("value>", "value>"),
    ];
    // Replace the inherit row label explicitly (optionHTML uses value as label when theme is null).
    appOptions[0] = `<button type="button" class="zepto-theme-option" role="radio" aria-checked="${appSel === "" ? "true" : "false"}" data-scope="app" data-value="">
      <span class="zepto-theme-label"><strong>Inherit global default</strong><small>${escHtml(inheritSub)}</small></span>
      <span class="zepto-theme-check" aria-hidden="true">✓</span></button>`;
    for (const t of themes) appOptions.push(optionHTML("app", t.id, t, appSel === t.id));

    const globalOptions = [
      `<button type="button" class="zepto-theme-option" role="radio" aria-checked="${globalSel === "" ? "true" : "false"}" data-scope="global" data-value="">
        <span class="zepto-theme-label"><strong>Not set</strong><small>Each app uses its suggested theme</small></span>
        <span class="zepto-theme-check" aria-hidden="true">✓</span></button>`,
    ];
    for (const t of themes) globalOptions.push(optionHTML("global", t.id, t, globalSel === t.id, t.appearance + (t.description ? " · " + t.description : "")));

    state.dialogEl.innerHTML = `<div class="zepto-theme-dialog" role="dialog" aria-modal="true" aria-labelledby="zepto-theme-title">
      <div class="zepto-theme-head"><h2 id="zepto-theme-title">Colour scheme</h2><button type="button" class="zepto-theme-close" aria-label="Close">×</button></div>
      <p class="zepto-theme-note">Preview changes apply immediately. Save remembers them in Zeptosphere; Cancel restores what was there.</p>
      <h3>This app · ${escHtml(appLabel(appId))}</h3>
      <div class="zepto-theme-options" role="radiogroup" aria-label="Theme for this app">${appOptions.join("")}</div>
      <h3>Global default</h3>
      <div class="zepto-theme-options" role="radiogroup" aria-label="Global default theme">${globalOptions.join("")}</div>
      <div class="zepto-theme-error" id="zepto-theme-error">${escHtml(state.error || "")}</div>
      <div class="zepto-theme-actions">
        <button type="button" class="zepto-theme-cancel">Cancel</button>
        <button type="button" class="zepto-theme-save" id="zepto-theme-save">Save</button>
      </div>
    </div>`;
    state.dialogEl.querySelector(".zepto-theme-close").addEventListener("click", cancelDialog);
    state.dialogEl.querySelector(".zepto-theme-cancel").addEventListener("click", cancelDialog);
    state.dialogEl.querySelector("#zepto-theme-save").addEventListener("click", saveDialog);
    state.dialogEl.querySelectorAll(".zepto-theme-option").forEach((btn) => {
      btn.addEventListener("click", () => {
        const scope = btn.dataset.scope, value = btn.dataset.value;
        state.draft = state.draft || { applications: {} };
        if (scope === "app") {
          state.draft.applications = state.draft.applications || {};
          if (value) state.draft.applications[appId] = value; else delete state.draft.applications[appId];
        } else {
          state.draft.globalTheme = value || null;
        }
        const resolvedPreview = resolveTheme(state.draft, state.themes, appId);
        applyToDocument(resolvedPreview.theme);
        renderDialog();
      });
    });
  }

  function openDialog() {
    ensureBaseStyle();
    if (!state.dialogEl) {
      state.dialogEl = document.createElement("div");
      state.dialogEl.className = "zepto-theme-backdrop";
      state.dialogEl.hidden = true;
      document.body.appendChild(state.dialogEl);
    }
    state.originalResolved = state.resolved;
    state.originalColors = state.colors;
    state.draft = state.prefs ? JSON.parse(JSON.stringify(state.prefs)) : { applications: {} };
    if (!state.draft.applications || typeof state.draft.applications !== "object") state.draft.applications = {};
    state.error = "";
    state.dialogEl.hidden = false;
    renderDialog();
    const first = state.dialogEl.querySelector(".zepto-theme-save");
    if (first) first.focus();
  }
  function closeDialog() { if (state.dialogEl) state.dialogEl.hidden = true; }
  function cancelDialog() {
    if (state.originalResolved) applyToDocument(state.originalResolved);
    closeDialog();
  }
  async function saveDialog() {
    try {
      const prefs = state.draft || { applications: {} };
      const clean = {
        globalTheme: prefs.globalTheme || null,
        applications: Object.fromEntries(Object.entries(prefs.applications || {}).filter(([, v]) => typeof v === "string" && v)),
      };
      state.prefs = clean;
      writeLocal(cacheKey("prefs", "global"), clean);
      const result = await savePreferences(clean);
      const resolved = resolveTheme(clean, state.themes, state.appId);
      applyToDocument(resolved.theme);
      if (result.localOnly) {
        state.error = "Saved on this device; Morpheus was not reachable.";
        renderDialog();
      } else {
        closeDialog();
      }
    } catch (err) {
      state.error = err && err.message ? err.message : "Could not save the theme.";
      renderDialog();
    }
  }

  function ensureFab() {
    if (!isBrowser || document.getElementById("zepto-theme-fab")) return;
    ensureBaseStyle();
    const btn = document.createElement("button");
    btn.id = "zepto-theme-fab";
    btn.type = "button";
    btn.setAttribute("aria-label", "Colour scheme");
    btn.setAttribute("aria-haspopup", "dialog");
    btn.textContent = "Aa";
    btn.title = `Colour scheme: ${state.resolved ? state.resolved.name : "Parchment"}`;
    if (document.querySelector(".bottom-nav")) btn.style.bottom = "calc(5.7rem + env(safe-area-inset-bottom))";
    btn.addEventListener("click", openDialog);
    document.body.appendChild(btn);
  }

  async function fetchJson(path) {
    const res = await fetch(path, {
      credentials: "same-origin", cache: "no-store",
      headers: { "X-Actor": `apps/${state.appId}` },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }
  async function fetchThemes() {
    try {
      const data = await fetchJson(`/objects?type=${THEME_TYPE}`);
      const rows = normalizeThemeRows(data && (data["@graph"] || data));
      if (rows.length) { state.themes = rows; writeLocal(cacheKey("themes", "global"), rows); return rows; }
    } catch (_) {}
    const cached = normalizeThemeRows(readLocal(cacheKey("themes", "global"), []));
    state.themes = cached.length ? cached : bundledThemes();
    return state.themes;
  }
  async function fetchPreferences() {
    try {
      const data = await fetchJson(`/objects/${encodeURIComponent(PREFS_ID)}`);
      const p = normalizePrefs(data);
      state.prefs = p;
      writeLocal(cacheKey("prefs", "global"), p);
      return p;
    } catch (_) {
      const p = normalizePrefs(readLocal(cacheKey("prefs", "global"), { applications: {} }));
      state.prefs = p;
      return p;
    }
  }
  function normalizePrefs(raw) {
    const out = { globalTheme: null, applications: {} };
    if (raw && typeof raw === "object") {
      if (isHex(raw.globalTheme)) out.globalTheme = null;
      if (typeof raw.globalTheme === "string" && raw.globalTheme) out.globalTheme = raw.globalTheme;
      if (raw.applications && typeof raw.applications === "object") {
        for (const [k, v] of Object.entries(raw.applications)) if (typeof v === "string" && v) out.applications[k] = v;
      }
    }
    return out;
  }
  async function savePreferences(prefs) {
    const body = {
      "@context": "https://sodea.org/context/1", "@type": PREFS_TYPE,
      "@id": PREFS_ID, "slug": "theme-preferences",
      globalTheme: prefs.globalTheme || null,
      applications: prefs.applications || {},
    };
    try {
      const res = await fetch(`/objects/${PREFS_ID.split("/").map(encodeURIComponent).join("/")}`, {
        method: "PUT", credentials: "same-origin",
        headers: { "Content-Type": "application/ld+json", "X-Actor": `apps/${state.appId}` },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return { localOnly: false };
    } catch (err) {
      return { localOnly: true, error: err.message };
    }
  }

  async function init() {
    if (!isBrowser) return;
    try {
      state.appId = appIdFromPath(location.pathname);
      // Apply the cached resolved theme synchronously (already partly done above).
      ensureBaseStyle();
      const cached = readLocal(cacheKey("resolved", state.appId), null);
      if (cached && cached.theme) applyToDocument(cached.theme);
      else {
        const fb = resolveTheme({ applications: {} }, bundledThemes(), state.appId);
        applyToDocument(fb.theme);
      }
      // Fetch entities/preferences, then resolve and apply.
      const themes = await fetchThemes();
      const prefs = await fetchPreferences();
      const resolved = resolveTheme(prefs, themes, state.appId);
      applyToDocument(resolved.theme);
      const meta = document.getElementById("zepto-theme-meta");
      if (meta) meta.textContent = `Theme: ${resolved.theme.name} (${resolved.source})${resolved.flags.length ? " · " + resolved.flags.join(", ") : ""}`;
      ensureFab();
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && state.dialogEl && !state.dialogEl.hidden) cancelDialog();
      });
      if (!window.__zeptoThemeListener) {
        window.__zeptoThemeListener = true;
        document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshFromServer(); });
      }
    } catch (_) { /* a theme problem must never stop the app */ }
  }
  async function refreshFromServer() {
    try {
      const themes = await fetchThemes();
      const prefs = await fetchPreferences();
      const resolved = resolveTheme(prefs, themes, state.appId);
      applyToDocument(resolved.theme);
      if (state.dialogEl && !state.dialogEl.hidden) renderDialog();
    } catch (_) {}
  }

  // Apply cached/bundled synchronously when the script runs in <head>, before body paints.
  if (isBrowser) {
    try {
      state.appId = appIdFromPath(location.pathname);
      ensureBaseStyle();
      const cached = readLocal(cacheKey("resolved", state.appId), null);
      if (cached && cached.theme) {
        applyToDocument(cached.theme);
      } else {
        const fb = resolveTheme({ applications: {} }, bundledThemes(), state.appId);
        applyToDocument(fb.theme);
      }
    } catch (_) {}
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else setTimeout(init, 0);
  }

  const exported = {
    THEME_TYPE, PREFS_ID, PREFS_TYPE, ROLE_ORDER, CORE_ROLES, CSS_ROLES, EXT_DEFAULTS,
    SUGGESTED_DEFAULTS, APP_LABELS, ALIASES, bundledParchment, validateTheme,
    resolveColors, resolveTheme, resolveCssColors, contrastRatio, luminance, pickOnPrimary,
    normalizeThemeRows, normalizePrefs, appIdFromPath, appLabel,
    __state: state,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = exported;
  global.ZeptoTheme = exported;
})(typeof window !== "undefined" ? window : globalThis);
