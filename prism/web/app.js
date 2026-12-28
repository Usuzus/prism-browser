/* Prizm Browser Web UI — Full Multi-Tab Browser + Engine Canvas + DevTools */
(() => {
  "use strict";

  const SAMPLE_SANDBOX_HTML = `<!DOCTYPE html>
<html>
<head>
  <title>Live Engine Sandbox</title>
  <style>
    body { padding: 24px; background-color: #0b1020; color: #e2e8f0; }
    .hero { background-color: #1e1b4b; border: 1px solid #6366f1; border-radius: 10px; padding: 18px; margin-bottom: 14px; }
    h1 { color: #a5b4fc; margin: 0 0 6px 0; font-size: 26px; }
    .grid { display: flex; gap: 12px; margin: 12px 0; }
    .box { background-color: #111827; border: 1px solid #334155; border-radius: 8px; padding: 12px; }
    .tag { color: #34d399; font-weight: bold; }
  </style>
</head>
<body>
  <div class="hero">
    <h1>Hello from the Prizm Engine!</h1>
    <p>Edit this HTML &amp; CSS live to watch the <strong>from-scratch parser, style cascade, layout engine, and painter</strong> re-render in real time.</p>
  </div>
  <div class="ad-banner"><p>Simulated ad banner blocked by Prizm Shield!</p></div>
  <div class="grid">
    <div class="box">
      <p class="tag">Step 1 · Parse</p>
      <p>HTML tokenizer builds a DOM tree with attributes &amp; entities.</p>
    </div>
    <div class="box">
      <p class="tag">Step 2 · Style</p>
      <p>CSS specificity cascade resolves colors, fonts &amp; spacing.</p>
    </div>
  </div>
  <p>Try <a href="prism://engine-demo">Engine Demo</a> or <a href="prism://welcome">Welcome</a>!</p>
  <ul>
    <li>Margin, padding, and border boxes</li>
    <li>Flex row cards &amp; inline wrapping</li>
    <li>Live DevTools box-model overlay</li>
  </ul>
</body>
</html>`;

  const state = {
    tabs: [],
    activeTabId: null,
    nextTabId: 1,
    settings: {},
    shortcuts: [],
    bookmarks: [],
    shield: { enabled: true, rule_count: 0, session_blocked: 0 },
    stats: {},
    devtoolsOpen: false,
    devtoolsTab: "elements",
    selectedNodeId: null,
    boxOverlay: false,
    consoleLines: [],
    linkHitRegions: [],
    sandboxDebounce: null,
  };

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function activeTab() {
    return state.tabs.find((t) => t.id === state.activeTabId) || null;
  }

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2400);
  }

  async function api(path, opts = {}) {
    const tab = activeTab();
    const isInc = opts.incognito ?? (tab ? tab.incognito : false);
    const sep = path.includes("?") ? "&" : "?";
    const url = isInc ? `${path}${sep}incognito=1` : path;
    const res = await fetch(url, {
      method: opts.method || "GET",
      headers: opts.body ? { "Content-Type": "application/json" } : undefined,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    return res.json();
  }

  function applyTheme() {
    const theme = state.settings.theme || "dark";
    const accent = state.settings.accent || "indigo";
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.accent = accent;
    const tab = activeTab();
    document.body.classList.toggle("incognito-active", Boolean(tab && tab.incognito));
    $("bookmarks-bar").classList.toggle("hidden", state.settings.show_bookmarks_bar === false);
  }

  // ── Bootstrap ───────────────────────────────────────────────
  async function bootstrap() {
    const data = await api("/api/bootstrap", { incognito: false });
    state.settings = data.settings || {};
    state.shortcuts = data.shortcuts || [];
    state.bookmarks = data.bookmarks || [];
    state.stats = data.stats || {};
    state.shield = data.shield || state.shield;
    applyTheme();
    renderBookmarksBar();
    $("sandbox-editor").value = SAMPLE_SANDBOX_HTML;
    createTab("prism://newtab", { mode: "proxy" });
    bindEvents();
    startClockLoop();
  }

  async function refreshBookmarks() {
    const data = await api("/api/bookmarks");
    state.bookmarks = data.bookmarks || [];
    renderBookmarksBar();
    updateToolbar();
  }

  function renderBookmarksBar() {
    const bar = $("bookmarks-bar");
    bar.innerHTML = state.bookmarks
      .slice(0, 14)
      .map(
        (b) => `<button class="bm-chip" data-url="${esc(b.url)}" title="${esc(b.url)}">★ ${esc(b.title)}</button>`
      )
      .join("");
    bar.querySelectorAll(".bm-chip").forEach((btn) => {
      btn.addEventListener("click", () => navigate(btn.dataset.url));
    });
  }

  // ── Tab Management ──────────────────────────────────────────
  function createTab(url = "prism://newtab", opts = {}) {
    const id = state.nextTabId++;
    const tab = {
      id,
      title: "New Tab",
      url,
      mode: opts.mode || "proxy",
      incognito: Boolean(opts.incognito),
      history: [url],
      historyIndex: 0,
      engineData: null,
      bookmarked: false,
      hostAllowlisted: false,
      blockedCount: 0,
    };
    state.tabs.push(tab);
    state.activeTabId = id;
    renderTabs();
    navigate(url, { pushHistory: false, mode: tab.mode });
    return tab;
  }

  function closeTab(id) {
    const idx = state.tabs.findIndex((t) => t.id === id);
    if (idx === -1) return;
    const wasIncognito = state.tabs[idx].incognito;
    state.tabs.splice(idx, 1);
    if (wasIncognito && !state.tabs.some((t) => t.incognito)) {
      api("/api/incognito/reset", { method: "POST", incognito: true });
    }
    if (state.tabs.length === 0) {
      createTab("prism://newtab");
      return;
    }
    if (state.activeTabId === id) {
      state.activeTabId = state.tabs[Math.max(0, idx - 1)].id;
    }
    renderTabs();
    renderActiveTab();
  }

  function switchTab(id) {
    state.activeTabId = id;
    applyTheme();
    renderTabs();
    renderActiveTab();
  }

  function renderTabs() {
    const container = $("tabs-container");
    container.innerHTML = state.tabs
      .map(
        (t) => `
      <div class="tab-item ${t.id === state.activeTabId ? "active" : ""} ${t.incognito ? "incognito" : ""}" data-tab="${t.id}">
        <span>${t.incognito ? "🕶" : t.mode === "sandbox" ? "🧪" : t.url.startsWith("prism://") ? "◈" : "🌐"}</span>
        <span class="tab-title">${esc(t.title || t.url)}</span>
        <button class="tab-close" data-close="${t.id}" title="Close tab">✕</button>
      </div>`
      )
      .join("");
    container.querySelectorAll(".tab-item").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.dataset.close) return;
        switchTab(Number(el.dataset.tab));
      });
    });
    container.querySelectorAll(".tab-close").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        closeTab(Number(btn.dataset.close));
      });
    });
  }

  // ── Navigation ──────────────────────────────────────────────
  function isRichInternal(url) {
    return /^prism:\/\/(newtab|bookmarks|history|downloads|blocked|settings|help)\/?$/i.test(url || "");
  }

  async function navigate(rawUrl, opts = {}) {
    const tab = activeTab();
    if (!tab) return;
    const url = (rawUrl || "").trim() || "prism://newtab";
    let mode = opts.mode || tab.mode;
    if (!opts.mode && /^prism:\/\/(engine-demo|demo)\/?$/i.test(url)) {
      mode = "engine";
    } else if (!opts.mode && url.startsWith("prism://") && tab.mode === "sandbox") {
      mode = "engine";
    }
    tab.url = url;
    tab.mode = mode;

    if (opts.pushHistory !== false) {
      tab.history = tab.history.slice(0, tab.historyIndex + 1);
      if (tab.history[tab.history.length - 1] !== url) {
        tab.history.push(url);
        tab.historyIndex = tab.history.length - 1;
      }
    }

    $("omnibox-suggestions").classList.add("hidden");
    $("shield-popover").classList.add("hidden");
    applyTheme();
    updateToolbar();

    if (tab.mode === "sandbox") {
      tab.title = "Live Sandbox";
      renderTabs();
      renderActiveTab();
      await runSandbox();
      return;
    }

    if (isRichInternal(url)) {
      const name = url.replace(/^prism:\/\//i, "").replace(/\/$/, "").toLowerCase();
      tab.title = {
        newtab: "New Tab",
        bookmarks: "Bookmarks",
        history: "History",
        downloads: "Downloads",
        blocked: "Prizm Shield",
        settings: "Settings",
        help: "Help",
      }[name] || "Prizm";
      tab.bookmarked = state.bookmarks.some((b) => b.url === url);
      tab.engineData = null;
      renderTabs();
      await renderActiveTab();
      return;
    }

    if (tab.mode === "proxy") {
      tab.title = url;
      renderTabs();
      showOnlyView("view-proxy");
      const frame = $("proxy-frame");
      frame.src = `/api/proxy?url=${encodeURIComponent(url)}&record=1${tab.incognito ? "&incognito=1" : ""}`;
      updateToolbar();
      return;
    }

    // Default: From-scratch Prizm Engine mode
    const wrapW = Math.max(520, Math.min(1120, $("viewport").clientWidth - 28));
    const theme = state.settings.theme || "dark";
    const data = await api(
      `/api/engine/load?url=${encodeURIComponent(url)}&width=${wrapW}&theme=${theme}&record=1`
    );
    tab.url = data.final_url || url;
    tab.title = data.title || tab.url;
    tab.engineData = data;
    tab.bookmarked = Boolean(data.bookmarked);
    tab.hostAllowlisted = Boolean(data.host_allowlisted);
    tab.blockedCount = (data.blocked_items || []).length;
    state.shield.enabled = data.shield_enabled;

    if (data.warnings && data.warnings.length) {
      data.warnings.slice(0, 5).forEach((w) => logConsole("warn", w));
    }
    logConsole("info", `Loaded ${tab.url} in ${data.timings_ms?.total ?? 0}ms (${data.stats?.elements ?? 0} elements, ${tab.blockedCount} blocked)`);

    renderTabs();
    renderActiveTab();
    if (state.devtoolsOpen) renderDevTools();
  }

  function showOnlyView(viewId) {
    ["view-newtab", "view-internal", "view-engine", "view-proxy", "view-sandbox"].forEach((id) => {
      $(id).classList.toggle("hidden", id !== viewId);
    });
  }

  function updateToolbar() {
    const tab = activeTab();
    if (!tab) return;
    $("omnibox").value = tab.mode === "sandbox" ? "prism://sandbox" : tab.url;
    $("btn-back").disabled = tab.historyIndex <= 0;
    $("btn-forward").disabled = tab.historyIndex >= tab.history.length - 1;
    $("incognito-pill").classList.toggle("hidden", !tab.incognito);
    $("security-badge").textContent = tab.url.startsWith("https://")
      ? "🔒"
      : tab.url.startsWith("prism://")
      ? "◈"
      : tab.url.startsWith("file://")
      ? "📄"
      : "ⓘ";
    const bmBtn = $("btn-bookmark");
    bmBtn.textContent = tab.bookmarked ? "★" : "☆";
    bmBtn.classList.toggle("bookmarked", Boolean(tab.bookmarked));
    $("shield-count").textContent = String(tab.blockedCount || 0);
    $("btn-shield").classList.toggle("shield-off", !state.shield.enabled);
    document.querySelectorAll(".mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === tab.mode);
    });
  }

  async function renderActiveTab() {
    const tab = activeTab();
    if (!tab) return;
    updateToolbar();
    applyTheme();

    if (tab.mode === "sandbox") {
      showOnlyView("view-sandbox");
      return;
    }

    if (isRichInternal(tab.url)) {
      const name = tab.url.replace(/^prism:\/\//i, "").replace(/\/$/, "").toLowerCase();
      if (name === "newtab") {
        showOnlyView("view-newtab");
        await renderNewTabPage();
      } else {
        showOnlyView("view-internal");
        await renderInternalPanel(name);
      }
      return;
    }

    if (tab.mode === "proxy") {
      showOnlyView("view-proxy");
      return;
    }

    showOnlyView("view-engine");
    if (tab.engineData) {
      paintEngineCanvas($("engine-canvas"), tab.engineData, true);
      const t = tab.engineData.timings_ms || {};
      const s = tab.engineData.stats || {};
      $("engine-status-strip").innerHTML = `
        <span><strong>Prizm Engine</strong> · ${s.elements || 0} elements · ${s.css_rules || 0} CSS rules · ${s.display_commands || 0} paint cmds · ${s.links || 0} links</span>
        <span>Shield blocked: <strong>${s.blocked || 0}</strong> · Total: <strong>${t.total || 0} ms</strong> (parse ${t.parse || 0} / style ${t.style || 0} / layout ${t.layout || 0} / paint ${t.paint || 0})</span>`;
    }
  }

  // ── Canvas Painter (renders the Prizm engine display list) ──
  function drawRoundRect(ctx, x, y, w, h, r) {
    const rad = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function paintEngineCanvas(canvas, pageData, interactive = false) {
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(400, pageData.viewport?.width || 820);
    const h = Math.max(300, (pageData.viewport?.height || 400) + 36);
    canvas.width = Math.ceil(w * dpr);
    canvas.height = Math.ceil(h * dpr);
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;

    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = pageData.bg_color || "#0b1020";
    ctx.fillRect(0, 0, w, h);

    const hits = [];
    for (const cmd of pageData.display_list || []) {
      if (cmd.kind === "rect") {
        ctx.fillStyle = cmd.fill;
        if (cmd.radius > 0) {
          drawRoundRect(ctx, cmd.x, cmd.y, cmd.w, cmd.h, cmd.radius);
          ctx.fill();
        } else {
          ctx.fillRect(cmd.x, cmd.y, cmd.w, cmd.h);
        }
      } else if (cmd.kind === "line") {
        ctx.strokeStyle = cmd.color;
        ctx.lineWidth = cmd.width || 1;
        ctx.beginPath();
        ctx.moveTo(cmd.x1, cmd.y1);
        ctx.lineTo(cmd.x2, cmd.y2);
        ctx.stroke();
      } else if (cmd.kind === "img") {
        ctx.fillStyle = "#1e293b";
        drawRoundRect(ctx, cmd.x, cmd.y, cmd.w, cmd.h, 6);
        ctx.fill();
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = "#475569";
        ctx.stroke();
        ctx.restore();
        ctx.fillStyle = "#94a3b8";
        ctx.font = "13px system-ui, sans-serif";
        ctx.fillText(`🖼 ${cmd.alt || "Image"}`, cmd.x + 12, cmd.y + 26);
      } else if (cmd.kind === "text") {
        const fw = ["bold", "700", "800", "600"].includes(String(cmd.font_weight).toLowerCase()) ? "700" : "400";
        const fst = String(cmd.font_style).toLowerCase() === "italic" ? "italic" : "normal";
        const ff = String(cmd.font_family).toLowerCase().includes("mono")
          ? "ui-monospace, monospace"
          : "system-ui, -apple-system, sans-serif";
        ctx.font = `${fst} ${fw} ${cmd.font_size || 15}px ${ff}`;
        ctx.fillStyle = cmd.color || "#e2e8f0";
        const baseline = cmd.y + (cmd.font_size || 15) * 1.1;
        ctx.fillText(cmd.text, cmd.x, baseline);
        if (cmd.underline) {
          const tw = ctx.measureText(cmd.text).width;
          ctx.strokeStyle = cmd.color || "#60a5fa";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(cmd.x, baseline + 2);
          ctx.lineTo(cmd.x + tw, baseline + 2);
          ctx.stroke();
        }
        if (interactive && cmd.href) {
          const tw = cmd.w || ctx.measureText(cmd.text).width;
          hits.push({ x: cmd.x, y: cmd.y, w: tw, h: cmd.h || cmd.font_size * 1.4, href: cmd.href });
        }
      }
    }

    if (state.boxOverlay && pageData.layout) {
      drawLayoutOverlays(ctx, pageData.layout);
    }
    if (interactive) {
      state.linkHitRegions = hits;
    }
  }

  function drawLayoutOverlays(ctx, box) {
    if (box.border_box && box.box_type !== "text" && box.box_type !== "document") {
      const bb = box.border_box;
      ctx.save();
      ctx.strokeStyle =
        box.node_id === state.selectedNodeId ? "rgba(250, 204, 21, 0.95)" : "rgba(99, 102, 241, 0.35)";
      ctx.lineWidth = box.node_id === state.selectedNodeId ? 2 : 1;
      ctx.strokeRect(bb.x, bb.y, bb.width, bb.height);
      if (box.node_id === state.selectedNodeId) {
        ctx.fillStyle = "rgba(250, 204, 21, 0.12)";
        ctx.fillRect(bb.x, bb.y, bb.width, bb.height);
      }
      ctx.restore();
    }
    for (const c of box.children || []) {
      drawLayoutOverlays(ctx, c);
    }
  }

  // ── New Tab Page ────────────────────────────────────────────
  async function renderNewTabPage() {
    const [statsData, settingsData] = await Promise.all([api("/api/stats"), api("/api/settings")]);
    state.stats = statsData.stats || {};
    state.shortcuts = settingsData.shortcuts || state.shortcuts;
    const bg = state.settings.newtab_background || "aurora";
    const tab = activeTab();
    const el = $("view-newtab");
    const now = new Date();
    const timeStr = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

    el.innerHTML = `
      <div class="newtab-wrap bg-${esc(bg)}">
        ${state.settings.show_clock !== false ? `<div id="nt-clock" class="nt-clock">${timeStr}</div>` : ""}
        <div class="nt-greeting">${esc(tab?.incognito ? "Private Incognito Session" : state.settings.newtab_greeting || "Welcome to Prizm")}</div>
        <form id="nt-search-form" class="nt-search-box">
          <input id="nt-search-input" type="text" placeholder="Search the web or enter URL (try prism://engine-demo)" />
          <button type="submit" class="pill-btn primary">Go</button>
        </form>
        ${
          state.settings.show_stats !== false
            ? `<div class="nt-stats">
                <span class="stat-pill">🛡 Blocked <strong>${state.stats.blocked_count || 0}</strong></span>
                <span class="stat-pill">◷ Visited <strong>${state.stats.history_count || 0}</strong></span>
                <span class="stat-pill">★ Bookmarks <strong>${state.stats.bookmarks_count || 0}</strong></span>
                <span class="stat-pill">↓ Downloads <strong>${state.stats.downloads_count || 0}</strong></span>
              </div>`
            : ""
        }
        <div class="nt-shortcuts">
          ${state.shortcuts
            .map(
              (s) => `<div class="sc-card" data-url="${esc(s.url)}">
                <button class="sc-del" data-del="${s.id}" title="Remove shortcut">✕</button>
                <div class="sc-icon" style="background:${esc(s.color)}">${esc(s.icon)}</div>
                <div class="sc-title">${esc(s.title)}</div>
              </div>`
            )
            .join("")}
          <div class="sc-card" id="nt-add-shortcut">
            <div class="sc-icon" style="background:var(--bg-hover); color:var(--text)">+</div>
            <div class="sc-title">Add Shortcut</div>
          </div>
        </div>
        <div class="form-row">
          <button class="pill-btn" data-quick="prism://engine-demo">⚡ Open Engine Demo</button>
          <button class="pill-btn" data-quick="sandbox">🧪 Open Live Sandbox</button>
          <button class="pill-btn" data-quick="prism://help">? Help &amp; Shortcuts</button>
        </div>
      </div>`;

    el.querySelector("#nt-search-form").addEventListener("submit", (e) => {
      e.preventDefault();
      navigate(el.querySelector("#nt-search-input").value);
    });
    el.querySelectorAll(".sc-card[data-url]").forEach((card) => {
      card.addEventListener("click", (e) => {
        if (e.target.dataset.del) return;
        navigate(card.dataset.url);
      });
    });
    el.querySelectorAll(".sc-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        await api("/api/shortcuts/delete", { method: "POST", body: { id: Number(btn.dataset.del) } });
        renderNewTabPage();
      });
    });
    el.querySelector("#nt-add-shortcut").addEventListener("click", async () => {
      const title = prompt("Shortcut title:");
      if (!title) return;
      const url = prompt("Shortcut URL:", "https://");
      if (!url) return;
      const icon = prompt("Icon emoji:", "🌐") || "🌐";
      await api("/api/shortcuts", { method: "POST", body: { title, url, icon, color: "#6366f1" } });
      renderNewTabPage();
    });
    el.querySelectorAll("[data-quick]").forEach((b) => {
      b.addEventListener("click", () => {
        if (b.dataset.quick === "sandbox") {
          navigate("prism://sandbox", { mode: "sandbox" });
        } else {
          navigate(b.dataset.quick);
        }
      });
    });
  }

  function startClockLoop() {
    setInterval(() => {
      const clk = $("nt-clock");
      if (clk) clk.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }, 10000);
  }

  // ── Internal Management Panels ──────────────────────────────
  async function renderInternalPanel(name) {
    const el = $("view-internal");
    if (name === "bookmarks") {
      const data = await api("/api/bookmarks");
      const rows = (data.bookmarks || [])
        .map(
          (b) => `<tr>
            <td><a class="link-text" data-open="${esc(b.url)}">${esc(b.title)}</a></td>
            <td><span class="badge">${esc(b.folder)}</span></td>
            <td class="muted">${esc(b.url)}</td>
            <td><button class="pill-btn danger" data-del-bm="${b.id}">Delete</button></td>
          </tr>`
        )
        .join("");
      el.innerHTML = `<div class="page-container">
        <div class="page-header"><h1>★ Bookmarks</h1><span class="muted">${(data.bookmarks || []).length} saved</span></div>
        <div class="card">
          <form id="bm-add-form" class="form-row">
            <input class="field" name="title" placeholder="Title" required />
            <input class="field grow" name="url" placeholder="https://example.com or prism://..." required />
            <input class="field" name="folder" placeholder="Folder" value="Bookmarks Bar" />
            <button class="pill-btn primary" type="submit">Add Bookmark</button>
          </form>
        </div>
        <div class="card"><table class="data-table"><thead><tr><th>Title</th><th>Folder</th><th>URL</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="4" class="muted">No bookmarks yet.</td></tr>'}</tbody></table></div>
      </div>`;
      el.querySelector("#bm-add-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        await api("/api/bookmarks", { method: "POST", body: Object.fromEntries(fd) });
        await refreshBookmarks();
        renderInternalPanel("bookmarks");
      });
      el.querySelectorAll("[data-del-bm]").forEach((b) =>
        b.addEventListener("click", async () => {
          await api("/api/bookmarks/delete", { method: "POST", body: { id: Number(b.dataset.delBm) } });
          await refreshBookmarks();
          renderInternalPanel("bookmarks");
        })
      );
      bindOpenLinks(el);
      return;
    }

    if (name === "history") {
      const data = await api("/api/history");
      const rows = (data.history || [])
        .map(
          (h) => `<tr>
            <td class="muted">${new Date(h.visited_at * 1000).toLocaleString()}</td>
            <td><a class="link-text" data-open="${esc(h.url)}">${esc(h.title)}</a></td>
            <td><span class="badge">${esc(h.mode)}</span></td>
            <td>${h.blocked_count || 0}</td>
            <td><button class="pill-btn" data-del-h="${h.id}">Remove</button></td>
          </tr>`
        )
        .join("");
      el.innerHTML = `<div class="page-container">
        <div class="page-header">
          <h1>◷ History ${data.incognito ? '<span class="badge">Incognito Memory</span>' : ""}</h1>
          <button id="btn-clear-history" class="pill-btn danger">Clear History</button>
        </div>
        <div class="card">
          <input id="history-search" class="field grow" style="width:100%" placeholder="Filter history..." />
        </div>
        <div class="card"><table class="data-table"><thead><tr><th>Time</th><th>Page</th><th>Mode</th><th>Blocked</th><th></th></tr></thead><tbody id="history-tbody">${rows || '<tr><td colspan="5" class="muted">No history yet.</td></tr>'}</tbody></table></div>
      </div>`;
      el.querySelector("#btn-clear-history").addEventListener("click", async () => {
        await api("/api/history/clear", { method: "POST" });
        toast("History cleared");
        renderInternalPanel("history");
      });
      el.querySelector("#history-search").addEventListener("input", async (e) => {
        const res = await api(`/api/history?q=${encodeURIComponent(e.target.value)}`);
        el.querySelector("#history-tbody").innerHTML = (res.history || [])
          .map(
            (h) => `<tr>
              <td class="muted">${new Date(h.visited_at * 1000).toLocaleString()}</td>
              <td><a class="link-text" data-open="${esc(h.url)}">${esc(h.title)}</a></td>
              <td><span class="badge">${esc(h.mode)}</span></td>
              <td>${h.blocked_count || 0}</td>
              <td></td>
            </tr>`
          )
          .join("");
        bindOpenLinks(el);
      });
      el.querySelectorAll("[data-del-h]").forEach((b) =>
        b.addEventListener("click", async () => {
          await api("/api/history/delete", { method: "POST", body: { id: Number(b.dataset.delH) } });
          renderInternalPanel("history");
        })
      );
      bindOpenLinks(el);
      return;
    }

    if (name === "downloads") {
      const data = await api("/api/downloads");
      const rows = (data.downloads || [])
        .map(
          (d) => `<tr>
            <td><strong>${esc(d.filename)}</strong><div class="muted">${esc(d.url)}</div></td>
            <td><span class="badge ${d.status === "completed" ? "green" : "red"}">${esc(d.status)}</span></td>
            <td>${(d.size_bytes / 1024).toFixed(1)} KB</td>
            <td class="muted">${new Date(d.started_at * 1000).toLocaleString()}</td>
            <td><button class="pill-btn danger" data-del-dl="${d.id}">Remove</button></td>
          </tr>`
        )
        .join("");
      el.innerHTML = `<div class="page-container">
        <div class="page-header">
          <h1>↓ Downloads</h1>
          <button id="btn-clear-dl" class="pill-btn danger">Clear List</button>
        </div>
        <div class="card">
          <div class="muted" style="margin-bottom:8px">Directory: <code>${esc(data.downloads_dir)}</code></div>
          <form id="dl-form" class="form-row">
            <input class="field grow" name="url" placeholder="Enter URL to download (e.g. prism://engine-demo or https://example.com)" required />
            <input class="field" name="filename" placeholder="Optional filename" />
            <button class="pill-btn primary" type="submit">Download</button>
          </form>
        </div>
        <div class="card"><table class="data-table"><thead><tr><th>File</th><th>Status</th><th>Size</th><th>Date</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="muted">No downloads yet.</td></tr>'}</tbody></table></div>
      </div>`;
      el.querySelector("#dl-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const res = await api("/api/downloads", { method: "POST", body: Object.fromEntries(fd) });
        toast(res.download?.status === "completed" ? `Downloaded ${res.download.filename}` : `Failed: ${res.download?.error}`);
        renderInternalPanel("downloads");
      });
      el.querySelector("#btn-clear-dl").addEventListener("click", async () => {
        await api("/api/downloads/clear", { method: "POST" });
        renderInternalPanel("downloads");
      });
      el.querySelectorAll("[data-del-dl]").forEach((b) =>
        b.addEventListener("click", async () => {
          await api("/api/downloads/delete", { method: "POST", body: { id: Number(b.dataset.delDl), remove_file: false } });
          renderInternalPanel("downloads");
        })
      );
      return;
    }

    if (name === "blocked") {
      const data = await api("/api/blocked");
      state.shield.enabled = data.enabled;
      const logRows = (data.log || [])
        .map(
          (l) => `<tr>
            <td class="muted">${new Date(l.blocked_at * 1000).toLocaleTimeString()}</td>
            <td>${esc(l.host)}</td>
            <td><span class="badge red">${esc(l.resource_type)}</span></td>
            <td><code>${esc(l.rule)}</code></td>
          </tr>`
        )
        .join("");
      const ruleRows = (data.custom_rules || [])
        .map(
          (r) => `<tr><td><code>${esc(r.rule)}</code></td><td><button class="pill-btn danger" data-del-rule="${r.id}">Delete</button></td></tr>`
        )
        .join("");
      const allowRows = (data.allowlist || [])
        .map(
          (h) => `<tr><td>${esc(h)}</td><td><button class="pill-btn" data-unallow="${esc(h)}">Remove</button></td></tr>`
        )
        .join("");
      el.innerHTML = `<div class="page-container">
        <div class="page-header">
          <h1>🛡 Prizm Shield — Ad &amp; Tracker Blocker</h1>
          <div class="form-row">
            <button id="btn-toggle-shield-pg" class="pill-btn ${data.enabled ? "primary" : ""}">${data.enabled ? "Shield Enabled" : "Shield Disabled"}</button>
            <button id="btn-clear-blocked" class="pill-btn danger">Clear Log</button>
          </div>
        </div>
        <div class="settings-grid">
          <div class="card">
            <h3>Custom Filter Rules (${data.rule_count} active)</h3>
            <form id="rule-form" class="form-row" style="margin-bottom:10px">
              <input class="field grow" name="rule" placeholder="||ads.example.com^ or @@safe.com" required />
              <button class="pill-btn primary" type="submit">Add</button>
            </form>
            <table class="data-table"><tbody>${ruleRows || '<tr><td class="muted">No custom rules.</td></tr>'}</tbody></table>
          </div>
          <div class="card">
            <h3>Allowlisted Hosts</h3>
            <form id="allow-form" class="form-row" style="margin-bottom:10px">
              <input class="field grow" name="host" placeholder="example.com" required />
              <button class="pill-btn primary" type="submit">Allow</button>
            </form>
            <table class="data-table"><tbody>${allowRows || '<tr><td class="muted">No allowlisted hosts.</td></tr>'}</tbody></table>
          </div>
        </div>
        <div class="card">
          <div class="form-row" style="justify-content:space-between;margin-bottom:8px">
            <h3 style="margin:0">Blocked Requests (${(data.log || []).length})</h3>
            <a class="link-text" data-open="prism://engine-demo">Test Shield on Engine Demo →</a>
          </div>
          <table class="data-table"><thead><tr><th>Time</th><th>Host</th><th>Type</th><th>Rule</th></tr></thead><tbody>${logRows || '<tr><td colspan="4" class="muted">No blocked requests recorded yet.</td></tr>'}</tbody></table>
        </div>
      </div>`;
      el.querySelector("#btn-toggle-shield-pg").addEventListener("click", async () => {
        await api("/api/blocked/toggle", { method: "POST", body: { enabled: !data.enabled } });
        renderInternalPanel("blocked");
        updateToolbar();
      });
      el.querySelector("#btn-clear-blocked").addEventListener("click", async () => {
        await api("/api/blocked/clear", { method: "POST" });
        renderInternalPanel("blocked");
      });
      el.querySelector("#rule-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        await api("/api/blocked/rules", { method: "POST", body: { rule: new FormData(e.target).get("rule") } });
        renderInternalPanel("blocked");
      });
      el.querySelector("#allow-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        await api("/api/blocked/allowlist", { method: "POST", body: { host: new FormData(e.target).get("host"), allowed: true } });
        renderInternalPanel("blocked");
      });
      el.querySelectorAll("[data-del-rule]").forEach((b) =>
        b.addEventListener("click", async () => {
          await api("/api/blocked/rules/delete", { method: "POST", body: { id: Number(b.dataset.delRule) } });
          renderInternalPanel("blocked");
        })
      );
      el.querySelectorAll("[data-unallow]").forEach((b) =>
        b.addEventListener("click", async () => {
          await api("/api/blocked/allowlist", { method: "POST", body: { host: b.dataset.unallow, allowed: false } });
          renderInternalPanel("blocked");
        })
      );
      bindOpenLinks(el);
      return;
    }

    if (name === "settings") {
      const s = state.settings;
      const accents = [
        ["indigo", "#6366f1"],
        ["emerald", "#10b981"],
        ["rose", "#f43f5e"],
        ["sky", "#0ea5e9"],
        ["amber", "#f59e0b"],
        ["violet", "#8b5cf6"],
      ];
      el.innerHTML = `<div class="page-container">
        <div class="page-header"><h1>⚙ Settings &amp; Appearance</h1></div>
        <div class="card">
          <div class="settings-grid">
            <div class="setting-item">
              <label>Theme</label>
              <div class="form-row">
                <button class="pill-btn ${s.theme === "dark" ? "primary" : ""}" data-theme="dark">Dark</button>
                <button class="pill-btn ${s.theme === "light" ? "primary" : ""}" data-theme="light">Light</button>
              </div>
            </div>
            <div class="setting-item">
              <label>Accent Color</label>
              <div class="swatch-row">
                ${accents.map(([id, hex]) => `<div class="swatch ${s.accent === id ? "active" : ""}" style="background:${hex}" data-accent="${id}" title="${id}"></div>`).join("")}
              </div>
            </div>
            <div class="setting-item">
              <label>New Tab Greeting</label>
              <input id="set-greeting" class="field" value="${esc(s.newtab_greeting || "")}" />
            </div>
            <div class="setting-item">
              <label>New Tab Background</label>
              <select id="set-bg" class="field">
                ${["aurora", "midnight", "sunset", "forest", "solid"].map((b) => `<option value="${b}" ${s.newtab_background === b ? "selected" : ""}>${b}</option>`).join("")}
              </select>
            </div>
            <div class="setting-item">
              <label>Default Render Mode</label>
              <select id="set-mode" class="field">
                <option value="engine" ${s.default_render_mode === "engine" ? "selected" : ""}>Prizm Engine (From-Scratch)</option>
                <option value="proxy" ${s.default_render_mode === "proxy" ? "selected" : ""}>Proxy (Full HTML iframe)</option>
              </select>
            </div>
            <div class="setting-item">
              <label>Search Engine URL Template</label>
              <input id="set-search" class="field" value="${esc(s.search_engine || "")}" />
            </div>
          </div>
          <div class="form-row" style="margin-top:16px">
            <label><input type="checkbox" id="set-bm-bar" ${s.show_bookmarks_bar !== false ? "checked" : ""} /> Show Bookmarks Bar</label>
            <label><input type="checkbox" id="set-clock" ${s.show_clock !== false ? "checked" : ""} /> Show New Tab Clock</label>
            <label><input type="checkbox" id="set-stats" ${s.show_stats !== false ? "checked" : ""} /> Show New Tab Stats</label>
            <label><input type="checkbox" id="set-strip" ${s.strip_tracking_params !== false ? "checked" : ""} /> Strip Tracking Params (UTM/fbclid)</label>
          </div>
          <div style="margin-top:16px">
            <button id="btn-save-settings" class="pill-btn primary">Save Settings</button>
          </div>
        </div>
      </div>`;
      el.querySelectorAll("[data-theme]").forEach((b) =>
        b.addEventListener("click", async () => {
          const res = await api("/api/settings", { method: "POST", body: { theme: b.dataset.theme } });
          state.settings = res.settings;
          applyTheme();
          renderInternalPanel("settings");
        })
      );
      el.querySelectorAll("[data-accent]").forEach((sw) =>
        sw.addEventListener("click", async () => {
          const res = await api("/api/settings", { method: "POST", body: { accent: sw.dataset.accent } });
          state.settings = res.settings;
          applyTheme();
          renderInternalPanel("settings");
        })
      );
      el.querySelector("#btn-save-settings").addEventListener("click", async () => {
        const res = await api("/api/settings", {
          method: "POST",
          body: {
            newtab_greeting: el.querySelector("#set-greeting").value,
            newtab_background: el.querySelector("#set-bg").value,
            default_render_mode: el.querySelector("#set-mode").value,
            search_engine: el.querySelector("#set-search").value,
            show_bookmarks_bar: el.querySelector("#set-bm-bar").checked,
            show_clock: el.querySelector("#set-clock").checked,
            show_stats: el.querySelector("#set-stats").checked,
            strip_tracking_params: el.querySelector("#set-strip").checked,
          },
        });
        state.settings = res.settings;
        applyTheme();
        toast("Settings saved");
      });
      return;
    }

    // Help
    el.innerHTML = `<div class="page-container">
      <div class="page-header"><h1>Prizm Browser Help</h1></div>
      <div class="card">
        <h3>Keyboard Shortcuts</h3>
        <table class="data-table"><tbody>
          <tr><td><code>Ctrl+T</code></td><td>New Tab</td></tr>
          <tr><td><code>Ctrl+Shift+N</code></td><td>New Incognito Tab</td></tr>
          <tr><td><code>Ctrl+W</code></td><td>Close Tab</td></tr>
          <tr><td><code>Ctrl+L</code></td><td>Focus Address Bar</td></tr>
          <tr><td><code>Ctrl+R</code></td><td>Reload</td></tr>
          <tr><td><code>Ctrl+D</code></td><td>Toggle Bookmark</td></tr>
          <tr><td><code>Ctrl+H</code></td><td>History</td></tr>
          <tr><td><code>Ctrl+J</code></td><td>Downloads</td></tr>
          <tr><td><code>F12</code> / <code>Ctrl+Shift+I</code></td><td>Toggle DevTools</td></tr>
          <tr><td><code>Ctrl+U</code></td><td>View Page Source in DevTools</td></tr>
        </tbody></table>
      </div>
      <div class="card">
        <h3>Rendering Modes</h3>
        <p><strong>Engine:</strong> Fetches HTML &amp; CSS, strips ads/trackers, parses DOM, resolves CSS cascade, computes box-model layout, and paints directly onto an HTML5 Canvas.</p>
        <p><strong>Proxy:</strong> Loads full real-world HTML through the local stripping proxy inside an iframe.</p>
        <p><strong>Sandbox:</strong> Live HTML/CSS editor wired into Prizm's from-scratch browser engine.</p>
      </div>
    </div>`;
  }

  function bindOpenLinks(root) {
    root.querySelectorAll("[data-open]").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        navigate(a.dataset.open);
      });
    });
  }

  // ── Live Sandbox ────────────────────────────────────────────
  async function runSandbox() {
    const html = $("sandbox-editor").value;
    const width = Math.max(380, Math.floor(($("viewport").clientWidth || 1000) / 2) - 24);
    const data = await api("/api/engine/render-html", {
      method: "POST",
      body: { html, width, theme: state.settings.theme || "dark", base_url: "prism://sandbox" },
    });
    const tab = activeTab();
    if (tab && tab.mode === "sandbox") tab.engineData = data;
    paintEngineCanvas($("sandbox-canvas"), data, false);
    $("sandbox-metrics").textContent = `${data.stats?.elements || 0} el · ${data.stats?.css_rules || 0} rules · ${data.stats?.blocked || 0} blocked · ${data.timings_ms?.total || 0}ms`;
    if (state.devtoolsOpen) renderDevTools();
  }

  // ── DevTools ────────────────────────────────────────────────
  function logConsole(level, text) {
    state.consoleLines.push({ level, text, ts: new Date().toLocaleTimeString() });
    if (state.consoleLines.length > 200) state.consoleLines.shift();
  }

  function toggleDevTools(forceOpen, tabName) {
    state.devtoolsOpen = forceOpen !== undefined ? forceOpen : !state.devtoolsOpen;
    if (tabName) state.devtoolsTab = tabName;
    $("devtools").classList.toggle("hidden", !state.devtoolsOpen);
    document.querySelectorAll(".dt-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.dt === state.devtoolsTab);
    });
    if (state.devtoolsOpen) renderDevTools();
  }

  function renderDomTreeHtml(node, depth = 0) {
    if (!node) return "";
    const pad = depth * 14;
    if (node.type === "text") {
      const txt = (node.text || "").trim();
      if (!txt) return "";
      return `<div class="dom-node dom-txt" style="padding-left:${pad}px">"${esc(txt.slice(0, 80))}${txt.length > 80 ? "…" : ""}"</div>`;
    }
    if (node.type === "comment") {
      return `<div class="dom-node dom-txt" style="padding-left:${pad}px">&lt;!-- ${esc((node.text || "").slice(0, 50))} --&gt;</div>`;
    }
    if (node.type === "document") {
      return (node.children || []).map((c) => renderDomTreeHtml(c, 0)).join("");
    }
    const attrs = Object.entries(node.attrs || {})
      .map(([k, v]) => ` <span class="dom-attr">${esc(k)}</span>=<span class="dom-str">"${esc(v)}"</span>`)
      .join("");
    const sel = state.selectedNodeId === node.node_id ? "selected" : "";
    const open = `<div class="dom-node ${sel}" data-nid="${node.node_id}" style="padding-left:${pad}px">&lt;<span class="dom-tag">${esc(node.tag)}</span>${attrs}&gt;</div>`;
    const children = (node.children || []).map((c) => renderDomTreeHtml(c, depth + 1)).join("");
    return open + children;
  }

  function renderDevTools() {
    const body = $("devtools-body");
    const tab = activeTab();
    const data = tab?.engineData;

    if (state.devtoolsTab === "console") {
      const lines = state.consoleLines
        .map((l) => `<div class="console-line ${l.level}"><span class="muted">[${l.ts}]</span> ${esc(l.text)}</div>`)
        .join("");
      body.innerHTML = `<div class="console-wrap">
        <div class="console-log">${lines || '<div class="muted">Try commands: select h1 · links · stats · rules · clear</div>'}</div>
        <form id="dt-console-form" class="console-input-row">
          <span style="color:var(--accent)">&gt;</span>
          <input id="dt-console-input" class="field grow" placeholder="select .card | links | stats | rules | clear" />
        </form>
      </div>`;
      body.querySelector("#dt-console-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const cmd = body.querySelector("#dt-console-input").value.trim();
        if (!cmd) return;
        logConsole("info", `> ${cmd}`);
        if (cmd === "clear") {
          state.consoleLines = [];
        } else if (!data) {
          logConsole("warn", "No Engine DOM loaded on active tab.");
        } else if (cmd === "stats") {
          logConsole("info", JSON.stringify(data.stats));
        } else if (cmd === "links") {
          logConsole("info", (data.links || []).map((l) => `${l.text} -> ${l.href}`).join(" | ") || "(no links)");
        } else if (cmd === "rules") {
          logConsole("info", `${(data.css_rules || []).length} author CSS rules parsed.`);
        } else if (cmd.startsWith("select ")) {
          const sel = cmd.slice(7).trim();
          const hits = Object.values(data.node_styles || {}).filter((ns) => {
            if (sel.startsWith(".")) return (ns.matched_rules || []).some((m) => m.selector.includes(sel));
            return ns.tag === sel.toLowerCase();
          });
          logConsole("info", `Matched ${hits.length} element(s) for "${sel}"`);
        } else {
          logConsole("warn", "Commands: select <tag|.class>, links, stats, rules, clear");
        }
        renderDevTools();
      });
      return;
    }

    if (!data) {
      body.innerHTML = `<div class="muted">Open a page in <strong>Engine</strong> or <strong>Sandbox</strong> mode (e.g. prism://engine-demo) to inspect its DOM, CSS, Layout, Source, and Network!</div>`;
      return;
    }

    if (state.devtoolsTab === "elements") {
      const nid = state.selectedNodeId ?? Object.keys(data.node_styles || {}).map(Number)[0];
      const info = data.node_styles?.[String(nid)];
      const box = info?.box;
      const boxHtml = box
        ? `<div class="box-model">margin ${box.margin.top}/${box.margin.right}/${box.margin.bottom}/${box.margin.left}
            <div class="box-border">border ${box.border.top}/${box.border.right}/${box.border.bottom}/${box.border.left}
              <div class="box-padding">padding ${box.padding.top}/${box.padding.right}/${box.padding.bottom}/${box.padding.left}
                <div class="box-content">${box.content.width} × ${box.content.height}</div>
              </div>
            </div>
          </div>`
        : '<div class="muted" style="margin-bottom:8px">No layout box (non-rendered element)</div>';
      const styleRows = info
        ? Object.entries(info.styles || {})
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([k, v]) => `<div><span class="dom-attr">${esc(k)}</span>: <span class="dom-str">${esc(v)}</span>;</div>`)
            .join("")
        : "";
      body.innerHTML = `<div class="dt-elements-split">
        <div class="dom-tree">${renderDomTreeHtml(data.dom)}</div>
        <div style="overflow:auto">
          <div style="margin-bottom:6px"><strong>&lt;${esc(info?.tag || "none")}&gt;</strong> Computed Styles</div>
          ${boxHtml}
          <div>${styleRows}</div>
        </div>
      </div>`;
      body.querySelectorAll(".dom-node[data-nid]").forEach((el) => {
        el.addEventListener("click", () => {
          state.selectedNodeId = Number(el.dataset.nid);
          if (state.boxOverlay && tab.engineData) {
            paintEngineCanvas(tab.mode === "sandbox" ? $("sandbox-canvas") : $("engine-canvas"), tab.engineData, tab.mode !== "sandbox");
          }
          renderDevTools();
        });
      });
      return;
    }

    if (state.devtoolsTab === "source") {
      const numbered = (data.source_html || "")
        .split("\n")
        .map((line, i) => `<span class="muted">${String(i + 1).padStart(4, " ")} │ </span>${esc(line)}`)
        .join("\n");
      body.innerHTML = `<pre class="source-pre">${numbered}</pre>`;
      return;
    }

    if (state.devtoolsTab === "css") {
      const rules = (data.css_rules || [])
        .map(
          (r) => `<div style="margin-bottom:8px">
            <span class="dom-tag">${esc(r.selectors.join(", "))}</span> {
            ${r.declarations.map((d) => `<div style="padding-left:14px"><span class="dom-attr">${esc(d.prop)}</span>: <span class="dom-str">${esc(d.value)}</span>${d.important ? " !important" : ""};</div>`).join("")}
            }</div>`
        )
        .join("");
      body.innerHTML = rules || '<div class="muted">No author CSS rules on this page (using the Prizm default UA stylesheet).</div>';
      return;
    }

    if (state.devtoolsTab === "network") {
      const rows = (data.network_log || [])
        .map(
          (n) => `<tr>
            <td>${n.blocked ? '<span class="badge red">BLOCKED</span>' : `<span class="badge green">${n.status}</span>`}</td>
            <td>${esc(n.type)}</td>
            <td style="word-break:break-all">${esc(n.url)}</td>
            <td>${n.rule ? `<code>${esc(n.rule)}</code>` : `${n.size || 0} B`}</td>
            <td>${n.elapsed_ms || 0} ms</td>
          </tr>`
        )
        .join("");
      body.innerHTML = `<table class="data-table"><thead><tr><th>Status</th><th>Type</th><th>URL</th><th>Rule / Size</th><th>Time</th></tr></thead><tbody>${rows}</tbody></table>`;
      return;
    }

    if (state.devtoolsTab === "layout") {
      const cmds = (data.display_list || [])
        .slice(0, 120)
        .map((c, i) => `<div><span class="muted">${i}:</span> <span class="dom-tag">${c.kind}</span> ${esc(JSON.stringify(c))}</div>`)
        .join("");
      body.innerHTML = `<div style="margin-bottom:8px">Display List: <strong>${(data.display_list || []).length}</strong> paint commands · Viewport: ${data.viewport?.width}×${data.viewport?.height}</div>${cmds}`;
    }
  }

  // ── Events ──────────────────────────────────────────────────
  function bindEvents() {
    $("btn-new-tab").addEventListener("click", () => createTab("prism://newtab"));
    $("btn-new-incognito").addEventListener("click", () => createTab("prism://newtab", { incognito: true }));
    $("btn-theme").addEventListener("click", async () => {
      const next = (state.settings.theme || "dark") === "dark" ? "light" : "dark";
      const res = await api("/api/settings", { method: "POST", body: { theme: next } });
      state.settings = res.settings;
      applyTheme();
      const tab = activeTab();
      if (tab && !isRichInternal(tab.url) && tab.mode === "engine") {
        navigate(tab.url, { pushHistory: false });
      } else if (tab && tab.mode === "sandbox") {
        runSandbox();
      }
    });
    $("btn-devtools-top").addEventListener("click", () => toggleDevTools());
    $("btn-close-devtools").addEventListener("click", () => toggleDevTools(false));

    $("btn-back").addEventListener("click", () => {
      const t = activeTab();
      if (t && t.historyIndex > 0) {
        t.historyIndex--;
        navigate(t.history[t.historyIndex], { pushHistory: false });
      }
    });
    $("btn-forward").addEventListener("click", () => {
      const t = activeTab();
      if (t && t.historyIndex < t.history.length - 1) {
        t.historyIndex++;
        navigate(t.history[t.historyIndex], { pushHistory: false });
      }
    });
    $("btn-reload").addEventListener("click", () => {
      const t = activeTab();
      if (t) navigate(t.url, { pushHistory: false });
    });
    $("btn-home").addEventListener("click", () => navigate("prism://newtab"));
    $("btn-history").addEventListener("click", () => navigate("prism://history"));
    $("btn-bookmarks-page").addEventListener("click", () => navigate("prism://bookmarks"));
    $("btn-downloads").addEventListener("click", () => navigate("prism://downloads"));
    $("btn-settings").addEventListener("click", () => navigate("prism://settings"));

    $("btn-download-page").addEventListener("click", async () => {
      const t = activeTab();
      if (!t || t.url === "prism://newtab") return;
      const res = await api("/api/downloads", { method: "POST", body: { url: t.url } });
      toast(res.download?.status === "completed" ? `Saved ${res.download.filename}` : `Download failed: ${res.download?.error}`);
    });

    $("btn-bookmark").addEventListener("click", async () => {
      const t = activeTab();
      if (!t) return;
      const res = await api("/api/bookmarks/toggle", { method: "POST", body: { title: t.title, url: t.url } });
      t.bookmarked = Boolean(res.bookmarked);
      await refreshBookmarks();
      toast(t.bookmarked ? "Bookmark added" : "Bookmark removed");
    });

    // Shield popover
    $("btn-shield").addEventListener("click", (e) => {
      e.stopPropagation();
      const pop = $("shield-popover");
      if (!pop.classList.contains("hidden")) {
        pop.classList.add("hidden");
        return;
      }
      const t = activeTab();
      let host = "";
      try { host = new URL(t.url).hostname; } catch (_) {}
      pop.innerHTML = `
        <h4>🛡 Prizm Shield</h4>
        <p>${state.shield.enabled ? "Blocking ads, trackers &amp; UTM params." : "Shield is currently paused."}</p>
        <div class="shield-row"><span>Blocked on this page</span><strong>${t?.blockedCount || 0}</strong></div>
        <div class="shield-row"><span>Active filter rules</span><strong>${state.shield.rule_count || 0}</strong></div>
        <div class="form-row" style="margin-top:10px">
          <button id="pop-toggle-shield" class="pill-btn primary">${state.shield.enabled ? "Pause Shield" : "Enable Shield"}</button>
          ${host ? `<button id="pop-allow-host" class="pill-btn">${t.hostAllowlisted ? "Re-block Host" : "Allow Host"}</button>` : ""}
        </div>
        <div style="margin-top:10px"><a class="link-text" id="pop-open-blocked">Open Shield Dashboard →</a></div>`;
      pop.classList.remove("hidden");
      pop.querySelector("#pop-toggle-shield").addEventListener("click", async () => {
        const res = await api("/api/blocked/toggle", { method: "POST", body: { enabled: !state.shield.enabled } });
        state.shield.enabled = res.enabled;
        pop.classList.add("hidden");
        updateToolbar();
        toast(res.enabled ? "Prizm Shield enabled" : "Prizm Shield paused");
      });
      const allowBtn = pop.querySelector("#pop-allow-host");
      if (allowBtn && host) {
        allowBtn.addEventListener("click", async () => {
          await api("/api/blocked/allowlist", { method: "POST", body: { host, allowed: !t.hostAllowlisted } });
          t.hostAllowlisted = !t.hostAllowlisted;
          pop.classList.add("hidden");
          toast(t.hostAllowlisted ? `Allowlisted ${host}` : `Removed ${host} from allowlist`);
        });
      }
      pop.querySelector("#pop-open-blocked").addEventListener("click", () => {
        pop.classList.add("hidden");
        navigate("prism://blocked");
      });
    });

    document.addEventListener("click", () => {
      $("shield-popover").classList.add("hidden");
      $("omnibox-suggestions").classList.add("hidden");
    });

    // Omnibox + suggestions
    const omni = $("omnibox");
    omni.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        navigate(omni.value);
      } else if (e.key === "Escape") {
        $("omnibox-suggestions").classList.add("hidden");
      }
    });
    omni.addEventListener("input", async () => {
      const q = omni.value.trim();
      if (!q) {
        $("omnibox-suggestions").classList.add("hidden");
        return;
      }
      const data = await api(`/api/suggest?q=${encodeURIComponent(q)}`);
      const items = data.suggestions || [];
      const box = $("omnibox-suggestions");
      if (!items.length) {
        box.classList.add("hidden");
        return;
      }
      box.innerHTML = items
        .map(
          (it) => `<div class="suggest-item" data-url="${esc(it.url)}">
            <span>${it.source === "bookmark" ? "★" : "◷"} ${esc(it.title)}</span>
            <span class="suggest-url">${esc(it.url)}</span>
          </div>`
        )
        .join("");
      box.classList.remove("hidden");
      box.querySelectorAll(".suggest-item").forEach((el) => {
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          navigate(el.dataset.url);
        });
      });
    });

    // Mode switch
    document.querySelectorAll(".mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.mode;
        const t = activeTab();
        if (!t) return;
        t.mode = mode;
        if (mode === "sandbox") {
          navigate("prism://sandbox", { mode: "sandbox" });
        } else if (isRichInternal(t.url) && mode === "proxy") {
          navigate("prism://engine-demo", { mode: "proxy" });
        } else {
          navigate(t.url, { pushHistory: false, mode });
        }
      });
    });

    // Engine canvas link clicks & hover tooltips
    const canvas = $("engine-canvas");
    const tooltip = $("engine-link-tooltip");
    const findHit = (e) => {
      const rect = canvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const y = e.clientY - rect.top;
      return state.linkHitRegions.find((r) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h);
    };
    canvas.addEventListener("mousemove", (e) => {
      const hit = findHit(e);
      canvas.style.cursor = hit ? "pointer" : "default";
      if (hit) {
        tooltip.textContent = hit.href;
        tooltip.style.left = `${e.clientX + 12}px`;
        tooltip.style.top = `${e.clientY + 14}px`;
        tooltip.classList.remove("hidden");
      } else {
        tooltip.classList.add("hidden");
      }
    });
    canvas.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
    canvas.addEventListener("click", (e) => {
      const hit = findHit(e);
      if (hit && hit.href && !hit.href.startsWith("#")) {
        navigate(hit.href);
      }
    });

    // Sandbox controls
    $("btn-sandbox-run").addEventListener("click", runSandbox);
    $("btn-sandbox-preset").addEventListener("click", () => {
      $("sandbox-editor").value = SAMPLE_SANDBOX_HTML;
      runSandbox();
    });
    $("sandbox-editor").addEventListener("input", () => {
      clearTimeout(state.sandboxDebounce);
      state.sandboxDebounce = setTimeout(runSandbox, 260);
    });

    // DevTools tabs & overlay
    document.querySelectorAll(".dt-tab").forEach((b) => {
      b.addEventListener("click", () => toggleDevTools(true, b.dataset.dt));
    });
    $("toggle-box-overlay").addEventListener("change", (e) => {
      state.boxOverlay = e.target.checked;
      const t = activeTab();
      if (t?.engineData) {
        paintEngineCanvas(t.mode === "sandbox" ? $("sandbox-canvas") : $("engine-canvas"), t.engineData, t.mode !== "sandbox");
      }
    });

    // DevTools resizer
    let resizing = false;
    $("devtools-resizer").addEventListener("mousedown", () => (resizing = true));
    window.addEventListener("mousemove", (e) => {
      if (!resizing) return;
      const h = Math.max(120, Math.min(window.innerHeight - 180, window.innerHeight - e.clientY));
      $("devtools").style.height = `${h}px`;
    });
    window.addEventListener("mouseup", () => (resizing = false));

    // Proxy iframe navigation bridge
    window.addEventListener("message", (e) => {
      const msg = e.data;
      if (!msg || typeof msg !== "object") return;
      const t = activeTab();
      if (!t) return;
      if (msg.type === "prism-navigate" && msg.url) {
        navigate(msg.url);
      } else if (msg.type === "prism-proxy-url" && msg.url) {
        t.url = msg.url;
        updateToolbar();
      } else if (msg.type === "prism-proxy-loaded" && msg.title) {
        t.title = msg.title;
        renderTabs();
      }
    });

    // Keyboard shortcuts
    window.addEventListener("keydown", (e) => {
      const ctrl = e.ctrlKey || e.metaKey;
      if (e.key === "F12" || (ctrl && e.shiftKey && e.key.toLowerCase() === "i")) {
        e.preventDefault();
        toggleDevTools();
      } else if (ctrl && e.shiftKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        createTab("prism://newtab", { incognito: true });
      } else if (ctrl && e.key.toLowerCase() === "t") {
        e.preventDefault();
        createTab("prism://newtab");
      } else if (ctrl && e.key.toLowerCase() === "w") {
        e.preventDefault();
        if (state.activeTabId != null) closeTab(state.activeTabId);
      } else if (ctrl && e.key.toLowerCase() === "l") {
        e.preventDefault();
        omni.focus();
        omni.select();
      } else if (ctrl && e.key.toLowerCase() === "r") {
        e.preventDefault();
        const t = activeTab();
        if (t) navigate(t.url, { pushHistory: false });
      } else if (ctrl && e.key.toLowerCase() === "d") {
        e.preventDefault();
        $("btn-bookmark").click();
      } else if (ctrl && e.key.toLowerCase() === "h") {
        e.preventDefault();
        navigate("prism://history");
      } else if (ctrl && e.key.toLowerCase() === "j") {
        e.preventDefault();
        navigate("prism://downloads");
      } else if (ctrl && e.key.toLowerCase() === "u") {
        e.preventDefault();
        toggleDevTools(true, "source");
      }
    });
  }

  bootstrap();
})();
