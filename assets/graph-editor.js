// Graph Editor: the projects of ONE group as a team of agents (docs/graph-editor.md).
// Nodes are projects, links say who may message whom, messages travel as pulses along the links.
// Plain JS + SVG; uses index.html's globals at call time (state, notify, svgIcon, confirmDialog,
// newProjectInGroupDialog, render). Exposes window.GraphEditor = {open(gid, {focus}), close(), isOpen()} and
// window.OrkGraphMap = {mount(el, snapshot, opts)}: the read-only pool map for participants (docs/pools.md).
(function () {
  "use strict";

  // ---------- icons ----------
  const sv = (d, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${d}</svg>`;
  const I = {
    back: sv('<path d="M15 18l-6-6 6-6"/>'),
    graph: sv('<circle cx="5" cy="6" r="2.5"/><circle cx="19" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M7.2 7.3l3.6 8.4M16.8 7.3l-3.6 8.4M7.5 6h9"/>'),
    crown: '<svg viewBox="0 0 26 18" fill="currentColor"><path d="M2 5l5.5 4.5L13 1l5.5 8.5L24 5l-2.2 11H4.2z"/><rect x="4" y="15.2" width="18" height="2.4" rx="1"/></svg>',
    crownS: sv('<path d="M3 7l4.5 4L12 4l4.5 7L21 7l-1.8 11H4.8z" fill="currentColor" stroke="none"/>'),
    layout: sv('<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>'),
    fit: sv('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'),
    plus: sv('<path d="M12 5v14M5 12h14"/>'),
    minus: sv('<path d="M5 12h14"/>'),
    pause: sv('<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>'),
    play: sv('<path d="M7 4.5v15l12-7.5z"/>'),
    panel: sv('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>'),
    send: sv('<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>'),
    ext: sv('<path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>'),
    chat: sv('<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>'),
    trash: sv('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>'),
    check: sv('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
    x: sv('<path d="M6 6l12 12M18 6L6 18"/>'),
    retry: sv('<path d="M3 12a9 9 0 0 1 15.5-6.3L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-15.5 6.3L3 16"/><path d="M3 21v-5h5"/>'),
    host: sv('<rect x="3" y="4" width="18" height="7" rx="1.5"/><rect x="3" y="13" width="18" height="7" rx="1.5"/><path d="M7 7.5h.01M7 16.5h.01"/>'),
    inbox: sv('<path d="M12 3v11M7.5 9.5L12 14l4.5-4.5"/><path d="M4 15v4h16v-4"/>'),
    outbox: sv('<path d="M12 14V3M7.5 7.5L12 3l4.5 4.5"/><path d="M4 15v4h16v-4"/>'),
    worker: sv('<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 10l3 2.5L7 15M12.5 15H17"/>'),    // an agent's terminal (not a person): fallback when the harness icon is unknown
    off: sv('<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>'),
    shield: sv('<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>'),
    gauge: sv('<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/>'),
    loop: sv('<path d="M17 2l4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>'),
    users: sv('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17.5" cy="9" r="2.5"/><path d="M16 14.5a5 5 0 0 1 6 5"/>'),
    swap: sv('<path d="M7 7h13l-4-4M17 17H4l4 4"/>'),
    msgs: sv('<path d="M4 5h16v10H8l-4 4z"/>'),
    pool: sv('<circle cx="12" cy="12" r="9" stroke-dasharray="3 3"/><circle cx="12" cy="9" r="2.4"/><path d="M7.8 16.5a4.6 4.6 0 0 1 8.4 0"/>'),
    bot: sv('<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01M2 13v2M22 13v2"/>'),
    cpu: sv('<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'),
    key: sv('<circle cx="8" cy="15" r="4"/><path d="M10.8 12.2L20 3M16 7l3 3M14 9l2 2"/>'),
    copy: sv('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h10"/>'),
    invite: sv('<path d="M15 19a6 6 0 0 0-12 0"/><circle cx="9" cy="8" r="4"/><path d="M19 8v6M16 11h6"/>'),
    warn: sv('<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>'),
    probe: sv('<path d="M3 12h4l3-8 4 16 3-8h4"/>'),
    ban: sv('<circle cx="12" cy="12" r="9"/><path d="M5.6 18.4L18.4 5.6"/>'),
    globe: sv('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'),
    file: sv('<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/>'),
    chev: sv('<path d="M6 9l6 6 6-6"/>'),
    gear: sv('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),
    door: sv('<path d="M13 4h3a2 2 0 0 1 2 2v14"/><path d="M2 20h3M13 20h9M10 12v.01"/><path d="M13 4.56v16.88a.5.5 0 0 1-.63.48L5 20V5.13a1 1 0 0 1 .76-.97l6-1.5A1 1 0 0 1 13 3.66z"/>'),
    split: sv('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 13h18"/>'),
  };

  const API = (gid) => `/api/groups/${encodeURIComponent(gid)}/team`;
  const PAPI = (gid) => `/api/groups/${encodeURIComponent(gid)}/pool`;
  const isPool = (slug) => typeof slug === "string" && slug.startsWith("pool:");
  const nidOf = (slug) => String(slug).slice(5);
  const NODE_W = 248, NODE_H = 100;
  // the harness icon of the New-project wizard (/assets/harness/<icon>): from the node data, else the harness list
  // index.html loaded (_harnesses), by harness id; "" = unknown (the generic worker icon is shown)
  function harnessIcon(d) {
    if (d && d.harness_icon) return d.harness_icon;
    const id = d && d.harness;
    if (!id) return "";
    try { const l = (typeof _harnesses !== "undefined" && _harnesses) || []; return ((l.find((x) => x.id === id)) || {}).icon || ""; } catch (e) { return ""; }
  }
  const harnessSrc = (icon) => `/assets/harness/${encodeURIComponent(icon)}`;
  const KIND_COLOR = { task: "--ge-task", report: "--ge-report", note: "--ge-note", user: "--ge-user" };

  const S = {
    gid: null, open: false, built: false, data: null,
    nodes: new Map(),          // slug -> {d, x, y, el}
    links: [],
    msgs: new Map(), since: null, msgVer: 0, firstMsgs: true,
    requests: [],
    view: { x: 0, y: 0, k: 1 },
    sel: null,                 // {type: "node"|"link", id}
    tab: "inspector", filter: "all", expanded: new Set(),
    timers: [], saveT: null, viewT: null, space: false,
    dom: {}, linking: null, pointers: new Map(), pinch: null,
    // pools (docs/pools.md): null = no pool API on this Ork (the pool controls stay hidden)
    pool: null, poolSig: null, freshKey: null, poolAdv: false, compute: null, computeT: 0, customReq: new Set(), attach: new Map(),
    // add node / context menu / radial (one floating menu at a time); where new nodes go
    menu: null, menuToggled: 0, placeAt: new Map(), placedNew: false, ctaSkip: false,
  };

  // ---------- helpers ----------
  async function api(method, url, body) {
    const r = await fetch(url, {
      method, cache: "no-store",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (r.status === 401) { try { state.user = null; render(); } catch (e) {} throw new Error("login required"); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `error ${r.status}`);
    return d;
  }
  const toast = (m, k) => { try { notify(m, k); } catch (e) {} };
  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "html") e.innerHTML = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  }
  const keep = (xs) => xs.flat().filter((x) => x != null && x !== false);
  const svgEl = (tag, attrs) => {
    const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    return e;
  };
  const cssVar = (name, el) => getComputedStyle(el || S.dom.root).getPropertyValue(name).trim() || "#5b8cff";
  const ts = (v) => {
    if (v == null || v === "") return 0;
    if (typeof v === "number") return v < 1e12 ? v * 1000 : v;
    const n = Date.parse(v);
    return isNaN(n) ? 0 : n;
  };
  function ago(v) {
    const t = ts(v);
    if (!t) return "";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 45) return "now";
    if (s < 3600) return `${Math.round(s / 60)} min`;
    if (s < 86400) return `${Math.round(s / 3600)} h`;
    return new Date(t).toLocaleDateString();
  }
  const mSrc = (m) => m.src ?? m.from ?? "";
  const mDst = (m) => m.dst ?? m.to ?? "";
  const mKind = (m) => (mSrc(m) === "user" ? "user" : (m.kind || "note"));
  const nodeName = (slug) => slug === "user" ? "You" : (S.nodes.get(slug)?.d.name || slug);
  const settings = () => (S.data && S.data.settings) || {};
  const enabled = () => !!settings().enabled;
  const linkBetween = (a, b) => S.links.find((l) => (l.a === a && l.b === b) || (l.a === b && l.b === a));

  // ---------- build ----------
  function build() {
    const root = document.getElementById("graph-view");
    S.dom.root = root;
    root.innerHTML = `
      <div class="ge-top">
        <a class="ge-back" href="#/" title="Back to the projects">${I.back}</a>
        <div class="ge-title"><span class="ge-gicon"></span><div><h2></h2><div class="ge-sub"></div></div><span class="ge-exp" title="The Graph Editor and Pools work, but their behaviour may still change in later releases">experimental</span></div>
        <label class="ge-switch" title="Enable Graph: the linked projects of this workspace can message each other through Ork">
          <input type="checkbox" class="ge-enable" aria-label="Enable Graph"><span class="ge-knob"></span><span class="ge-switch-label">Enable Graph</span>
        </label>
        <label class="ge-switch ge-poolsw" title="Open as pool: people with another Ork can join and fill the pool seats of this workspace" hidden>
          <input type="checkbox" class="ge-poolen" aria-label="Pool"><span class="ge-knob pool"></span><span class="ge-switch-label">Pool</span>
        </label>
        <button class="ge-btn ge-invite" title="Invite: the Ork address, pool name and key others need to join" hidden>${I.invite}<span class="ge-lbl">Invite</span></button>
        <div class="ge-chips"></div>
        <div class="ge-spacer"></div>
        <button class="ge-btn ge-pause" hidden></button>
        <button class="ge-btn ge-layout" title="Arrange the graph: master on top, workers below">${I.layout}<span class="ge-lbl">Auto-layout</span></button>
        <button class="ge-btn ge-fitb" title="Fit to view (F)">${I.fit}<span class="ge-lbl">Fit</span></button>
        <button class="ge-btn primary ge-add" title="Add a node: a project of this workspace, or a pool seat filled by another Ork" aria-haspopup="menu">${I.plus}<span class="ge-lbl">Add node</span></button>
        <button class="ge-btn icon ge-ptoggle" title="Panel">${I.panel}</button>
      </div>
      <div class="ge-main">
       <div class="ge-col">
        <div class="ge-canvas" tabindex="0">
          <svg class="ge-svg">
            <defs>
              <marker id="ge-arr-command" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L10 5L0 10z" style="fill: var(--ge-task)"/></marker>
              <marker id="ge-arr-peer" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L10 5L0 10z" style="fill: var(--ge-hi)"/></marker>
              <marker id="ge-arr-calls" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L10 5L0 10z" style="fill: var(--ge-compute)"/></marker>
              <filter id="ge-glow" x="-200%" y="-200%" width="500%" height="500%">
                <feGaussianBlur stdDeviation="3.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
              </filter>
            </defs>
            <g class="ge-vp"><g class="ge-edges"></g><g class="ge-pulses"></g><path class="ge-draft" d="" style="display:none"/></g>
          </svg>
          <div class="ge-nodes"></div>
          <div class="ge-pop" hidden></div>
          <div class="ge-zoom">
            <button class="ge-zout" title="Zoom out">${I.minus}</button><span class="ge-zpct">100%</span>
            <button class="ge-zin" title="Zoom in">${I.plus}</button><button class="ge-zfit" title="Fit (F)">${I.fit}</button>
          </div>
          <svg class="ge-mini"></svg>
          <div class="ge-hint">Drag from a node's edge dot to link it (drop on empty space to create a node) · right-click for more · <kbd>scroll</kbd> zoom · drag the background to pan · <kbd>F</kbd> fit</div>
          <div class="ge-banner" role="status" hidden></div>
          <div class="ge-cta" hidden></div>
          <div class="ge-loading">Loading the graph…</div>
        </div>
        <div class="ge-part-map" hidden></div>
        <div class="ge-split" role="separator" aria-orientation="horizontal" aria-label="Resize the project pane" tabindex="0" title="Drag to resize" hidden></div>
        <section class="ge-proj" aria-label="Project" hidden>
          <div class="ge-proj-h">
            <button class="ge-proj-tog" type="button" title="Collapse" aria-expanded="true">${I.chev}</button>
            <span class="ge-proj-i"></span><b class="ge-proj-name"></b><span class="ge-proj-sub"></span><span class="ge-proj-sp"></span>
            <button class="ge-proj-ext" type="button" title="Open in a new tab">${I.ext}</button>
            <button class="ge-proj-x" type="button" title="Close">${I.x}</button>
          </div>
          <div class="ge-proj-body"></div>
        </section>
       </div>
        <aside class="ge-panel">
          <div class="ge-part-panel" hidden></div>
          <div class="ge-tabs">
            <button class="ge-tab" data-tab="inspector">Inspector</button>
            <button class="ge-tab" data-tab="messages">Messages <span class="ge-count" data-c="messages" hidden></span></button>
            <button class="ge-tab" data-tab="settings">Graph Settings</button>
            <button class="ge-tab" data-tab="requests">Requests <span class="ge-count" data-c="requests" hidden></span></button>
            <button class="ge-tab" data-tab="pool" hidden>Pool Settings <span class="ge-count" data-c="pool" hidden></span></button>
          </div>
          <div class="ge-pbody" data-body="inspector"></div>
          <div class="ge-pbody" data-body="messages" hidden></div>
          <div class="ge-pbody" data-body="settings" hidden></div>
          <div class="ge-pbody" data-body="requests" hidden></div>
          <div class="ge-pbody" data-body="pool" hidden></div>
        </aside>
      </div>`;
    const q = (s) => root.querySelector(s);
    Object.assign(S.dom, {
      title: q(".ge-title h2"), sub: q(".ge-sub"), gicon: q(".ge-gicon"), enable: q(".ge-enable"), chips: q(".ge-chips"),
      pause: q(".ge-pause"), canvas: q(".ge-canvas"), svg: q(".ge-svg"), vp: q(".ge-vp"), edges: q(".ge-edges"),
      pulses: q(".ge-pulses"), draft: q(".ge-draft"), nodes: q(".ge-nodes"), pop: q(".ge-pop"), zpct: q(".ge-zpct"),
      mini: q(".ge-mini"), hint: q(".ge-hint"), cta: q(".ge-cta"), banner: q(".ge-banner"), loading: q(".ge-loading"), panel: q(".ge-panel"),
    });
    S.dom.enable.addEventListener("change", () => toggleGraph(S.dom.enable.checked));
    S.dom.pause.addEventListener("click", () => saveSettings({ paused: !settings().paused }));
    q(".ge-layout").addEventListener("click", () => autoLayout(true));
    q(".ge-fitb").addEventListener("click", () => fit(true));
    q(".ge-zfit").addEventListener("click", () => fit(true));
    q(".ge-zin").addEventListener("click", () => zoomBy(1.25));
    q(".ge-zout").addEventListener("click", () => zoomBy(0.8));
    q(".ge-add").addEventListener("click", (e) => addNodeMenu(e.currentTarget));
    S.dom.poolsw = q(".ge-poolsw"); S.dom.poolen = q(".ge-poolen"); S.dom.invite = q(".ge-invite");
    S.dom.poolen.addEventListener("change", () => togglePool(S.dom.poolen.checked));
    S.dom.invite.addEventListener("click", () => inviteDialog());
    q(".ge-ptoggle").addEventListener("click", () => S.dom.panel.classList.toggle("open"));
    root.querySelectorAll(".ge-tab").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
    S.dom.mini.addEventListener("pointerdown", miniNav);
    bindCanvas();
    bindPane();
    document.addEventListener("keydown", onKey);
    document.addEventListener("keyup", (e) => { if (e.code === "Space") { S.space = false; S.dom.canvas.classList.remove("space"); } });
    window.addEventListener("resize", () => { if (S.open) { drawMini(); closeMenu(); } });
    setTimeout(() => { S.dom.hint.style.opacity = "0"; }, 9000);
    S.built = true;
  }

  // ---------- open / close ----------
  // opts.focus (C1, #/g/<gid>/graph/<focus>): a node slug to select, inspect and bring into view once loaded
  // (owner graph: a project slug or a pool seat "pool:<nid>"; participant workspace: the local seat project slug)
  async function open(gid, opts) {
    if (!S.built) build();
    const focus = opts && opts.focus != null && opts.focus !== "" ? String(opts.focus) : null;
    const changed = S.gid !== gid;
    if (!changed && S.open && S.loaded && focus) { applyFocus(focus); return; }     // already open: just move the focus
    if (changed) {
      S.loaded = false; closePane(); psDestroy();
      S.gid = gid; S.data = null; S.ctaSkip = false; S.placeAt.clear(); S.nodes.clear(); S.links = []; S.msgs.clear(); S.since = null; S.firstMsgs = true;
      S.requests = []; S.sel = null; S.expanded.clear(); S.view = { x: 0, y: 0, k: 1 };
      S.pool = null; S.poolSig = null; S.freshKey = null; S.compute = null; S.computeT = 0; S.customReq.clear();
      partReset();
      S.dom.nodes.innerHTML = ""; S.dom.edges.innerHTML = ""; S.dom.loading.hidden = false; S.dom.cta.hidden = true;
      S.dom.title.textContent = ""; S.dom.sub.textContent = "";
    }
    for (const id of ["home-view", "settings-view", "project-view"]) { const e = document.getElementById(id); if (e) e.hidden = true; }
    try { closeTranscript(); } catch (e) {}
    try { state.current = null; } catch (e) {}
    S.dom.root.hidden = false;
    document.body.classList.add("graph");
    S.open = true;
    setTab(S.tab);
    stopPolls();
    await loadTeam(true);
    if (!S.open || S.gid !== gid) return;
    S.loaded = !!S.data;
    if (focus) applyFocus(focus);
    if (S.part) {      // the workspace of a pool joined: the owner's map, read-only
      S.timers.push(setInterval(() => { if (!document.hidden) loadParticipant(); }, 4000));
      S.timers.push(setInterval(() => { if (!document.hidden && !S.partStatsBusy) loadPartStats(); }, 60000));
      return;
    }
    await loadMessages();
    loadRequests();
    loadPool();
    S.timers.push(setInterval(() => { if (!document.hidden) loadPool(); }, 4000));
    S.timers.push(setInterval(() => { if (!document.hidden) loadTeam(false); }, 3000));
    S.timers.push(setInterval(() => { if (!document.hidden) loadMessages(); }, 2000));
    S.timers.push(setInterval(() => { if (!document.hidden) loadRequests(); }, 6000));
    S.timers.push(setInterval(() => { if (!document.hidden) refreshAgo(); }, 30000));
    S.dom.canvas.focus({ preventScroll: true });
  }
  function close() {
    if (!S.open) return;
    flushFields();
    S.open = false;
    if (S.trainsCtl) S.trainsCtl.clear();
    stopPolls();
    flushLayout();
    hidePop();
    closeMenu();
    closeDialog();
    closePane();          // the embedded page (and its terminal) goes away with the editor
    psDestroy();
    if (S.dom.root) S.dom.root.hidden = true;
    document.body.classList.remove("graph");
  }
  function stopPolls() { S.timers.forEach(clearInterval); S.timers = []; }

  // ---------- data ----------
  async function loadTeam(first) {
    let d;
    try { d = await api("GET", API(S.gid)); }
    catch (e) {
      if (first) {
        toast(/not found|404/i.test(e.message) ? "Workspace not found" : "Graph Editor: " + e.message, "err");
        S.dom.loading.textContent = "Could not load the graph: " + e.message;
        if (/not found|404/i.test(e.message)) location.hash = "#/";
      }
      return;
    }
    if (!S.open) return;
    if (d.participant || S.part) { S.data = d; await enterParticipant(d); return; }
    // idle seconds move on every poll: compare them by the minute (what the labels show)
    const sig = JSON.stringify([(d.nodes || []).map((x) => ({ ...x, chat: x.chat && { ...x.chat, idle: Math.floor((x.chat.idle || 0) / 60) } })),
      d.links, d.settings, d.stats, d.group]);
    if (!first && sig === S.teamSig) { S.data = d; return; }
    S.teamSig = sig;
    S.data = d;
    S.links = (d.links || []).slice();
    mergeNodes(d.nodes || [], d.layout || {}, first);
    if (S.pane) { if (paneEligible(S.pane.slug)) paneRender(); else closePane(); }
    S.dom.loading.hidden = true;
    renderTop();
    renderNodes();
    renderEdges();
    renderCta();
    if (first) {
      const vp = d.layout && d.layout.viewport;
      if (vp && isFinite(vp.k) && vp.k > 0) { S.view = { x: +vp.x || 0, y: +vp.y || 0, k: +vp.k }; applyView(); }
      else fit(false);
    }
    renderPanel(["inspector", "settings", "pool"]);
    syncTrains();
  }

  function mergeNodes(list, layout, first) {
    const pos = (layout && layout.nodes) || {};
    const seen = new Set();
    let unplaced = [];
    for (const d of list) {
      seen.add(d.slug);
      const n = S.nodes.get(d.slug);
      if (n) { n.d = d; continue; }
      const p = pos[d.slug];
      const node = { d, x: p ? +p.x : NaN, y: p ? +p.y : NaN, el: null };
      // a saved position on top of a node already shown (e.g. a pool seat placed by the server) → place it anew
      const clash = !first && isFinite(node.x) && [...S.nodes.values()].some((o) => Math.abs(o.x - node.x) < NODE_W && Math.abs(o.y - node.y) < NODE_H);
      S.nodes.set(d.slug, node);
      // a node created from the canvas (Add node here, a dropped link, Clone): where the user asked for it
      const want = S.placeAt.get(d.slug);
      if (want) {
        node.x = Math.round(want.x); node.y = Math.round(want.y);
        S.placeAt.delete(d.slug);
        S.placedNew = true;
        continue;
      }
      if (!p || !isFinite(node.x) || !isFinite(node.y) || clash) unplaced.push(node);
    }
    for (const [slug, n] of [...S.nodes]) {
      if (!seen.has(slug)) { n.el && n.el.remove(); S.nodes.delete(slug); if (S.sel && S.sel.type === "node" && S.sel.id === slug) S.sel = null; }
    }
    if (S.sel && S.sel.type === "link" && !S.links.some((l) => String(l.id) === String(S.sel.id))) { S.sel = null; hidePop(); }
    if (S.placedNew) { S.placedNew = false; scheduleLayoutSave(); }
    if (!unplaced.length) return;
    if (unplaced.length === S.nodes.size || (first && [...S.nodes.values()].every((n) => unplaced.includes(n) || isPool(n.d.slug)))) { autoLayout(false); return; }
    // new projects: to the right of what is there, stacked
    const placed = [...S.nodes.values()].filter((n) => !unplaced.includes(n));
    const maxX = Math.max(...placed.map((n) => n.x + NODE_W));
    const minY = Math.min(...placed.map((n) => n.y));
    unplaced.forEach((n, i) => { n.x = maxX + 80; n.y = minY + i * (NODE_H + 40); });
    if (!first) scheduleLayoutSave();
  }

  async function loadMessages() {
    const q = S.since ? `?since=${encodeURIComponent(S.since)}&limit=200` : "?limit=200";
    let d;
    try { d = await api("GET", `${API(S.gid)}/messages${q}`); } catch (e) { return; }
    if (!S.open) return;
    let changed = false;
    for (const m of d.messages || []) {
      const prev = S.msgs.get(m.id);
      const st = m.state;
      if (!prev || prev.state !== st || prev.text !== m.text || prev.detail !== m.detail) changed = true;
      if (!S.firstMsgs && st === "delivered" && (!prev || prev.state !== "delivered") && mDst(m) !== "user") pulse(mSrc(m), mDst(m), mKind(m));
      S.msgs.set(m.id, m);
      const u = m.updated_at || m.created_at;
      if (!d.now && u && (!S.since || ts(u) > ts(S.since))) S.since = u;
    }
    if (d.now) S.since = d.now;      // the server's clock: no message is missed between two polls
    S.firstMsgs = false;
    if (changed) { S.msgVer++; renderCounts(); renderEdges(); renderPanel(["messages", "inspector"]); }
    syncTrains();
  }

  async function loadRequests() {
    try {
      const d = await api("GET", `${API(S.gid)}/requests`);
      if (!S.open) return;
      const sig = JSON.stringify(d.requests || []);
      if (sig !== S.reqSig) { S.reqSig = sig; S.requests = d.requests || []; renderCounts(); renderPanel(["requests"]); }
    } catch (e) {}
  }

  async function saveSettings(patch) {
    try {
      const d = await api("PUT", `${API(S.gid)}/settings`, patch);
      if (S.data) S.data.settings = { ...(S.data.settings || {}), ...(d.settings || d || {}), ...patch };
      renderTop(); renderCta(); renderPanel(["settings", "inspector"]);
      if ("enabled" in patch) toast(patch.enabled ? "Graph enabled: linked projects can message each other" : "Graph off: nothing is delivered between projects (layout and links are kept)", "ok");
      else if ("paused" in patch) toast(patch.paused ? "Graph paused: nothing is delivered" : "Graph resumed", "ok");
      else toast("Saved", "ok");
    } catch (e) { toast("Error: " + e.message, "err"); renderTop(); renderPanel(["settings"]); }
  }

  function scheduleLayoutSave() { clearTimeout(S.saveT); S.saveT = setTimeout(saveLayout, 700); }
  function scheduleViewSave() { clearTimeout(S.viewT); S.viewT = setTimeout(saveLayout, 1500); }
  function flushLayout() { if (S.saveT || S.viewT) { clearTimeout(S.saveT); clearTimeout(S.viewT); saveLayout(); } }
  async function saveLayout() {
    S.saveT = S.viewT = null;
    if (!S.gid || !S.nodes.size) return;
    const nodes = {};
    for (const [slug, n] of S.nodes) nodes[slug] = { x: Math.round(n.x), y: Math.round(n.y) };
    const viewport = { x: Math.round(S.view.x), y: Math.round(S.view.y), k: +S.view.k.toFixed(3) };
    try { await api("PUT", `${API(S.gid)}/layout`, { nodes, viewport }); } catch (e) {}
  }

  // ---------- top bar ----------
  function renderTop() {
    const d = S.data || {}, g = d.group || {}, st = settings(), stats = d.stats || {};
    S.dom.title.textContent = g.name || "Workspace";
    const nPool = [...S.nodes.keys()].filter(isPool).length, nProj = S.nodes.size - nPool;
    S.dom.sub.textContent = `Graph Editor · ${nProj} project${nProj === 1 ? "" : "s"}` + (nPool ? ` · ${nPool} pool seat${nPool === 1 ? "" : "s"}` : "");
    try { S.dom.gicon.innerHTML = svgIcon(g.icon || "folder"); } catch (e) { S.dom.gicon.innerHTML = I.graph; }
    S.dom.gicon.style.color = g.color || "var(--accent)";
    document.title = `${g.name || "Workspace"} · Graph · ORK`;
    S.dom.enable.checked = !!st.enabled;
    const none = !S.nodes.size;      // empty group: nothing to arrange, pause or count yet
    S.dom.pause.hidden = !st.enabled || none;
    S.dom.root.querySelector(".ge-layout").hidden = none;
    S.dom.root.querySelector(".ge-fitb").hidden = none;
    S.dom.pause.className = "ge-btn ge-pause" + (st.paused ? " warn" : "");
    S.dom.pause.innerHTML = st.paused ? `${I.play}<span class="ge-lbl">Resume</span>` : `${I.pause}<span class="ge-lbl">Pause</span>`;
    S.dom.pause.title = st.paused ? "Deliver the waiting messages again" : "Stop every delivery (messages wait in the queue)";
    const chips = [];
    if (st.enabled && !none) {
      if (st.paused) chips.push(h("span", { class: "ge-chip paused", html: `${I.pause.replace("<svg", '<svg width="12" height="12"')} Paused` }));
      const pend = stats.pending_approval || 0;
      if (pend) chips.push(h("span", { class: "ge-chip warn", title: "Messages waiting for your approval", onclick: () => { S.filter = "pending"; setTab("messages"); } },
        h("b", {}, pend), " to approve"));
      chips.push(h("span", { class: "ge-chip", title: "Messages waiting to be delivered" }, h("b", {}, stats.queued || 0), " queued"));
      const max = stats.max_per_hour || st.max_per_hour || 0, done = stats.delivered_hour || 0;
      const pct = max ? Math.min(100, (done / max) * 100) : 0;
      const meter = h("span", { class: "ge-meter" + (pct >= 100 ? " full" : pct >= 75 ? " hi" : "") }, h("i", { style: `width:${pct}%` }));
      chips.push(h("span", { class: "ge-chip", title: "Delivered in the last hour / limit per hour" }, h("b", {}, done), `/${max || "∞"} h`, meter));
    }
    // pool: switch, Invite, Add pool seat, and what needs the owner
    const P = S.pool, pst = poolSettings(), first = [];
    // a team that is not a pool shows only the switch: the rest appears once the pool is open (or has seats)
    const active = !!P && (pst.enabled || (P.nodes || []).length > 0 || poolSeats().length > 0 || poolRequests().length > 0);
    S.dom.poolsw.hidden = !P;
    S.dom.poolen.checked = !!pst.enabled;
    S.dom.invite.hidden = !P || !pst.enabled;
    const ptab = S.dom.root.querySelector('.ge-tab[data-tab="pool"]');
    if (ptab.hidden !== !active) { ptab.hidden = !active; if (!active && S.tab === "pool") setTab("inspector"); }
    ptab.parentNode.classList.toggle("has-pool", active);
    if (P && pst.enabled) {
      const reach = P.reachable || {};
      S.dom.invite.classList.toggle("warn", reach.ok === false);
      if (reach.ok === false) first.push(h("span", { class: "ge-chip warn", title: (reach.detail || "Other Orks cannot reach this Ork") + " · click for the invite", onclick: () => inviteDialog(), html: `${I.warn.replace("<svg", '<svg width="12" height="12"')}` }, "Not reachable"));
      const req = poolRequests().length;
      if (req) first.push(h("span", { class: "ge-chip warn", title: "People asking to join the pool", onclick: () => setTab("pool") }, h("b", {}, req), req === 1 ? " join request" : " join requests"));
      const live = poolSeats().filter((x) => x.state === "live").length;
      chips.push(h("span", { class: "ge-chip pool", title: "Pool seats filled by other Orks and live", onclick: () => setTab("pool") }, h("b", {}, live), live === 1 ? " seat live" : " seats live"));
    }
    S.dom.chips.replaceChildren(...first, ...chips);
    renderBanner();
  }

  // no master: a notice over the canvas (non-blocking) while the graph is on and has projects
  function renderBanner() {
    const b = S.dom.banner;
    if (!b) return;
    const projects = [...S.nodes.values()].filter((n) => !isPool(n.d.slug));
    const show = !!S.data && enabled() && projects.length > 0 && !projects.some((n) => n.d.role === "master");
    b.hidden = !show;
    if (!show) { b.replaceChildren(); return; }
    if (b.childNodes.length) return;
    b.append(h("span", { class: "ge-banner-i", html: I.warn }),
      h("span", {}, h("b", {}, "No master in this workspace. "),
        "Select a project and set its Role to ", h("b", {}, "Master"), " in the Inspector, so the agents know who coordinates."));
  }

  function renderCounts() {
    const pend = [...S.msgs.values()].filter((m) => m.state === "pending_approval").length;
    const reqs = S.requests.filter((r) => (r.state || "pending") === "pending").length;
    const set = (c, n) => { const e = S.dom.root.querySelector(`.ge-count[data-c="${c}"]`); e.hidden = !n; e.textContent = n; };
    set("messages", pend); set("requests", reqs);
    set("pool", S.pool ? poolRequests().length : 0);
  }

  function renderCta() {
    const cta = S.dom.cta;
    if (!S.data) { cta.hidden = true; return; }
    if (!S.nodes.size) {
      cta.hidden = false;
      cta.replaceChildren(h("div", { class: "ge-cta-card" },
        h("div", { class: "ge-cta-art", html: ART }),
        h("h3", {}, "No projects in this workspace yet"),
        h("p", {}, "The Graph Editor shows the projects of this workspace as a graph of agents. Add a node to start: a project of this workspace" +
          (S.pool ? ", or a pool seat filled by another Ork." : ".")),
        h("div", { class: "ge-cta-acts" }, h("button", { class: "ge-btn primary", "aria-haspopup": "menu", onclick: (e) => addNodeMenu(e.currentTarget), html: `${I.plus} Add node` }))));
      return;
    }
    if (!enabled() && !S.ctaSkip) {
      cta.hidden = false;
      const li = (icon, txt) => h("li", { html: icon }, h("span", {}, txt));
      cta.replaceChildren(h("div", { class: "ge-cta-card" },
        h("div", { class: "ge-cta-art", html: ART }),
        h("h3", {}, `Enable Graphs for “${(S.data.group || {}).name || "this workspace"}”`),
        h("p", {}, "With the graph on, the projects you link can talk to each other, locally or remotely: Ork types each message into the target chat when it is idle and brings the answer back. A master hands out tasks to its workers and collects their reports."),
        h("ul", {},
          li(I.graph, "Draw links between the projects: only linked chats can talk."),
          li(I.pool, "Locally on this Ork, on remote hosts, and, with a pool, with seats filled by other people's Orks."),
          li(I.shield, "Agents' tasks wait for your approval (you can change it), and the graph can be paused at any time."),
          li(I.gauge, `Limits: ${settings().max_per_hour || 30} messages per hour, ${settings().max_hops || 6} hops per chain, so loops stop by themselves.`)),
        h("div", { class: "ge-cta-acts" },
          h("button", { class: "ge-btn primary", onclick: () => saveSettings({ enabled: true }), html: `${I.check} Enable Graph` }),
          h("button", { class: "ge-btn", onclick: () => { S.ctaSkip = true; cta.hidden = true; }, }, "Just look at the graph"))));
      return;
    }
    cta.hidden = true;
  }

  // the Enable Graph switch: turning it off says what it means first
  async function toggleGraph(on) {
    if (!on) {
      S.dom.enable.checked = true;
      let ok = true;
      try { ok = await confirmDialog("Turn the graph off?", "Nothing is delivered between the projects of this workspace while it is off. The layout, links and roles are kept; turn it on again whenever you like.", "Turn off"); } catch (e) {}
      if (!ok) return;
      S.ctaSkip = true;        // they know what the graph is: no big card over the canvas
    }
    saveSettings({ enabled: on });
  }

  const ART = `<svg viewBox="0 0 120 72" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
    <path d="M60 22 C60 34 26 34 26 50" opacity=".55"/><path d="M60 22 C60 34 94 34 94 50" opacity=".55"/><path d="M60 22 V50" opacity=".55" stroke-dasharray="4 4"/>
    <rect x="44" y="6" width="32" height="16" rx="5" fill="currentColor" fill-opacity=".14"/>
    <rect x="10" y="50" width="32" height="16" rx="5" fill="currentColor" fill-opacity=".08"/>
    <rect x="44" y="50" width="32" height="16" rx="5" fill="currentColor" fill-opacity=".08"/>
    <rect x="78" y="50" width="32" height="16" rx="5" fill="currentColor" fill-opacity=".08"/>
    <circle cx="60" cy="36" r="3" fill="currentColor"><animate attributeName="cy" values="22;50" dur="1.6s" repeatCount="indefinite"/><animate attributeName="opacity" values="1;0" dur="1.6s" repeatCount="indefinite"/></circle></svg>`;

  // ---------- nodes ----------
  function stateOf(d) {
    const c = d.chat;
    if (!c) return { cls: "st-off", label: "chat closed" };
    const map = { working: "working", waiting: "waiting for you", trust: "needs trust", ready: "ready", starting: "starting…" };
    const st = c.state || "running";
    let label = map[st] || st;
    // never c.detail: it is the harness spinner text ("Discombobulating…"), like the home cards (just "working")
    if (st === "ready" && c.idle >= 120) label += ` · ${Math.round(c.idle / 60)} min idle`;
    return { cls: "st-" + st, label };
  }

  function renderNodes() {
    for (const [slug, n] of S.nodes) {
      if (isPool(slug) || n.d.pool) { renderPoolNode(slug, n); continue; }
      const d = n.d, role = d.role || "worker", st = stateOf(d);
      const sig = JSON.stringify([d.name, d.description, d.harness_icon, d.harness_label, d.remote, d.host, role, st.label, st.cls, d.can_receive, d.can_send, d.created_by || ""]);
      if (!n.el) {
        n.el = h("div", { class: "ge-node", "data-slug": slug });
        bindNode(n);
        S.dom.nodes.append(n.el);
      }
      if (n.sig !== sig) {
        n.sig = sig;
        n.el.className = `ge-node role-${role} ${st.cls}` + (S.sel && S.sel.type === "node" && S.sel.id === slug ? " selected" : "");
        const icon = harnessIcon(d) ? harnessSrc(harnessIcon(d)) : "";
        n.el.innerHTML = "";
        if (role === "master") n.el.append(h("span", { class: "gn-crown", html: I.crown }));
        n.el.append(
          h("div", { class: "gn-head" },
            icon ? h("img", { class: "gn-icon", src: icon, alt: "", title: d.harness_label || d.harness || "" })
              : h("span", { class: "gn-kind proj", title: d.harness_label || d.harness || "Project", html: I.worker }),
            h("span", { class: "gn-name", title: d.name || slug }, d.name || slug),
            role === "master" ? h("span", { class: "gn-role", title: "Master: hands out tasks", html: `${I.crownS}master` })
              : role === "off" ? h("span", { class: "gn-role", title: "Off: no messages in or out" }, "off") : null),
          h("div", { class: "gn-desc", title: d.description || "" }, d.description || (d.harness_label || "")),
          h("div", { class: "gn-foot" },
            h("span", { class: "gn-state", title: "Chat state" }, h("i", { class: "gn-dot" }), st.label),
            d.remote ? h("span", { class: "gn-host", title: `Remote project on ${d.host || "a host"}`, html: I.host }, d.host || "remote") : null,
            d.created_by ? h("span", { class: "gn-by", title: `Added by ${nodeName(d.created_by)}` }, `added by ${d.created_by}`) : null,
            (!d.can_receive || !d.can_send) ? h("span", { class: "gn-caps" },     // only what it cannot do
              !d.can_receive ? h("span", { class: "gn-cap no", title: "Cannot receive graph messages (harness not supported yet)", html: I.inbox }) : null,
              !d.can_send ? h("span", { class: "gn-cap no", title: d.remote ? "Cannot send with team.py: it runs on the host. Its replies still come back, read from its screen." : "Cannot send with team.py", html: I.outbox }) : null) : null),
          ...["t", "r", "b", "l"].map((p) => h("span", { class: `ge-port p-${p}`, "data-port": p, title: "Drag to another project to link" })));
      }
      n.el.style.left = n.x + "px";
      n.el.style.top = n.y + "px";
    }
    drawMini();
  }

  function box(n) {
    const w = (n.el && n.el.offsetWidth) || NODE_W, hh = (n.el && n.el.offsetHeight) || NODE_H;
    return { x: n.x, y: n.y, w, h: hh, cx: n.x + w / 2, cy: n.y + hh / 2 };
  }

  // ---------- edge geometry (shared by the editor and OrkGraphMap) ----------
  // a path between two boxes: leaves A's side facing B, enters B's facing side; `off` bends it sideways
  function blockedIn(A, B, boxes) {       // another box sits on the straight line between two boxes of one row
    if (Math.abs(A.cy - B.cy) > Math.min(A.h, B.h) * 0.6) return false;
    const x0 = Math.min(A.x + A.w, B.x + B.w), x1 = Math.max(A.x, B.x), y = (A.cy + B.cy) / 2;
    for (const C of boxes) {
      if ((C.x === A.x && C.y === A.y) || (C.x === B.x && C.y === B.y)) continue;
      if (C.x + C.w > Math.min(x0, x1) && C.x < Math.max(x0, x1) && C.y < y + 10 && C.y + C.h > y - 10) return true;
    }
    return false;
  }
  // which sides a link uses: {horiz, s} (s: +1 = B is right of / below A)
  function sides(A, B) {
    const dx = B.cx - A.cx, dy = B.cy - A.cy;
    const horiz = Math.abs(dx) / ((A.w + B.w) / 2) > Math.abs(dy) / ((A.h + B.h) / 2);
    return { horiz, s: Math.sign(horiz ? dx : dy) || 1 };
  }
  // oa / ob: shift of each end along its side (several links on one side fan out instead of stacking)
  function pathIn(A, B, boxes, off, oa = 0, ob = 0) {
    if (blockedIn(A, B, boxes)) {         // round underneath: bottom side to bottom side
      const dip = 56 + Math.abs(B.cx - A.cx) * 0.12 + (off || 0);
      const y1 = A.y + A.h, y2 = B.y + B.h;
      return `M${A.cx + oa},${y1} C${A.cx + oa},${y1 + dip} ${B.cx + ob},${y2 + dip} ${B.cx + ob},${y2}`;
    }
    const { horiz } = sides(A, B);
    const dx = B.cx - A.cx, dy = B.cy - A.cy;
    let p1, p2, d1, d2;
    if (horiz) {
      const s = Math.sign(dx) || 1;
      p1 = [s > 0 ? A.x + A.w : A.x, A.cy]; p2 = [s > 0 ? B.x : B.x + B.w, B.cy]; d1 = [s, 0]; d2 = [-s, 0];
    } else {
      const s = Math.sign(dy) || 1;
      p1 = [A.cx, s > 0 ? A.y + A.h : A.y]; p2 = [B.cx, s > 0 ? B.y : B.y + B.h]; d1 = [0, s]; d2 = [0, -s];
    }
    oa += off || 0; ob += off || 0;
    if (oa || ob) {
      if (horiz) { p1 = [p1[0], p1[1] + oa]; p2 = [p2[0], p2[1] + ob]; }
      else { p1 = [p1[0] + oa, p1[1]]; p2 = [p2[0] + ob, p2[1]]; }
    }
    const dist = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
    const c = Math.max(36, Math.min(220, dist * 0.42));
    return `M${p1[0]},${p1[1]} C${p1[0] + d1[0] * c},${p1[1] + d1[1] * c} ${p2[0] + d2[0] * c},${p2[1] + d2[1] * c} ${p2[0]},${p2[1]}`;
  }
  // the path of every link ([{l, d}]): ends that share a side fan out, ordered by where the other end is
  function edgeLayout(links, boxOf, boxes) {      // boxes: every node's box (a link going round one)
    const byId = new Map();
    const bx = (id) => { if (!byId.has(id)) { const b = boxOf(id); byId.set(id, b); } return byId.get(id); };
    const ends = new Map(), shift = new Map(), out = [];
    for (const l of links) {
      const bA = bx(l.a), bB = bx(l.b);
      if (!bA || !bB || blockedIn(bA, bB, boxes)) continue;
      const { horiz, s } = sides(bA, bB);
      const sa = horiz ? (s > 0 ? "r" : "l") : (s > 0 ? "b" : "t"), sb = { r: "l", l: "r", b: "t", t: "b" }[sa];
      for (const [id, side, other, me, end] of [[l.a, sa, bB, bA, "a"], [l.b, sb, bA, bB, "b"]]) {
        const k = id + ":" + side;
        if (!ends.has(k)) ends.set(k, []);
        ends.get(k).push({ id: l.id + end, key: side === "t" || side === "b" ? other.cx : other.cy, len: side === "t" || side === "b" ? me.w : me.h });
      }
    }
    for (const list of ends.values()) {
      if (list.length < 2) continue;
      list.sort((x, y) => x.key - y.key);
      const gap = Math.min(30, list[0].len / (list.length + 1));
      list.forEach((e, i) => shift.set(e.id, (i - (list.length - 1) / 2) * gap));
    }
    for (const l of links) {
      const A = bx(l.a), B = bx(l.b);
      if (!A || !B) continue;
      const twin = links.some((o) => o !== l && o.a === l.b && o.b === l.a);
      out.push({ l, d: pathIn(A, B, boxes, twin ? (l.a < l.b ? -14 : 14) : 0, shift.get(l.id + "a") || 0, shift.get(l.id + "b") || 0) });
    }
    return out;
  }
  const allBoxes = () => [...S.nodes.values()].map(box);
  const pathBetween = (A, B, off, oa, ob) => pathIn(A, B, allBoxes(), off, oa, ob);

  // Trains: small dots running along a link for as long as something is under way on it.
  // want: Map key -> {link (id), rev (runs b -> a), ph: "send"|"work", color}. findPath(id) -> <path>.
  function makeTrains(layer, findPath) {
    const trains = new Map();
    let raf = null, dead = false;
    function step(now) {
      raf = null;
      if (dead || !trains.size) return;
      for (const t of trains.values()) {
        if (!t.path || !t.path.isConnected) {
          t.path = findPath(t.link);
          if (!t.path) { t.g.style.display = "none"; continue; }
          t.g.style.display = "";
        }
        const len = t.path.getTotalLength();
        const speed = t.ph === "send" ? 90 : 45;                 // px per second
        const spacing = t.ph === "send" ? 15 : 22;
        const run = len + spacing * t.dots.length;
        const head = ((now - t.t0) / 1000 * speed) % run;
        t.dots.forEach((c, i) => {
          const at = head - i * spacing;
          if (at < 0 || at > len) { c.setAttribute("opacity", "0"); return; }
          const p = t.path.getPointAtLength(t.rev ? len - at : at);
          c.setAttribute("cx", p.x); c.setAttribute("cy", p.y);
          c.setAttribute("opacity", String((1 - i / t.dots.length) * Math.min(1, at / 20, (len - at) / 20)));
        });
      }
      raf = requestAnimationFrame(step);
    }
    return {
      sync(want) {
        if (dead) return;
        for (const [k, t] of trains) if (!want.has(k) && !t.dying) {
          t.dying = true; t.g.style.opacity = "0"; setTimeout(() => { t.g.remove(); if (trains.get(k) === t) trains.delete(k); }, 600);
        }
        for (const [k, w] of want) {
          const t = trains.get(k);
          if (t && !t.dying) continue;
          if (t) { t.g.remove(); trains.delete(k); }
          const g = svgEl("g", { class: `ge-train ph-${w.ph}`, filter: w.filter || "url(#ge-glow)" });
          const n = w.ph === "send" ? 6 : 5;
          const dots = Array.from({ length: n }, () => svgEl("circle", { r: w.ph === "send" ? 3.6 : 3.1, fill: w.color }));
          dots.forEach((c) => g.append(c));
          layer.append(g);
          requestAnimationFrame(() => { g.style.opacity = w.ph === "send" ? "1" : ".8"; });
          trains.set(k, { ...w, g, dots, t0: performance.now() });
        }
        if (trains.size && !raf) raf = requestAnimationFrame(step);
      },
      clear() { for (const t of trains.values()) t.g.remove(); trains.clear(); if (raf) cancelAnimationFrame(raf); raf = null; },
      destroy() { this.clear(); dead = true; },
    };
  }

  function renderEdges() {
    const g = S.dom.edges;
    g.replaceChildren();
    const selNode = S.sel && S.sel.type === "node" ? S.sel.id : null;
    const waiting = {};
    for (const m of S.msgs.values()) {
      if (m.state !== "queued" && m.state !== "pending_approval" && m.state !== "delivering") continue;
      const l = linkBetween(mSrc(m), mDst(m));
      if (l) waiting[l.id] = (waiting[l.id] || 0) + 1;
    }
    for (const { l, d } of edgeLayout(S.links, (slug) => { const n = S.nodes.get(slug); return n ? box(n) : null; }, allBoxes())) {
      const kind = edgeKind(l);
      const sel = S.sel && S.sel.type === "link" && String(S.sel.id) === String(l.id);
      const grp = svgEl("g", { class: "ge-edge-g" + (sel ? " selected" : ""), "data-link": l.id });
      const dim = selNode && l.a !== selNode && l.b !== selNode;
      grp.append(
        svgEl("path", { d, class: `ge-edge-glow ${kind}` }),
        svgEl("path", Object.assign({ d, class: `ge-edge ${kind}` + (dim ? " dim" : ""), "marker-end": `url(#ge-arr-${kind})` },
          kind === "peer" ? { "marker-start": `url(#ge-arr-peer)` } : {})),
        svgEl("path", { d, class: "ge-edge-hit" }));
      if (kind === "calls") { const t = svgEl("title", {}); t.textContent = callsText(l); grp.append(t); }
      const n = waiting[l.id];
      if (n) {
        const p = grp.children[1];
        g.append(grp);
        const mid = p.getPointAtLength(p.getTotalLength() / 2);
        const b = svgEl("g", { class: "ge-edge-badge", transform: `translate(${mid.x},${mid.y})` });
        const txt = svgEl("text", { "text-anchor": "middle", y: "4" }); txt.textContent = n;
        b.append(svgEl("rect", { x: -11, y: -9, width: 22, height: 18, rx: 9 }), txt);
        g.append(b);
        grp.querySelector(".ge-edge-hit").addEventListener("pointerdown", (e) => onEdgeDown(e, l));
        continue;
      }
      grp.querySelector(".ge-edge-hit").addEventListener("pointerdown", (e) => onEdgeDown(e, l));
      g.append(grp);
    }
    drawMini();
  }

  // ---------- pulses (a message travelling along a link) ----------
  function pulse(src, dst, kind) {
    if (!S.open) return;
    const color = cssVar(KIND_COLOR[kind] || "--ge-task");
    const target = S.nodes.get(dst);
    const l = linkBetween(src, dst);
    const find = () => l && S.dom.edges.querySelector(`.ge-edge-g[data-link="${CSS.escape(String(l.id))}"] .ge-edge`);
    let grp = find();
    if (!grp) { ripple(target, color); return; }
    let len = grp.getTotalLength();
    const rev = l.a !== src;
    const g = svgEl("g", { class: "ge-pulse", filter: "url(#ge-glow)" });
    const dots = [5.5, 4, 3, 2.2].map((r, i) => svgEl("circle", { r, fill: color, opacity: String(1 - i * 0.22) }));
    dots.forEach((c) => g.append(c));
    S.dom.pulses.append(g);
    const t0 = performance.now(), dur = Math.max(1500, Math.min(2600, len * 4.5));
    const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);
    (function step(now) {
      const t = Math.min(1, (now - t0) / dur);
      if (!grp.isConnected) { grp = find(); if (!grp) { g.remove(); return; } len = grp.getTotalLength(); }   // edges were redrawn
      dots.forEach((c, i) => {
        const tt = Math.max(0, ease(t) - i * 0.035);
        const p = grp.getPointAtLength((rev ? 1 - tt : tt) * len);
        c.setAttribute("cx", p.x); c.setAttribute("cy", p.y);
      });
      if (t < 1) requestAnimationFrame(step);
      else { g.remove(); ripple(target, color); }
    })(t0);
  }
  // Trains: small dots running along a link for as long as something is under way on it:
  //  - "send": a message queued or being typed into the target chat (towards the target);
  //  - "work": a task delivered and waiting for its answer (dimmer, report colour, back
  //    towards the sender). When the message lands, the train fades and the sphere plays.
  function wantedTrains() {
    const want = new Map(), st = settings();
    for (const m of S.msgs.values()) {
      const src = mSrc(m), dst = mDst(m);
      const l = linkBetween(src, dst);
      if (!l || l.kind === "peer" || isCallLink(l)) continue;     // peer and "can call the model" links are never animated
      let ph = null;
      if (m.state === "delivering" || (m.state === "queued" && st.enabled && !st.paused)) ph = "send";
      else if (m.state === "delivered" && m.kind === "task" && m.expect_reply) ph = "work";
      if (!ph) continue;
      const from = ph === "send" ? src : dst, kind = ph === "send" ? mKind(m) : "report";
      want.set(`${l.id}|${from}|${ph}`, { l, from, ph, kind });
    }
    return want;
  }
  function syncTrains() {
    if (!S.open || !S.dom.pulses) return;
    if (!S.trainsCtl) S.trainsCtl = makeTrains(S.dom.pulses, (id) => S.dom.edges.querySelector(`.ge-edge-g[data-link="${CSS.escape(String(id))}"] .ge-edge`));
    const want = new Map();
    for (const [k, w] of wantedTrains()) want.set(k, { link: w.l.id, rev: w.l.a !== w.from, ph: w.ph, color: cssVar(KIND_COLOR[w.kind] || "--ge-task") });
    S.trainsCtl.sync(want);
  }

  function ripple(n, color) {
    if (!n || !n.el) return;
    n.el.style.setProperty("--pulse", color);
    n.el.classList.remove("ripple"); void n.el.offsetWidth; n.el.classList.add("ripple");
    setTimeout(() => n.el && n.el.classList.remove("ripple"), 1100);
  }

  // ---------- view: pan / zoom ----------
  function applyView() {
    const { x, y, k } = S.view;
    S.dom.vp.setAttribute("transform", `translate(${x},${y}) scale(${k})`);
    S.dom.nodes.style.transform = `translate(${x}px,${y}px) scale(${k})`;
    S.dom.canvas.style.backgroundSize = `${24 * k}px ${24 * k}px`;
    S.dom.canvas.style.backgroundPosition = `${x}px ${y}px`;
    S.dom.zpct.textContent = Math.round(k * 100) + "%";
    positionPop();
    drawMini();
  }
  const clampK = (k) => Math.max(0.25, Math.min(2.2, k));
  function zoomAt(sx, sy, k2) {
    k2 = clampK(k2);
    const { x, y, k } = S.view;
    S.view = { x: sx - (sx - x) * (k2 / k), y: sy - (sy - y) * (k2 / k), k: k2 };
    applyView(); scheduleViewSave();
  }
  function zoomBy(f) {
    const r = S.dom.canvas.getBoundingClientRect();
    animateView(() => {
      const k2 = clampK(S.view.k * f), sx = r.width / 2, sy = r.height / 2;
      return { x: sx - (sx - S.view.x) * (k2 / S.view.k), y: sy - (sy - S.view.y) * (k2 / S.view.k), k: k2 };
    });
  }
  function animateView(targetFn, ms = 380) {
    const from = { ...S.view }, to = targetFn(), t0 = performance.now();
    const ease = (t) => 1 - Math.pow(1 - t, 3);
    (function step(now) {
      const t = Math.min(1, (now - t0) / ms), e = ease(t);
      S.view = { x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e, k: from.k + (to.k - from.k) * e };
      applyView();
      if (t < 1) requestAnimationFrame(step); else scheduleViewSave();
    })(t0);
  }
  function fit(anim) {
    if (!S.nodes.size) { S.view = { x: 0, y: 0, k: 1 }; applyView(); return; }
    const r = S.dom.canvas.getBoundingClientRect();
    if (!r.width || !r.height) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of S.nodes.values()) { const b = box(n); x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y - 16); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h); }
    const pad = 70, bw = x1 - x0, bh = y1 - y0;
    const k = clampK(Math.min((r.width - pad * 2) / bw, (r.height - pad * 2) / bh, 1.15));
    const target = { k, x: r.width / 2 - (x0 + bw / 2) * k, y: r.height / 2 - (y0 + bh / 2) * k };
    if (anim) animateView(() => target); else { S.view = target; applyView(); }
  }
  const toWorld = (sx, sy) => ({ x: (sx - S.view.x) / S.view.k, y: (sy - S.view.y) / S.view.k });

  function bindCanvas() {
    const cv = S.dom.canvas;
    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = cv.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
      if (!e.ctrlKey && e.deltaMode === 0 && Math.abs(e.deltaX) > Math.abs(e.deltaY) * 0.6) {   // trackpad pan
        S.view.x -= e.deltaX; S.view.y -= e.deltaY; applyView(); scheduleViewSave(); return;
      }
      if (e.shiftKey) { S.view.x -= e.deltaY; applyView(); scheduleViewSave(); return; }
      const f = Math.exp(-e.deltaY * (e.ctrlKey ? 0.012 : 0.0016) * (e.deltaMode === 1 ? 16 : 1));
      zoomAt(sx, sy, S.view.k * f);
      hidePop();
      if (S.menu && !S.menu.keepOnZoom) closeMenu();
    }, { passive: false });
    cv.addEventListener("contextmenu", (e) => {
      if (e.target.closest(".ge-zoom, .ge-mini, .ge-pop, .ge-cta, .ge-menu, .ge-radial")) return;
      e.preventDefault();
      if (Date.now() - (S.lpAt || 0) < 900) return;      // a long-press already opened it
      contextMenu(e.clientX, e.clientY, e.target);
    });
    // touch: a long-press opens the same menu (iOS has no contextmenu event)
    cv.addEventListener("pointerdown", (e) => {
      clearTimeout(S.lpT);
      if (e.pointerType !== "touch") return;
      const x = e.clientX, y = e.clientY, t = e.target;
      S.lpStart = { x, y };
      S.lpT = setTimeout(() => {
        if (S.pointers.size > 1 || S.linking) return;
        S.lpAt = Date.now(); S.pan = null; cv.classList.remove("panning");
        contextMenu(x, y, t);
      }, 600);
    }, true);
    const lpCancel = (e) => { if (S.lpStart && (e.type !== "pointermove" || Math.hypot(e.clientX - S.lpStart.x, e.clientY - S.lpStart.y) > 10)) { clearTimeout(S.lpT); S.lpStart = null; } };
    cv.addEventListener("pointermove", lpCancel, true);
    cv.addEventListener("pointerup", lpCancel, true);
    cv.addEventListener("pointercancel", lpCancel, true);

    cv.addEventListener("pointerdown", (e) => {
      S.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (S.pointers.size === 2) {      // pinch
        const [a, b] = [...S.pointers.values()];
        S.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: S.view.k };
        S.pan = null;
        return;
      }
      const onBg = e.target === cv || e.target === S.dom.svg || e.target === S.dom.nodes || e.target.closest(".ge-vp") && !e.target.closest(".ge-edge-g");
      if (!(onBg || S.space || e.button === 1)) return;
      if (e.button !== 0 && e.button !== 1) return;
      e.preventDefault();
      cv.setPointerCapture(e.pointerId);
      S.pan = { sx: e.clientX, sy: e.clientY, x: S.view.x, y: S.view.y, moved: false };
      cv.classList.add("panning");
    });
    cv.addEventListener("pointermove", (e) => {
      if (S.pointers.has(e.pointerId)) S.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (S.pinch && S.pointers.size === 2) {
        const [a, b] = [...S.pointers.values()];
        const r = cv.getBoundingClientRect();
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        zoomAt((a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top, S.pinch.k * (d / S.pinch.d));
        return;
      }
      if (S.linking) { linkMove(e); return; }
      if (!S.pan) return;
      const dx = e.clientX - S.pan.sx, dy = e.clientY - S.pan.sy;
      if (Math.abs(dx) + Math.abs(dy) > 3) { S.pan.moved = true; hidePop(); }
      S.view.x = S.pan.x + dx; S.view.y = S.pan.y + dy;
      applyView();
    });
    const end = (e) => {
      S.pointers.delete(e.pointerId);
      if (S.pointers.size < 2) S.pinch = null;
      if (S.linking) { linkEnd(e); return; }
      if (!S.pan) return;
      const moved = S.pan.moved;
      S.pan = null;
      cv.classList.remove("panning");
      if (moved) scheduleViewSave(); else select(null);
    };
    cv.addEventListener("pointerup", end);
    cv.addEventListener("pointercancel", end);
  }

  // ---------- node interactions ----------
  function bindNode(n) {
    const el = n.el;
    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || S.space) return;
      const port = e.target.closest(".ge-port");
      e.stopPropagation();
      if (port) { linkStart(e, n, port.dataset.port); return; }
      el.setPointerCapture(e.pointerId);
      const start = { sx: e.clientX, sy: e.clientY, x: n.x, y: n.y, moved: false };
      const move = (ev) => {
        const dx = (ev.clientX - start.sx) / S.view.k, dy = (ev.clientY - start.sy) / S.view.k;
        if (!start.moved && Math.abs(dx) + Math.abs(dy) < 3 / S.view.k) return;
        if (!start.moved) { start.moved = true; el.classList.add("dragging"); hidePop(); }
        n.x = Math.round(start.x + dx); n.y = Math.round(start.y + dy);
        el.style.left = n.x + "px"; el.style.top = n.y + "px";
        renderEdges();
      };
      const up = () => {
        el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up);
        el.classList.remove("dragging");
        if (start.moved) scheduleLayoutSave();
        else select({ type: "node", id: n.d.slug });
      };
      el.addEventListener("pointermove", move); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
    });
  }

  function portPoint(n, p) {
    const b = box(n);
    return { t: [b.cx, b.y], b: [b.cx, b.y + b.h], l: [b.x, b.cy], r: [b.x + b.w, b.cy] }[p] || [b.cx, b.cy];
  }
  function linkStart(e, n, port) {
    e.preventDefault();
    S.linking = { from: n, port, target: null };
    S.dom.canvas.setPointerCapture(e.pointerId);
    S.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    S.dom.canvas.classList.add("linking");
    S.dom.draft.style.display = "";
    hidePop();
    linkMove(e);
  }
  function linkMove(e) {
    const L = S.linking, r = S.dom.canvas.getBoundingClientRect();
    const w = toWorld(e.clientX - r.left, e.clientY - r.top);
    const [x1, y1] = portPoint(L.from, L.port);
    const under = document.elementFromPoint(e.clientX, e.clientY);
    const tEl = under && under.closest(".ge-node");
    const t = tEl && S.nodes.get(tEl.dataset.slug);
    const target = t && t !== L.from ? t : null;
    if (L.target !== target) { L.target && L.target.el.classList.remove("target"); target && target.el.classList.add("target"); L.target = target; }
    let d;
    if (target) d = pathBetween(box(L.from), box(target), 0);
    else {
      const dx = w.x - x1, dy = w.y - y1, c = Math.max(30, Math.hypot(dx, dy) * 0.4);
      const dir = { t: [0, -1], b: [0, 1], l: [-1, 0], r: [1, 0] }[L.port];
      d = `M${x1},${y1} C${x1 + dir[0] * c},${y1 + dir[1] * c} ${w.x},${w.y} ${w.x},${w.y}`;
    }
    S.dom.draft.setAttribute("d", d);
    S.dom.draft.classList.toggle("ok", !!target);
  }
  async function linkEnd(e) {
    const L = S.linking;
    S.linking = null;
    S.dom.canvas.classList.remove("linking");
    if (L && !L.target && e && e.type === "pointerup") {
      // dropped on empty canvas, away from the node: ask what to create there (linked to the source)
      const r = S.dom.canvas.getBoundingClientRect(), w = toWorld(e.clientX - r.left, e.clientY - r.top);
      const [x1, y1] = portPoint(L.from, L.port);
      if (Math.hypot(w.x - x1, w.y - y1) * S.view.k > 36 && !boxHit(w)) { radialMenu(e.clientX, e.clientY, L.from.d.slug, w); return; }
    }
    S.dom.draft.style.display = "none";
    if (!L || !L.target) return;
    L.target.el.classList.remove("target");
    let a = L.from.d.slug, b = L.target.d.slug;
    if (linkBetween(a, b)) { toast("These two are already linked", "err"); return; }
    let kind = L.from.d.role === "master" ? "command" : "peer";     // the backend enforces the same rules
    if (isPool(a) || isPool(b)) {          // a pool seat is a leaf: it only takes tasks (worker) or prompts (compute) from a project
      if (isPool(a) && isPool(b)) { toast("Two pool seats cannot be linked: link each one to a project", "err"); return; }
      if (isPool(a)) [a, b] = [b, a];
      kind = "command";
    }
    const calls = isCompute(b);
    try {
      const d = await api("POST", `${API(S.gid)}/links`, { a, b, kind });
      const link = d.link || d;
      if (link && link.id != null) S.links.push({ id: link.id, a: link.a || a, b: link.b || b, kind: link.kind || kind });
      renderEdges();
      toast(calls ? `${nodeName(a)} can now call ${nodeName(b)}'s model (team.py ask)`
        : kind === "command" ? `${nodeName(a)} can now send tasks to ${nodeName(b)}` : `${nodeName(a)} and ${nodeName(b)} can now message each other`, "ok");
      if (link && link.id != null) select({ type: "link", id: link.id });
      loadTeam(false);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  function onEdgeDown(e, l) {
    if (e.button !== 0) return;
    e.stopPropagation();
    select({ type: "link", id: l.id }, e);
  }

  // ---------- selection & popover ----------
  // One click = select: the Inspector shows the selection (the panel opens if it is a closed drawer) and replaces
  // whatever it showed before. A project of mine also opens (and expands) its pane below the graph; selecting a node
  // that has no pane (a pool seat) closes the previous project's pane. A link or the background leave the pane alone.
  function select(sel, ev) {
    flushFields();            // what was typed in the Inspector is saved before it is rebuilt
    S.sel = sel;
    for (const n of S.nodes.values()) n.el && n.el.classList.toggle("selected", !!(sel && sel.type === "node" && sel.id === n.d.slug));
    renderEdges();
    if (sel && sel.type === "link") showPop(sel.id, ev); else hidePop();
    if (sel) S.dom.panel.classList.add("open");
    if (sel && sel.type === "node") {
      if (paneEligible(sel.id)) { if (paneMem().c) paneSave({ c: false }); openPane(sel.id, true); }
      else closePane();
    }
    if (sel && sel.type === "node") setTab("inspector");
    else renderPanel(["inspector"]);
    drawMini();
    syncHash(sel && sel.type === "node" ? sel.id : null);
  }

  // ---------- focus (C1) and the hash ----------
  function applyFocus(focus) {
    if (S.part) { focusSeat(focus); return; }
    const n = S.nodes.get(focus);
    if (!n) { toast(`"${focus}" is not in this graph`, "err"); syncHash(null); return; }
    select({ type: "node", id: focus });          // the Inspector, and the project pane if it is one
    S.dom.panel.classList.add("open");             // narrow screens: the panel is a drawer
    requestAnimationFrame(() => requestAnimationFrame(() => { if (S.open && S.nodes.get(focus) === n) showNode(n); }));   // once the pane took its room
  }
  // the editor's own selection in the address bar (#/g/<gid>/graph[/<focus>]): replaceState, never a re-route
  function syncHash(focus) {
    if (!S.open || S.gid == null) return;
    const base = `#/g/${S.gid}/graph`, cur = location.hash;
    if (cur !== base && !cur.startsWith(base + "/")) return;
    const want = focus ? `${base}/${encodeURIComponent(focus)}` : base;
    if (cur !== want) try { history.replaceState(history.state, "", want); } catch (e) {}
  }

  // ---------- project pane: the Battlestation page of the selected project / your seat, below the graph (C2) ----------
  // Collapsed or closed = no iframe in the DOM (re-created on expand). Height (a fraction of the column) and the
  // collapsed state are remembered in localStorage.
  const PANE_KEY = "ork.graph.pane";
  const liveUrl = (slug) => `${location.pathname}#/live/${encodeURIComponent(slug)}`;
  function paneMem() {
    try { const v = JSON.parse(localStorage.getItem(PANE_KEY) || "{}") || {}; return { f: +v.f > 0 && +v.f < 1 ? +v.f : 0.45, c: !!v.c }; }
    catch (e) { return { f: 0.45, c: false }; }
  }
  function paneSave(patch) { try { localStorage.setItem(PANE_KEY, JSON.stringify({ ...paneMem(), ...patch })); } catch (e) {} }
  const partSeat = (slug) => ((S.partData && S.partData.seats) || []).find((x) => x.slug && x.slug === slug) || null;
  // a project of mine (a local project node of my graph, also one on a remote host: its page works the same),
  // or my own seat in a pool I joined; not a pool seat of my pool (another person's Ork fills it)
  function paneEligible(slug) {
    if (S.part) return !!partSeat(slug);
    const n = S.nodes.get(slug);
    return !!n && !isPool(slug) && !n.d.pool;
  }
  function paneInfo(slug) {
    if (S.part) { const x = partSeat(slug) || {}; return { name: x.node_name || slug, sub: `your ${x.kind === "compute" ? "compute" : "worker"} seat`, seat: true, compute: x.kind === "compute" }; }
    const d = (S.nodes.get(slug) || {}).d || {};
    return { name: d.name || slug, sub: d.remote ? `on ${d.host || "a remote host"}` : (d.harness_label || "project"), icon: harnessIcon(d) };
  }
  function openPane(slug, quiet) {
    const same = S.pane && S.pane.slug === slug;
    S.pane = { slug };
    paneRender();
    if (!quiet && !same) renderPanel(["inspector"]);
  }
  function closePane() {
    if (!S.pane) return;
    S.pane = null;
    paneRender();
    if (S.open) { renderPanel(["inspector"]); if (S.part && S.partData) renderParticipantPanel(S.partData); }
  }
  function paneSize(f) {
    const H = S.dom.col.clientHeight;
    if (!H) return f;
    const px = Math.max(140, Math.min(H - 140, f * H));
    S.dom.proj.style.height = Math.round(px) + "px";
    return px / H;
  }
  function paneRender() {
    const P = S.dom.proj;
    if (!P) return;
    const body = S.dom.projBody;
    if (!S.pane) { body.replaceChildren(); P.hidden = true; S.dom.split.hidden = true; P.style.height = ""; return; }
    const mem = paneMem(), slug = S.pane.slug, info = paneInfo(slug);
    P.hidden = false;
    P.classList.toggle("collapsed", mem.c);
    S.dom.split.hidden = mem.c;
    S.dom.projName.textContent = info.name; S.dom.projName.title = info.name;
    S.dom.projSub.textContent = info.sub;
    const ic = info.icon ? `<img src="${harnessSrc(info.icon)}" alt="">` : (info.seat ? (info.compute ? I.cpu : I.bot) : I.worker);
    if (S.dom.projIcon.dataset.v !== ic) { S.dom.projIcon.dataset.v = ic; S.dom.projIcon.innerHTML = ic; }
    S.dom.projIcon.classList.toggle("seat", !!info.seat);
    S.dom.projIcon.classList.toggle("compute", !!info.compute);
    S.dom.projTog.title = mem.c ? "Expand" : "Collapse";
    S.dom.projTog.setAttribute("aria-expanded", String(!mem.c));
    if (mem.c) { body.replaceChildren(); P.style.height = ""; return; }
    paneSize(mem.f);
    const cur = body.querySelector("iframe");
    if (!cur || cur.dataset.slug !== slug) {
      // the Files view: the chat starts only when asked (its Chat button), not on every selection
      body.replaceChildren(h("iframe", { src: liveUrl(slug) + "/files", title: `${info.name}: project page`, "data-slug": slug, allow: "clipboard-read; clipboard-write" }));
    }
  }
  function bindPane() {
    const q = (x) => S.dom.root.querySelector(x);
    Object.assign(S.dom, { col: q(".ge-col"), split: q(".ge-split"), proj: q(".ge-proj"), projBody: q(".ge-proj-body"), projName: q(".ge-proj-name"),
      projSub: q(".ge-proj-sub"), projIcon: q(".ge-proj-i"), projTog: q(".ge-proj-tog") });
    const toggle = () => { paneSave({ c: !paneMem().c }); paneRender(); };
    S.dom.projTog.addEventListener("click", toggle);
    q(".ge-proj-ext").addEventListener("click", () => { if (S.pane) openChat(S.pane.slug); });
    q(".ge-proj-x").addEventListener("click", () => closePane());
    const sp = S.dom.split;
    sp.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      sp.setPointerCapture(e.pointerId);
      S.dom.col.classList.add("resizing");
      let f = paneMem().f;
      const move = (ev) => { const r = S.dom.col.getBoundingClientRect(); f = paneSize((r.bottom - ev.clientY) / r.height); };
      const up = () => {
        sp.removeEventListener("pointermove", move); sp.removeEventListener("pointerup", up); sp.removeEventListener("pointercancel", up);
        S.dom.col.classList.remove("resizing");
        paneSave({ f });
      };
      sp.addEventListener("pointermove", move); sp.addEventListener("pointerup", up); sp.addEventListener("pointercancel", up);
    });
    sp.addEventListener("keydown", (e) => {
      const d = { ArrowUp: 0.05, ArrowDown: -0.05 }[e.key];
      if (!d) return;
      e.preventDefault(); e.stopPropagation();
      paneSave({ f: paneSize(paneMem().f + d) });
    });
    // the graph keeps working while the split moves: minimap, popover (the read-only map re-fits by itself)
    // and what was in the middle of the canvas stays there
    let last = null;
    if (window.ResizeObserver) new ResizeObserver(() => {
      const w = S.dom.canvas.clientWidth, hh = S.dom.canvas.clientHeight;
      if (S.open && last && last.w && last.h && w && hh && (w !== last.w || hh !== last.h)) {
        S.view.x += (w - last.w) / 2; S.view.y += (hh - last.h) / 2; applyView();
      } else if (S.open) { drawMini(); positionPop(); }
      last = { w, h: hh };
    }).observe(S.dom.canvas);
    window.addEventListener("resize", () => { if (S.open && S.pane && !paneMem().c) paneSize(paneMem().f); });
  }

  // ---------- Inspector: Project settings (C3: window.OrkProjectSettings, from index.html) ----------
  // One mounted component, kept across the Inspector's re-renders (a half-typed field or the run-as-root
  // password step survive the polls); destroyed when another node is inspected or the editor closes.
  // Without the component: a link to the project's Settings page.
  function psDestroy() {
    if (!S.ps) return;
    try { if (S.ps.handle && typeof S.ps.handle.destroy === "function") S.ps.handle.destroy(); } catch (e) {}
    S.ps = null;
  }
  function psFor(slug) {
    if (S.ps && S.ps.slug === slug) return S.ps;
    psDestroy();
    S.ps = { slug, el: h("div", { class: "ge-psettings" }), handle: null, fallback: false, failed: false };
    return S.ps;
  }
  function psMount(ps) {
    const C = window.OrkProjectSettings, can = !ps.failed && !!C && typeof C.mount === "function";
    if (ps.handle && (!ps.fallback || !can)) return;           // mounted (the fallback: until the component shows up)
    ps.handle = null; ps.el.replaceChildren();
    if (can) {
      try {
        ps.handle = C.mount(ps.el, ps.slug, { compact: true, onDeleted: () => psDeleted(ps.slug) }) || {};
        ps.fallback = false;
        return;
      } catch (e) { ps.failed = true; ps.el.replaceChildren(); console.error("OrkProjectSettings.mount", e); }
    }
    ps.fallback = true; ps.handle = {};
    ps.el.append(h("div", { class: "ge-note" }, "Name, description, harness, run as root, archive and delete are on the project's Settings page."),
      h("div", { class: "ge-acts" }, h("a", { class: "ge-btn sm", href: `#/p/${encodeURIComponent(ps.slug)}/settings`, html: `${I.gear} Open settings` })));
  }
  function psDeleted(slug) {
    psDestroy();
    if (S.pane && S.pane.slug === slug) closePane();
    if (S.sel && S.sel.type === "node" && S.sel.id === slug) select(null);
    if (S.open) loadTeam(false);
  }
  function psOpen(v) {
    if (v === undefined) { try { return localStorage.getItem("ork.graph.psettings") === "1"; } catch (e) { return false; } }
    try { localStorage.setItem("ork.graph.psettings", v ? "1" : "0"); } catch (e) {}
  }
  function settingsSec(d) {
    const ps = psFor(d.slug);
    const det = h("details", { class: "ge-sec ge-psec" },
      h("summary", { title: "Name, harness, run as root, archive, delete" }, h("span", { class: "ge-psec-chev", html: I.chev }), h("h4", {}, "Project settings")), ps.el);
    if (psOpen()) { det.open = true; psMount(ps); }
    det.addEventListener("toggle", () => { psOpen(det.open); if (det.open) psMount(ps); });
    return det;
  }
  const isMaster = (slug) => S.nodes.get(slug)?.d.role === "master";
  // a compute seat: projects linked to it may call its model (team.py ask); it takes no messages
  const isCompute = (slug) => isPool(slug) && poolNodeInfo(slug).kind === "compute";
  const isCallLink = (l) => l.kind !== "peer" && isCompute(l.b);
  const edgeKind = (l) => (l.kind === "peer" ? "peer" : isCallLink(l) ? "calls" : "command");
  const callsText = (l) => `${nodeName(l.a)} can call ${nodeName(l.b)}'s model (team.py ask)`;
  function kindChoices(l) {
    if (isCompute(l.a) || isCompute(l.b)) return [["command", "Can call the model", I.cpu]];     // never peer
    if (isPool(l.a) || isPool(l.b)) return poolSettings().allow_peer ? [["command", "Command", I.send], ["peer", "Peer", I.swap]] : [["command", "Command", I.send]];
    if (isMaster(l.a)) return [["command", "Command", I.send]];          // a master only gives tasks
    if (isMaster(l.b)) return [["peer", "Peer", I.swap]];                 // nobody gives tasks to the master
    return [["command", "Command", I.send], ["peer", "Peer", I.swap]];
  }
  const canReverse = (l) => l.kind !== "peer" && !isMaster(l.a) && !isMaster(l.b) && !isPool(l.a) && !isPool(l.b);
  function showPop(id) {
    const l = S.links.find((x) => String(x.id) === String(id));
    if (!l) return hidePop();
    const pop = S.dom.pop;
    const kind = l.kind === "peer" ? "peer" : "command", calls = isCallLink(l);
    pop.replaceChildren(...keep([
      h("div", { class: "ge-pop-t" }, h("b", {}, nodeName(l.a)), kind === "command" ? " → " : " ↔ ", h("b", {}, nodeName(l.b))),
      calls ? h("div", { class: "ge-pop-s" }, callsText(l)) : null,
      kindChoices(l).length > 1 ? segmented(kindChoices(l), kind, (v) => setLinkKind(l, v)) : null,
      h("div", { class: "ge-acts" },
        canReverse(l) ? h("button", { class: "ge-btn sm", title: "The other project sends the tasks", onclick: () => reverseLink(l), html: `${I.swap} Reverse` }) : null,
        h("button", { class: "ge-btn sm danger", onclick: () => deleteLink(l), html: `${I.trash} Delete` }))]));
    pop.dataset.link = l.id;
    pop.hidden = false;
    positionPop();
  }
  function positionPop() {
    const pop = S.dom.pop;
    if (pop.hidden) return;
    const p = S.dom.edges.querySelector(`.ge-edge-g[data-link="${CSS.escape(String(pop.dataset.link))}"] .ge-edge`);
    if (!p) return hidePop();
    const m = p.getPointAtLength(p.getTotalLength() / 2);
    pop.style.left = (S.view.x + m.x * S.view.k) + "px";
    pop.style.top = (S.view.y + m.y * S.view.k) + "px";
  }
  function hidePop() { if (S.dom.pop) S.dom.pop.hidden = true; }

  async function setLinkKind(l, kind) {
    if (l.kind === kind) return;
    try {
      await api("PUT", `${API(S.gid)}/links/${encodeURIComponent(l.id)}`, { kind });
      l.kind = kind; renderEdges(); showPop(l.id); renderPanel(["inspector"]);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }
  async function deleteLink(l) {
    try {
      await api("DELETE", `${API(S.gid)}/links/${encodeURIComponent(l.id)}`);
      S.links = S.links.filter((x) => x !== l);
      if (S.sel && S.sel.type === "link" && String(S.sel.id) === String(l.id)) S.sel = null;
      hidePop(); renderEdges(); renderPanel(["inspector"]);
      toast("Link removed", "ok");
    } catch (e) { toast("Error: " + e.message, "err"); }
  }
  async function reverseLink(l) {
    try {
      await api("DELETE", `${API(S.gid)}/links/${encodeURIComponent(l.id)}`);
      let d;
      try { d = await api("POST", `${API(S.gid)}/links`, { a: l.b, b: l.a, kind: l.kind }); }
      catch (e) { await api("POST", `${API(S.gid)}/links`, { a: l.a, b: l.b, kind: l.kind }).catch(() => {}); throw e; }
      const nl = d.link || d;
      S.links = S.links.filter((x) => x !== l);
      if (nl && nl.id != null) S.links.push({ id: nl.id, a: l.b, b: l.a, kind: l.kind });
      renderEdges();
      if (nl && nl.id != null) select({ type: "link", id: nl.id }); else hidePop();
    } catch (e) { toast("Error: " + e.message, "err"); loadTeam(false); }
  }

  // ---------- layout ----------
  function autoLayout(animate) {
    const nodes = [...S.nodes.values()];
    if (!nodes.length) return;
    const by = (slug) => S.nodes.get(slug);
    const active = nodes.filter((n) => n.d.role !== "off");
    const off = nodes.filter((n) => n.d.role === "off");
    const kids = new Map(), parents = new Map(), peers = new Map();
    for (const n of nodes) { kids.set(n, []); parents.set(n, []); peers.set(n, []); }
    for (const l of S.links) {
      const a = by(l.a), b = by(l.b);
      if (!a || !b) continue;
      if (l.kind === "peer") { peers.get(a).push(b); peers.get(b).push(a); }
      else { kids.get(a).push(b); parents.get(b).push(a); }
    }
    const master = active.find((n) => n.d.role === "master");
    let roots = master ? [master] : active.filter((n) => !parents.get(n).length && (kids.get(n).length || peers.get(n).length));
    if (!roots.length && active.length) roots = [active[0]];
    const depth = new Map();
    const queue = roots.map((r) => (depth.set(r, 0), r));
    while (queue.length) {
      const n = queue.shift(), dd = depth.get(n);
      for (const c of kids.get(n)) if (!depth.has(c) && c.d.role !== "off") { depth.set(c, dd + 1); queue.push(c); }
      for (const p of peers.get(n)) if (!depth.has(p) && p.d.role !== "off") { depth.set(p, dd + (n === master ? 1 : 0)); queue.push(p); }
    }
    const layers = [];
    for (const [n, dd] of depth) (layers[dd] = layers[dd] || []).push(n);
    const loose = active.filter((n) => !depth.has(n));
    const L = layers.filter(Boolean);
    if (loose.length) L.push(loose);
    if (off.length) L.push(off);
    // order each layer by the mean x of its parents (fewer crossings)
    const gapX = NODE_W + 64, gapY = NODE_H + 120;
    const target = new Map();
    L.forEach((layer, i) => {
      if (i > 0) {
        const bx = (n) => {
          const ps = [...parents.get(n), ...peers.get(n)].filter((p) => target.has(p));
          return ps.length ? ps.reduce((s, p) => s + target.get(p).x, 0) / ps.length : Infinity;
        };
        layer.sort((a, b) => bx(a) - bx(b) || (a.d.name || "").localeCompare(b.d.name || ""));
      }
      const inLayer = new Set(layer), done = new Set(), ordered = [];
      const place = (n) => { if (done.has(n)) return; done.add(n); ordered.push(n); peers.get(n).filter((p) => inLayer.has(p)).forEach(place); };
      layer.forEach(place);
      layer.splice(0, layer.length, ...ordered);
      const w = (layer.length - 1) * gapX;
      layer.forEach((n, j) => target.set(n, { x: Math.round(j * gapX - w / 2), y: i * gapY }));
    });
    if (!animate) {
      for (const [n, p] of target) { n.x = p.x; n.y = p.y; }
      renderNodes(); renderEdges();
      return;
    }
    const from = new Map(nodes.map((n) => [n, { x: n.x, y: n.y }]));
    const t0 = performance.now(), ms = 520;
    const ease = (t) => 1 - Math.pow(1 - t, 3);
    hidePop();
    (function step(now) {
      const t = Math.min(1, (now - t0) / ms), e = ease(t);
      for (const [n, p] of target) {
        const f = from.get(n);
        n.x = f.x + (p.x - f.x) * e; n.y = f.y + (p.y - f.y) * e;
        if (n.el) { n.el.style.left = n.x + "px"; n.el.style.top = n.y + "px"; }
      }
      renderEdges();
      if (t < 1) requestAnimationFrame(step);
      else { for (const [n, p] of target) { n.x = p.x; n.y = p.y; } renderNodes(); renderEdges(); fit(true); scheduleLayoutSave(); }
    })(t0);
  }

  // ---------- minimap ----------
  let miniRaf = 0;
  function drawMini() {
    if (miniRaf) return;
    miniRaf = requestAnimationFrame(() => {
      miniRaf = 0;
      const svg = S.dom.mini;
      if (!svg || !S.open) return;
      const nodes = [...S.nodes.values()];
      svg.replaceChildren();
      if (!nodes.length) return;
      const r = S.dom.canvas.getBoundingClientRect();
      const vx0 = -S.view.x / S.view.k, vy0 = -S.view.y / S.view.k, vw = r.width / S.view.k, vh = r.height / S.view.k;
      let x0 = vx0, y0 = vy0, x1 = vx0 + vw, y1 = vy0 + vh;
      for (const n of nodes) { const b = box(n); x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h); }
      const pad = 40; x0 -= pad; y0 -= pad; x1 += pad; y1 += pad;
      const W = 180, H = 120, s = Math.min(W / (x1 - x0), H / (y1 - y0));
      const ox = (W - (x1 - x0) * s) / 2, oy = (H - (y1 - y0) * s) / 2;
      const tx = (x) => ox + (x - x0) * s, ty = (y) => oy + (y - y0) * s;
      S.mini = { x0, y0, s, ox, oy };
      for (const l of S.links) {
        const a = S.nodes.get(l.a), b = S.nodes.get(l.b);
        if (!a || !b) continue;
        const A = box(a), B = box(b);
        svg.append(svgEl("path", { d: `M${tx(A.cx)},${ty(A.cy)} L${tx(B.cx)},${ty(B.cy)}` }));
      }
      for (const n of nodes) {
        const b = box(n);
        const cls = "mn" + (n.d.role === "master" ? " master" : "") + (isPool(n.d.slug) ? " pool" + (isCompute(n.d.slug) ? " compute" : "") : "") + (S.sel && S.sel.type === "node" && S.sel.id === n.d.slug ? " sel" : "");
        svg.append(svgEl("rect", { class: cls, x: tx(b.x), y: ty(b.y), width: Math.max(3, b.w * s), height: Math.max(2, b.h * s), rx: 2 }));
      }
      svg.append(svgEl("rect", { class: "vp", x: tx(vx0), y: ty(vy0), width: vw * s, height: vh * s, rx: 3 }));
    });
  }
  function miniNav(e) {
    e.preventDefault(); e.stopPropagation();
    const svg = S.dom.mini;
    const go = (ev) => {
      if (!S.mini) return;
      const rr = svg.getBoundingClientRect(), r = S.dom.canvas.getBoundingClientRect();
      const wx = S.mini.x0 + (ev.clientX - rr.left - S.mini.ox) / S.mini.s;
      const wy = S.mini.y0 + (ev.clientY - rr.top - S.mini.oy) / S.mini.s;
      S.view.x = r.width / 2 - wx * S.view.k; S.view.y = r.height / 2 - wy * S.view.k;
      applyView();
    };
    go(e);
    svg.setPointerCapture(e.pointerId);
    const mv = (ev) => go(ev);
    const up = () => { svg.removeEventListener("pointermove", mv); svg.removeEventListener("pointerup", up); scheduleViewSave(); };
    svg.addEventListener("pointermove", mv); svg.addEventListener("pointerup", up);
  }

  // ---------- panel ----------
  function setTab(tab) {
    flushFields();
    S.tab = tab;
    S.dom.root.querySelectorAll(".ge-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    S.dom.root.querySelectorAll(".ge-pbody").forEach((b) => { b.hidden = b.dataset.body !== tab; });
    renderPanel([tab], true);
  }
  function renderPanel(which, force) {
    for (const t of which) {
      if (t !== S.tab && !force) continue;
      if (t !== S.tab) continue;
      const body = S.dom.root.querySelector(`.ge-pbody[data-body="${t}"]`);
      if (t === "inspector") renderInspector(body);
      else if (t === "messages") renderMessages(body);
      else if (t === "settings") renderSettings(body);
      else if (t === "requests") renderRequests(body);
      else if (t === "pool") renderPoolTab(body);
    }
  }

  function segmented(opts, value, onPick, extraCls) {
    return h("div", { class: "ge-seg" }, opts.map(([v, label, icon]) =>
      h("button", { class: (v === value ? "on " : "") + (extraCls ? extraCls(v) : ""), type: "button", onclick: () => onPick(v), html: (icon || "") + `<span>${label}</span>` })));
  }

  // keeps what the user is typing across re-renders
  function keepDraft(body) {
    const ta = body.querySelector(".ge-compose textarea");      // the composer (a pool seat's inspector has other textareas)
    return ta ? { slug: ta.dataset.slug, v: ta.value, focus: document.activeElement === ta, s: ta.selectionStart, e: ta.selectionEnd } : null;
  }

  function renderInspector(body) {
    const ae = document.activeElement;
    const typing = ae && body.contains(ae) && (ae.classList.contains("gp-keep") || (ae.closest(".ge-psettings") && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)));
    if (typing && body.dataset.sel === JSON.stringify(S.sel)) { body.dataset.stale = "1"; return; }
    const psSlug = S.sel && S.sel.type === "node" && S.nodes.has(S.sel.id) && paneEligible(S.sel.id) ? S.sel.id : null;
    if (S.ps && S.ps.slug !== psSlug) psDestroy();
    body.dataset.sel = JSON.stringify(S.sel); delete body.dataset.stale;
    const draft = keepDraft(body);
    flushFields(body);
    body.replaceChildren();
    const sel = S.sel;
    if (sel && sel.type === "link") {
      const l = S.links.find((x) => String(x.id) === String(sel.id));
      if (l) { body.append(linkInspector(l)); return; }
    }
    const n = sel && sel.type === "node" ? S.nodes.get(sel.id) : null;
    if (!n) { body.append(overview()); return; }
    if (isPool(n.d.slug)) { poolInspector(body, n, draft); return; }
    const d = n.d, role = d.role || "worker";
    const icon = harnessIcon(d) ? harnessSrc(harnessIcon(d)) : "";
    body.append(h("div", { class: "ge-ins-head" },
      icon ? h("img", { src: icon, alt: "" }) : h("span", { class: "gp-ins-icon proj", html: I.worker }),
      h("div", {}, h("div", { class: "t" }, d.name || d.slug),
        h("div", { class: "s" }, [d.harness_label || d.harness, d.remote ? `on ${d.host || "a remote host"}` : "local", stateOf(d).label].filter(Boolean).join(" · ")))));

    const roleSec = h("div", { class: "ge-sec" }, h("h4", {}, "Role in the graph"),
      segmented([["master", "Master", I.crownS], ["worker", "Worker", I.worker], ["off", "Off", I.off]], role,
        (v) => setRole(d.slug, v), (v) => v === "master" ? "master" : ""));
    const notes = {
      master: "Hands out tasks to the projects it is linked to and collects their reports. One master per workspace.",
      worker: "Receives tasks through its links and reports back.",
      off: "In the workspace but not in the graph: no messages in or out.",
    };
    roleSec.append(h("div", { class: "ge-note" }, notes[role] || ""));
    if (d.chat && d.chat.state === "trust") roleSec.append(trustCallout(d.slug));
    if (d.remote) roleSec.append(h("div", { class: "ge-note" }, `Remote project: it receives messages; its replies come back to Ork by reading its screen (it cannot run team.py on ${d.host || "the host"}).`));
    if (!d.can_receive) roleSec.append(h("div", { class: "ge-note warn" }, "This harness cannot receive graph messages yet."));
    body.append(roleSec);

    body.append(composerSec(d, draft, enabled() && role !== "off" && d.can_receive));
    body.append(h("div", { class: "ge-sec" }, h("div", { class: "ge-acts" },
      S.pane && S.pane.slug === d.slug ? null : h("button", { class: "ge-btn sm", onclick: () => openPane(d.slug), title: "Show its chat and files below the graph", html: `${I.split} Show below` }),
      h("button", { class: "ge-btn sm", onclick: () => openChat(d.slug), html: `${I.ext} Open chat` }),
      h("button", { class: "ge-btn sm", onclick: () => { location.hash = `#/p/${encodeURIComponent(d.slug)}/chat`; }, html: `${I.chat} Open project` }))));
    body.append(linksSec(d), recentSec(d), settingsSec(d));
  }

  function composerSec(d, draft, canSend, title = "Send as you") {
    const ta = h("textarea", { placeholder: canSend ? `Message to ${d.name || d.slug}…` : (!enabled() ? "Enable the graph to send messages" : "This project cannot receive messages"), "data-slug": d.slug });
    if (!canSend) ta.disabled = true;
    const exp = h("input", { type: "checkbox", checked: true });
    const sendBtn = h("button", { class: "ge-btn primary sm", html: `${I.send} Send`, onclick: () => sendUser(d.slug, ta, exp, sendBtn) });
    if (!canSend) sendBtn.disabled = true;
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); sendBtn.click(); } });
    const files = isPool(d.slug) && poolFilesToSeats() ? attachBox(d.slug, canSend) : null;
    const sec = h("div", { class: "ge-sec ge-compose" }, h("h4", {}, title), ta, files ? files.list : null,
      h("div", { class: "row" }, h("label", { class: "ge-check", title: "When it finishes, its answer appears in the Messages tab" }, exp, "Bring the answer back"),
        h("span", { class: "ge-crow" }, files ? files.btn : null, sendBtn)));
    if (draft && draft.slug === d.slug) { ta.value = draft.v; if (draft.focus) { ta.focus(); try { ta.setSelectionRange(draft.s, draft.e); } catch (e) {} } }
    return sec;
  }

  // attachments for a message to a pool seat (only when the pool sends files to seats)
  function poolFilesToSeats() {
    const st = poolSettings();
    return !!(S.pool && st.files_enabled && ["both", "to_seat"].includes(st.files_directions || "both"));
  }
  const fmtSize = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB` : `${(n / 1048576).toFixed(1)} MB`);
  function attachBox(slug, canSend) {
    const files = S.attach.get(slug) || [];
    const input = h("input", { type: "file", multiple: true, style: "display:none" });
    const maxMb = poolSettings().files_max_mb || 10;
    input.addEventListener("change", async () => {
      const cur = S.attach.get(slug) || [];
      for (const f of input.files) {
        if (cur.length >= 10) { toast("At most 10 files per message", "err"); break; }
        const total = cur.reduce((a, x) => a + x.size, 0) + f.size;
        if (total > maxMb * 1048576) { toast(`${f.name}: the files of one message are limited to ${maxMb} MB`, "err"); continue; }
        try {
          const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",", 2)[1] || ""); r.onerror = () => rej(r.error); r.readAsDataURL(f); });
          cur.push({ name: f.name, size: f.size, data_b64: data });
        } catch (e) { toast(`${f.name}: cannot read the file`, "err"); }
      }
      S.attach.set(slug, cur);
      renderPanel(["inspector"]);
    });
    const btn = h("button", { class: "ge-btn sm", type: "button", title: `Attach files for the seat (up to ${maxMb} MB per message; stored on their Ork, never opened)`, html: `${I.file}<span>Attach</span>`,
      onclick: () => input.click() });
    if (!canSend) btn.disabled = true;
    const list = h("div", { class: "ge-attach" + (files.length ? "" : " empty") }, input,
      files.map((f, i) => h("span", { class: "ge-afile", title: f.name }, h("span", { html: I.file }), h("b", {}, f.name), h("i", {}, fmtSize(f.size)),
        h("button", { type: "button", title: "Remove", html: I.x, onclick: () => { files.splice(i, 1); S.attach.set(slug, files); renderPanel(["inspector"]); } }))));
    return { btn, list };
  }
  function fileLinks(m) {
    const fs = Array.isArray(m.files) ? m.files : [];
    if (!fs.length) return null;
    return h("div", { class: "ge-mfiles" }, fs.map((f) => h("a", { class: "ge-afile", href: `${PAPI(S.gid)}/files/${encodeURIComponent(f.file_id)}`, download: f.name || "",
      title: (f.direction === "from_seat" ? "File sent by the seat (from another person's machine: open with care)" : "Attachment sent to the seat") + " · download" },
      h("span", { html: I.file }), h("b", {}, f.name || "file"), f.size != null ? h("i", {}, fmtSize(+f.size)) : null)));
  }

  function linksSec(d) {
    const links = S.links.filter((l) => l.a === d.slug || l.b === d.slug);
    const lsec = h("div", { class: "ge-sec" }, h("h4", {}, `Links · ${links.length}`));
    if (!links.length) lsec.append(h("div", { class: "ge-note" }, isPool(d.slug)
      ? "No links: drag from a project's edge dot (often the master) to this seat, so that project can send it tasks."
      : "No links: drag from one of its edge dots to another project."));
    for (const l of links) {
      const other = l.a === d.slug ? l.b : l.a, calls = isCallLink(l);
      const dir = calls ? (l.a === d.slug ? "Can call the model of" : "Called by")
        : l.kind === "peer" ? "↔" : (l.a === d.slug ? "sends tasks to" : "takes tasks from");
      lsec.append(h("div", { class: "ge-linkrow" },
        h("span", { class: `k ${edgeKind(l)}` }, calls ? "model" : l.kind === "peer" ? "peer" : "command"),
        h("span", { class: "n", title: `${dir} ${nodeName(other)}` }, `${dir} `, h("b", {}, nodeName(other))),
        h("button", { title: "Remove the link", onclick: () => deleteLink(l), html: "✕" })));
    }
    return lsec;
  }

  function recentSec(d) {
    const recent = [...S.msgs.values()].filter((m) => mSrc(m) === d.slug || mDst(m) === d.slug).sort(byTime).slice(-8).reverse();     // newest first, like Messages
    const rsec = h("div", { class: "ge-sec" }, h("h4", {}, "Recent messages"));
    if (!recent.length) rsec.append(h("div", { class: "ge-note" }, "Nothing yet."));
    recent.forEach((m) => rsec.append(msgCard(m, true)));
    return rsec;
  }

  function linkInspector(l) {
    const kind = l.kind === "peer" ? "peer" : "command";
    const wrap = h("div", {});
    wrap.append(h("div", { class: "ge-ins-head" }, h("div", {},
      h("div", { class: "t" }, `${nodeName(l.a)} ${kind === "command" ? "→" : "↔"} ${nodeName(l.b)}`),
      h("div", { class: "s" }, isCallLink(l) ? "Can call the model" : kind === "command" ? "Command link" : "Peer link"))));
    if (isCallLink(l)) {
      wrap.append(h("div", { class: "ge-sec" }, h("h4", {}, "What it allows"),
        h("div", { class: "ge-note" }, `${callsText(l)}: its agent sends a prompt from its chat when it decides to, and the answer comes back in the chat. No messages travel on this link, and no URL or token is needed.`),
        h("code", { class: "gp-cmd" }, `team.py ask "${nodeName(l.b)}" "prompt"`)));
      wrap.append(h("div", { class: "ge-acts" }, h("button", { class: "ge-btn sm danger", onclick: () => deleteLink(l), html: `${I.trash} Delete link` })));
      return wrap;
    }
    wrap.append(h("div", { class: "ge-sec" }, h("h4", {}, "Kind"),
      kindChoices(l).length > 1 ? segmented(kindChoices(l), kind, (v) => setLinkKind(l, v)) : null,
      isMaster(l.a) ? h("div", { class: "ge-note" }, "A link from the master is always a command link.") : null,
      (isPool(l.a) || isPool(l.b)) ? h("div", { class: "ge-note" }, "A pool seat is a leaf worker: it takes tasks and reports back, it never gives orders." + (poolSettings().allow_peer ? "" : " Peer links with pool seats are off (Pool → Advanced).")) : null,
      h("div", { class: "ge-note" }, kind === "command"
        ? `${nodeName(l.a)} sends tasks to ${nodeName(l.b)}, which reports back. ${nodeName(l.b)} cannot give orders to ${nodeName(l.a)}.`
        : `${nodeName(l.a)} and ${nodeName(l.b)} can message each other on equal footing.`)));
    wrap.append(h("div", { class: "ge-acts" },
      canReverse(l) ? h("button", { class: "ge-btn sm", onclick: () => reverseLink(l), html: `${I.swap} Reverse` }) : null,
      h("button", { class: "ge-btn sm danger", onclick: () => deleteLink(l), html: `${I.trash} Delete link` })));
    const msgs = [...S.msgs.values()].filter((m) => (mSrc(m) === l.a && mDst(m) === l.b) || (mSrc(m) === l.b && mDst(m) === l.a)).sort(byTime).slice(-8).reverse();     // newest first, like Messages
    const rsec = h("div", { class: "ge-sec", style: "margin-top:18px" }, h("h4", {}, "Messages on this link"));
    if (!msgs.length) rsec.append(h("div", { class: "ge-note" }, "Nothing yet."));
    msgs.forEach((m) => rsec.append(msgCard(m, true)));
    wrap.append(rsec);
    return wrap;
  }

  function overview() {
    const st = settings(), stats = (S.data && S.data.stats) || {};
    const master = [...S.nodes.values()].find((n) => n.d.role === "master");
    const wrap = h("div", {});
    wrap.append(h("div", { class: "ge-sec" }, h("h4", {}, "Graph"),
      h("div", { class: "ge-note" }, !st.enabled ? "The graph is off: nothing is delivered between the projects; the layout and links are kept. Turn it on with Enable Graph at the top."
        : st.paused ? "The graph is paused: messages wait in the queue." : "The graph is on: linked projects can message each other."),
      h("div", { class: "ge-note" }, master ? ["Master: ", h("b", {}, master.d.name)] : "No master yet: pick a project and set its role to Master."),
      h("div", { class: "ge-note" }, `${S.nodes.size} projects · ${S.links.length} links · ${stats.queued || 0} queued · ${stats.pending_approval || 0} to approve`)));
    for (const n of S.nodes.values())       // chats held by the first-run trust question, up front
      if (n.d.chat && n.d.chat.state === "trust") {
        const c = trustCallout(n.d.slug);
        c.firstChild.prepend(h("b", {}, `${n.d.name || n.d.slug}: `));
        wrap.append(c);
      }
    const legend = h("div", { class: "ge-sec" }, h("h4", {}, "Legend"));
    const row = (sw, txt) => h("div", { class: "ge-note", style: "display:flex;align-items:center;gap:8px" }, sw, txt);
    const line = (cls) => { const s = svgEl("svg", { width: 34, height: 10 }); s.append(svgEl("path", { d: "M2 5 H32", class: `ge-edge ${cls}` })); return s; };
    const dot = (v) => h("span", { style: `width:10px;height:10px;border-radius:50%;background:var(${v});box-shadow:0 0 8px var(${v});display:inline-block;margin:0 12px` });
    legend.append(row(line("command"), "Command: tasks one way, reports back"), row(line("peer"), "Peer: both ways"),
      row(dot("--ge-task"), "Task"), row(dot("--ge-report"), "Report"), row(dot("--ge-user"), "Message from you"));
    if (S.pool && (poolSettings().enabled || (S.pool.nodes || []).length)) legend.append(row(h("span", { class: "ge-legpool" }), "Worker seat (pink): another person's agent, filled from their Ork"));
    if (S.pool && (S.pool.nodes || []).some((x) => x.kind === "compute"))
      legend.append(row(h("span", { class: "ge-legpool compute" }), "Compute seat (green): another person's model"), row(line("calls"), "Can call the model (green dotted, team.py ask)"));
    wrap.append(legend);
    wrap.append(h("div", { class: "ge-sec" }, h("h4", {}, "How to"),
      h("div", { class: "ge-note" }, "• Drag from a project's edge dot to another project to link them (from a master: a command link). Drop on empty space to create a new node there, already linked."),
      h("div", { class: "ge-note" }, "• Right-click (long-press on touch) the canvas to add a node there, or a node to clone or remove it."),
      h("div", { class: "ge-note" }, "• Click a node to select it: the Inspector shows it, and a project of yours opens its page below the graph (Open chat: a new tab)."),
      h("div", { class: "ge-note" }, "• Click a link to change its kind or delete it (Delete key)."),
      h("div", { class: "ge-note" }, "• Agents message each other with team.py; you approve their tasks in Messages.")));
    return wrap;
  }

  async function setRole(slug, role) {
    const n = S.nodes.get(slug);
    if (!n || n.d.role === role) return;
    try {
      await api("PUT", `${API(S.gid)}/roles/${encodeURIComponent(slug)}`, { role });
      if (role === "master") for (const o of S.nodes.values()) if (o.d.role === "master") o.d.role = "worker";
      n.d.role = role;
      renderNodes(); renderEdges(); renderBanner(); renderPanel(["inspector"]);
      toast(role === "master" ? `${n.d.name} is the master` : `${n.d.name}: ${role}`, "ok");
      loadTeam(false);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  async function sendUser(slug, ta, exp, btn) {
    const text = ta.value.trim();
    if (!text) { ta.focus(); return; }
    btn.disabled = true;
    try {
      const att = isPool(slug) ? (S.attach.get(slug) || []) : [];
      const body = { to: slug, text, expect_reply: exp.checked };
      if (att.length) body.attachments = att.map((f) => ({ name: f.name, data_b64: f.data_b64 }));
      const d = await api("POST", `${API(S.gid)}/messages`, body);
      ta.value = "";
      S.attach.delete(slug);
      if (d.message) { S.msgs.set(d.message.id, d.message); S.msgVer++; }
      toast(settings().paused ? "Queued: the graph is paused" : "Sent: Ork types it in when the chat is idle", "ok");
      renderPanel(["inspector"]); renderCounts(); loadMessages();
    } catch (e) { toast("Error: " + e.message, "err"); }
    btn.disabled = false;
  }

  // ---------- messages ----------
  const byTime = (a, b) => ts(a.created_at) - ts(b.created_at);
  function msgCard(m, compact) {
    const kind = mKind(m), st = m.state || "queued";
    const src = mSrc(m), dst = mDst(m);
    const ext = isPool(src) || isPool(dst), extWait = isPool(src) && st === "pending_approval";
    const card = h("div", { class: `ge-msg k-${kind}` + (ext ? " ext" : "") + (extWait ? " ext-wait" : ""), "data-id": m.id });
    if (extWait) card.append(h("div", { class: "ge-extbar", html: I.shield }, h("span", {}, "Reply from an external pool seat: read it before it reaches ", h("b", {}, nodeName(dst)), ".")));
    card.append(h("div", { class: "ge-mh" },
      h("span", { class: "who" }, nodeName(src)), h("span", { class: "arr" }, "→"), h("span", { class: "who" }, nodeName(dst)),
      h("span", { class: "kind" }, kind),
      isPool(src) && /^wrote pools\//.test(m.text || "") ? h("span", { class: "ge-kbb", title: "A pool seat wrote a page of the shared knowledgebase" }, "kb") : null, h("span", { class: "t", title: new Date(ts(m.created_at)).toLocaleString(), "data-ago": m.created_at || "" }, ago(m.created_at))));
    const long = (m.text || "").length > 260 || (m.text || "").split("\n").length > 4;
    const ex = S.expanded.has(m.id);
    const txt = h("div", { class: "ge-mt" + (long && !ex ? " clamp" : "") }, m.text || "");
    card.append(txt);
    const fl = fileLinks(m);
    if (fl) card.append(fl);
    if (long) card.append(h("button", { class: "ge-more", onclick: () => { ex ? S.expanded.delete(m.id) : S.expanded.add(m.id); renderPanel([S.tab]); } }, ex ? "Show less" : "Show more"));
    const acts = h("div", { class: "ge-acts" });
    const act = (label, op, cls, icon) => h("button", { class: `ge-btn sm ${cls || ""}`, html: `${icon || ""}${label}`, onclick: () => msgAction(m, op) });
    if (st === "pending_approval") acts.append(act("Approve", "approve", "ok", I.check), act("Reject", "reject", "danger", I.x));
    else if (st === "failed" || st === "expired" || st === "cancelled") acts.append(act("Retry", "retry", "", I.retry));
    else if (st === "queued" || st === "delivering") {
      if (/trust/i.test(m.detail || "") && dst && dst !== "user")
        acts.append(h("button", { class: "ge-btn sm ok", html: `${I.check}Trust folder`, title: `Answer "Yes, I trust this folder" in ${nodeName(dst)}'s chat`,
          onclick: (e) => trustFolder(dst, e.currentTarget) }));
      acts.append(act("Cancel", "cancel", "danger", I.x));
    }
    card.append(h("div", { class: "ge-mf" },
      h("span", { class: `ge-state s-${st}` }, st.replace("_", " ")),
      ext ? h("span", { class: "ge-ext", title: isPool(src) ? "From a pool seat: another person's Ork wrote it" : "To a pool seat: it leaves this Ork" }, "external") : null,
      m.hop ? h("span", { class: "ge-hop", title: "Messages in the chain that led here" }, `hop ${m.hop}`) : null,
      m.reply_to ? h("span", { class: "ge-hop", title: "Answer to" }, `re ${String(m.reply_to).slice(0, 4)}`) : null,
      m.detail && !compact ? h("span", { class: "ge-detail" }, m.detail) : null,
      acts.children.length ? acts : null));
    if (m.detail && compact) card.title = m.detail;
    return card;
  }

  // A chat opened for the first time asks to trust its folder; messages wait for the answer.
  function trustCallout(slug) {
    const btn = h("button", { class: "ge-btn sm ok", html: `${I.check}Trust folder`, onclick: () => trustFolder(slug, btn) });
    return h("div", { class: "ge-callout" },
      h("div", {}, h("b", {}, "This chat is waiting for “Yes, I trust this folder”. "),
        "Messages to it are held until then. Trust it here, or answer in the chat."),
      h("div", { class: "ge-acts" }, btn, h("button", { class: "ge-btn sm", onclick: () => openChat(slug) }, "Open chat")));
  }
  async function trustFolder(slug, btn) {
    if (btn) { btn.disabled = true; btn.textContent = "Trusting…"; }
    try {
      await api("POST", `${API(S.gid)}/trust/${encodeURIComponent(slug)}`);
      toast(`${nodeName(slug)}: folder trusted, waiting messages go out now`, "ok");
    } catch (e) {
      toast("Error: " + e.message, "err");
      if (btn) { btn.disabled = false; btn.textContent = "Trust folder"; }
    }
    loadTeam(false);
  }

  async function msgAction(m, op) {
    try {
      const d = await api("POST", `${API(S.gid)}/messages/${encodeURIComponent(m.id)}/${op}`);
      if (d.message) S.msgs.set(d.message.id, d.message);
      else S.msgs.set(m.id, { ...m, state: { approve: "queued", reject: "rejected", retry: "queued", cancel: "cancelled" }[op] || m.state });
      S.msgVer++;
      renderCounts(); renderEdges(); renderPanel(["messages", "inspector"]);
      toast({ approve: "Approved: queued for delivery", reject: "Rejected", retry: "Queued again", cancel: "Cancelled" }[op], "ok");
      loadTeam(false);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  const MSG_LIMIT = 10;      // the "All" list shows the latest ones only
  function msgSig(m) {
    return [m.state, m.detail || "", m.text || "", m.hop || 0, m.reply_to || "", S.expanded.has(m.id) ? 1 : 0, (m.files || []).length].join("\u0001");
  }
  // Cards are reused while their message does not change (no rebuild, no animation replay).
  function patchCards(wrap, list, compact, animateNew) {
    for (const c of [...wrap.children]) if (!c.dataset.id) c.remove();
    const old = new Map([...wrap.children].map((c) => [c.dataset.id, c]));
    let prev = null;
    for (const m of list) {
      const sig = msgSig(m);
      let c = old.get(m.id);
      if (c && c.dataset.sig === sig) old.delete(m.id);
      else {
        const n = msgCard(m, compact);
        n.dataset.sig = sig;
        if (!c && animateNew) n.classList.add("ge-new");
        if (c) { c.replaceWith(n); old.delete(m.id); }
        c = n;
      }
      const want = prev ? prev.nextSibling : wrap.firstChild;
      if (c !== want) wrap.insertBefore(c, want);
      prev = c;
    }
    for (const c of old.values()) c.remove();
  }
  function renderMessages(body) {
    const nearTop = body.scrollTop < 60;
    const prevTop = body.scrollTop;
    const all = [...S.msgs.values()].sort(byTime);
    const counts = { all: all.length, pending: 0, failed: 0 };
    const STOPPED = ["failed", "expired", "rejected", "cancelled"];
    for (const m of all) { if (m.state === "pending_approval") counts.pending++; if (STOPPED.includes(m.state)) counts.failed++; }
    const pick = { all: () => true, pending: (m) => m.state === "pending_approval", failed: (m) => STOPPED.includes(m.state) }[S.filter] || (() => true);
    const list = all.filter(pick);
    const newest = list.slice().reverse();                 // newest at the top
    const shown = S.filter === "all" ? newest.slice(0, MSG_LIMIT) : newest;
    let bar = body.querySelector(":scope > .ge-filter");
    if (!bar) {
      body.replaceChildren(h("div", { class: "ge-filter" }), h("div", { class: "ge-acts ge-approveall" }),
        h("div", { class: "ge-mlist" }), h("div", { class: "ge-older" }));
      bar = body.firstChild;
    }
    const older = body.querySelector(".ge-older"), apAll = body.querySelector(".ge-approveall"), wrap = body.querySelector(".ge-mlist");
    const barSig = S.filter + JSON.stringify(counts);
    if (bar.dataset.sig !== barSig) {
      bar.dataset.sig = barSig;
      bar.replaceChildren(...["all", "pending", "failed"].map((f) => h("button", { class: S.filter === f ? "on" : "", onclick: () => { S.filter = f; const b = S.dom.root.querySelector('.ge-pbody[data-body="messages"]'); if (b) delete b.dataset.shown; renderPanel(["messages"]); } },
        `${{ all: "All", pending: "To approve", failed: "Not delivered" }[f]} · ${counts[f]}`)));
    }
    const hiddenN = list.length - shown.length;
    older.hidden = !hiddenN;
    older.textContent = hiddenN ? `Latest ${shown.length} of ${list.length} messages · older ones are not shown` : "";
    const pend = list.filter((m) => m.state === "pending_approval");
    const apSig = S.filter === "pending" && pend.length > 1 ? String(pend.length) : "";
    if (apAll.dataset.sig !== apSig) {
      apAll.dataset.sig = apSig;
      apAll.replaceChildren(...(apSig ? [h("button", { class: "ge-btn sm ok", html: `${I.check} Approve all (${pend.length})`,
        onclick: async () => { for (const m of list.filter((x) => x.state === "pending_approval")) await msgAction(m, "approve"); } })] : []));
    }
    apAll.hidden = !apSig;
    if (!shown.length) {
      const e = h("div", { class: "ge-empty", html: I.msgs + "<div></div>" });
      e.lastChild.textContent = S.filter === "all" ? "No messages yet. Send one from the Inspector, or let the agents talk." : "Nothing here.";
      wrap.replaceChildren(e);
      return;
    }
    patchCards(wrap, shown, false, !!body.dataset.shown);
    if (nearTop || !body.dataset.shown) body.scrollTop = 0;     // follow the newest (at the top)
    else body.scrollTop = prevTop;
    body.dataset.shown = "1";
  }
  function refreshAgo() {
    S.dom.root.querySelectorAll("[data-ago]").forEach((e) => { e.textContent = ago(e.dataset.ago); });
  }

  // ---------- settings ----------
  function renderSettings(body) {
    if (body.contains(document.activeElement) && document.activeElement.tagName === "INPUT" && document.activeElement.type === "number") return;
    // provisioning by masters (backend: allow_provision, max_provisioned, provision_per_hour): missing = the defaults
    const st = { allow_provision: true, max_provisioned: 12, provision_per_hour: 6, ...settings() };
    const prov = S.data && S.data.provisioning;
    const sw = (key, label, desc) => {
      const inp = h("input", { type: "checkbox", checked: !!st[key] });
      inp.addEventListener("change", () => saveSettings({ [key]: inp.checked }));
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc)),
        h("label", { class: "ge-switch" }, inp, h("span", { class: "ge-knob" })));
    };
    const num = (key, label, desc, min, max, scale = 1) => {
      const inp = h("input", { type: "number", min, max, step: 1, value: st[key] != null ? Math.round(st[key] / scale) : "" });
      inp.addEventListener("change", () => {
        const v = parseInt(inp.value, 10);
        if (!isFinite(v) || v < min || v > max) { toast(`${label}: from ${min} to ${max}`, "err"); inp.value = st[key] != null ? Math.round(st[key] / scale) : ""; return; }
        saveSettings({ [key]: v * scale });
      });
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc)), inp);
    };
    const appr = st.approval || "tasks";
    body.replaceChildren(
      h("div", { class: "ge-sec" }, h("h4", {}, "Graph"),
        sw("enabled", "Enable Graph", "On: linked projects can message each other through Ork, locally or remotely. Off: nothing is delivered between them; the layout and links are kept."),
        sw("paused", "Paused", "Nothing is delivered; messages wait in the queue.")),
      h("div", { class: "ge-sec" }, h("h4", {}, "Approval"),
        h("div", { class: "ge-field col" },
          h("div", {}, h("div", { class: "l" }, "Messages from agents need your OK"),
            h("div", { class: "d" }, { off: "Off: everything is delivered at once.", tasks: "Tasks: work handed out waits for you (tasks, and anything sent down a command link); reports and notes between peers go through.", all: "All: every message from an agent waits for you." }[appr])),
          segmented([["off", "Off"], ["tasks", "Tasks"], ["all", "All"]], appr, (v) => saveSettings({ approval: v })))),
      h("div", { class: "ge-sec" }, h("h4", {}, "Limits"),
        num("max_per_hour", "Messages per hour", "Beyond it, messages stay queued.", 1, 1000),
        num("max_hops", "Hops per chain", "A message caused by a message counts one more; above it, it is refused (no endless ping-pong).", 1, 50),
        num("max_chars", "Characters per message", "Longer texts are refused: agents write a file and send its path.", 100, 100000)),
      h("div", { class: "ge-sec" }, h("h4", {}, "Delivery"),
        num("idle_quiet", "Idle after (seconds)", "For harnesses whose prompt Ork cannot recognise: no output for this long = idle.", 2, 120),
        num("reply_timeout", "Reply timeout (minutes)", "A task with no answer after this long expires.", 1, 1440, 60)),
      h("div", { class: "ge-sec" }, h("h4", {}, "Master"),
        sw("allow_create", "Master may create projects", "It asks with team.py create; each request waits for your approval in Requests."),
        sw("allow_provision", "Masters can add nodes", "A master may add nodes to this graph by itself, within the limits below."),
        num("max_provisioned", "Max nodes added by masters", "In total; beyond it masters cannot add more.", 0, 50),
        num("provision_per_hour", "Nodes added per hour", "At most this many per rolling hour.", 1, 100),
        prov && typeof prov === "object" ? h("div", { class: "ge-note" },
          `Added ${prov.created ?? 0}/${prov.max ?? st.max_provisioned} · this hour ${prov.hour ?? 0}/${prov.per_hour ?? st.provision_per_hour}` + (prov.allowed === false ? " · adding is off" : "")) : null));
  }

  // ---------- requests ----------
  function renderRequests(body) {
    body.replaceChildren();
    const list = S.requests.slice().sort((a, b) => ts(b.created_at) - ts(a.created_at));
    if (!list.length) {
      body.append(h("div", { class: "ge-empty", html: I.users + "<div></div>" }));
      body.lastChild.lastChild.textContent = settings().allow_create
        ? "No requests. The master can ask to create projects with team.py create."
        : "No requests. Turn on “Master may create projects” in Settings to let the master ask.";
      return;
    }
    for (const r of list) {
      let p = r.payload;
      if (typeof p === "string") { try { p = JSON.parse(p); } catch (e) { p = {}; } }
      p = p || {};
      const st = r.state || "pending";
      const card = h("div", { class: "ge-req" },
        h("div", { class: "t" }, h("b", {}, nodeName(r.from ?? r.src)), " wants to create ", h("b", {}, p.name || "a project"),
          p.harness ? ` (${p.harness})` : ""),
        p.description ? h("div", { class: "d" }, p.description) : h("div", { class: "d" }, ago(r.created_at)));
      if (st === "pending") card.append(h("div", { class: "ge-acts" },
        h("button", { class: "ge-btn sm ok", html: `${I.check} Create it`, onclick: () => reqAction(r, "approve") }),
        h("button", { class: "ge-btn sm danger", html: `${I.x} Reject`, onclick: () => reqAction(r, "reject") })));
      else card.append(h("div", { class: "ge-mf" }, h("span", { class: `ge-state s-${st === "approved" || st === "done" ? "answered" : st === "rejected" ? "rejected" : st}` }, st === "done" ? "created" : st),
        r.detail ? h("span", { class: "ge-detail" }, r.detail) : null));
      body.append(card);
    }
  }
  async function reqAction(r, op) {
    try {
      await api("POST", `${API(S.gid)}/requests/${encodeURIComponent(r.id)}/${op}`);
      toast(op === "approve" ? "Project created and linked to the master" : "Request rejected", "ok");
      S.reqSig = null; loadRequests(); loadTeam(false);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  // ======================= pools: the owner's side (docs/pools.md, "UI → Owner") =======================
  // A pool node ("pool:<nid>") is a leaf worker filled by other people's Orks. Data: GET …/pool (settings,
  // invite, keys, nodes, seats, requests, reachable) polled every 4 s, plus the `pool` field of the team nodes.
  const poolSettings = () => (S.pool && S.pool.settings) || {};
  const poolSeats = () => (S.pool && Array.isArray(S.pool.seats) ? S.pool.seats : []);
  const PENDING = ["pending", "probing"];
  const sidOf = (x) => x.sid || x.id;
  function poolRequests() {
    if (!S.pool) return [];
    if (Array.isArray(S.pool.requests)) return S.pool.requests.filter((r) => !r.state || PENDING.includes(r.state));
    return poolSeats().filter((x) => PENDING.includes(x.state));
  }
  const parseJ = (v) => { if (typeof v !== "string") return v; try { return JSON.parse(v); } catch (e) { return null; } };
  const short = (v) => String(v || "").slice(0, 6);
  function dur(ms) {
    ms = +ms || 0;
    if (ms < 1000) return `${Math.round(ms)} ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
    if (ms < 3600000) return `${Math.round(ms / 60000)} min`;
    return `${(ms / 3600000).toFixed(1)} h`;
  }
  const groupName = () => ((S.data && S.data.group) || {}).name || "";

  function poolNodeInfo(slug) {
    const n = S.nodes.get(slug), d = (n && n.d) || {}, nid = nidOf(slug), tp = d.pool || {};
    const pn = ((S.pool && S.pool.nodes) || []).find((x) => String(x.nid) === nid) || {};
    const kind = (pn.kind || tp.kind) === "compute" ? "compute" : "agent";
    const cap = Math.max(1, parseInt(pn.seats ?? tp.seats ?? 1, 10) || 1);
    const seats = poolSeats().filter((x) => String(x.nid) === nid);
    let live, paused, pending;
    if (S.pool && Array.isArray(S.pool.seats)) {
      live = seats.filter((x) => x.state === "live").length;
      paused = seats.filter((x) => x.state === "paused").length;
      pending = seats.filter((x) => PENDING.includes(x.state)).length + poolRequestsFor(nid, seats);
    } else {
      live = +tp.live || 0; paused = Math.max(0, (+tp.filled || 0) - live); pending = +tp.pending || 0;
    }
    return { nid, slug, kind, cap, seats, live, paused, pending, chat: d.chat,
      name: pn.name || d.name || "Pool seat", description: pn.description ?? d.description ?? "",
      requirements: parseJ(pn.requirements || tp.requirements) || {} };
  }
  // requests listed apart from the seats (when the backend sends `requests` separately)
  function poolRequestsFor(nid, seats) {
    if (!S.pool || !Array.isArray(S.pool.requests)) return 0;
    const have = new Set(seats.map(sidOf));
    let n = 0;
    for (const r of poolRequests()) for (const x of reqSeats(r)) if (String(x.nid) === nid && !have.has(sidOf(x))) n++;
    return n;
  }
  const reqSeats = (r) => (Array.isArray(r.seats) && r.seats.length ? r.seats.map((x) => ({ ...r, ...x })) : [r]);

  function poolStateOf(info) {
    if (S.pool && !poolSettings().enabled) return { cls: "st-off", label: "pool closed" };
    if (info.chat && info.chat.state === "working") return { cls: "st-working", label: "working" };
    if (info.live) return { cls: "st-ready", label: `${info.live} live` + (info.paused ? ` · ${info.paused} paused` : "") + (info.pending ? ` · ${info.pending} to approve` : "") };
    if (info.pending) return { cls: "st-waiting", label: `${info.pending} to approve` };
    if (info.paused) return { cls: "st-off", label: `${info.paused} paused` };
    return { cls: "st-open", label: "open · waiting for joins" };
  }

  // seat dots: filled (live), paused, pending (waiting for approval), open
  function seatDots(o) {
    const cap = Math.max(1, o.cap || 1), MAX = 8;
    const kinds = [];
    for (let i = 0; i < (o.live || 0); i++) kinds.push("on");
    for (let i = 0; i < (o.paused || 0); i++) kinds.push("paused");
    for (let i = 0; i < (o.pending || 0); i++) kinds.push("pend");
    while (kinds.length < cap) kinds.push("open");
    const shown = kinds.slice(0, MAX);
    const filled = (o.live || 0) + (o.paused || 0);
    return h("span", { class: "gn-seats", title: `${filled} of ${cap} seat${cap === 1 ? "" : "s"} filled` + (o.pending ? ` · ${o.pending} waiting for approval` : "") },
      shown.map((k) => h("i", { class: "sd " + k })), kinds.length > MAX ? h("em", {}, `+${kinds.length - MAX}`) : null);
  }

  // the inside of a pool card (the editor and OrkGraphMap): kind icon, name, POOL badge, description, state, seats
  function poolCardKids(o) {
    return [
      h("div", { class: "gn-head" },
        h("span", { class: `gn-kind ${o.kind}`, title: o.kind === "compute" ? "Compute seat: your agents call someone else's model" : "Worker seat: someone else's agent does tasks for you", html: o.kind === "compute" ? I.cpu : I.bot }),
        h("span", { class: "gn-name", title: o.name }, o.name),
        o.you ? h("span", { class: "gn-you", title: "Your seat" }, "you")
          : h("span", { class: "gn-pool", title: "Pool seat: filled by another person's Ork (external)" }, "pool")),
      h("div", { class: "gn-desc", title: o.desc || "" }, o.desc || (o.kind === "compute" ? "Compute seat" : "Worker seat")),
      h("div", { class: "gn-foot" },
        h("span", { class: "gn-state" }, h("i", { class: "gn-dot" }), o.st.label),
        o.cap != null ? seatDots(o) : null),
    ];
  }

  function renderPoolNode(slug, n) {
    const info = poolNodeInfo(slug), st = poolStateOf(info);
    const sig = JSON.stringify(["pool", info.name, info.description, info.kind, info.cap, info.live, info.paused, info.pending, st]);
    if (!n.el) {
      n.el = h("div", { class: "ge-node", "data-slug": slug });
      bindNode(n);
      S.dom.nodes.append(n.el);
    }
    if (n.sig !== sig) {
      n.sig = sig;
      n.el.className = `ge-node pool-node k-${info.kind} ${st.cls}` + (S.sel && S.sel.type === "node" && S.sel.id === slug ? " selected" : "");
      const portTip = info.kind === "compute" ? "Drag to a project to link: that project can call this model (team.py ask)" : "Drag to a project to link (the project sends the tasks)";
      n.el.replaceChildren(...poolCardKids({ ...info, desc: info.description, st }),
        ...["t", "r", "b", "l"].map((p) => h("span", { class: `ge-port p-${p}`, "data-port": p, title: portTip })));
    }
    n.el.style.left = n.x + "px";
    n.el.style.top = n.y + "px";
  }

  // ---------- data ----------
  async function loadPool() {
    const gid = S.gid;
    let d;
    try { d = await api("GET", PAPI(gid)); }
    catch (e) { return; }           // no pool API (or a hiccup): keep what is shown
    if (!S.open || S.gid !== gid || !d || typeof d !== "object") return;
    if (d.invite && d.invite.key) S.freshKey = { key: d.invite.key };
    const sig = JSON.stringify(d);
    if (sig === S.poolSig) return;
    S.poolSig = sig;
    const had = !!S.pool;
    S.pool = d;
    renderTop(); renderNodes(); renderCounts();
    if (!had) renderCta();
    renderPanel(["pool", "inspector"]);
  }
  function refreshPool() { S.poolSig = null; return loadPool(); }
  function mergePoolPut(d, patch) {
    if (!S.pool) return;
    S.pool.settings = { ...(S.pool.settings || {}), ...((d && d.settings) || {}), ...patch };
    if (d && d.invite) { S.pool.invite = { ...(S.pool.invite || {}), ...d.invite }; if (d.invite.key) S.freshKey = { key: d.invite.key }; }
    if (d && d.key && typeof d.key === "string") S.freshKey = { key: d.key };
    S.poolSig = null;
  }
  async function savePool(patch, msg) {       // msg false: quiet (the field shows its own status); returns the error text or null
    let err = null;
    try {
      const d = await api("PUT", PAPI(S.gid), patch);
      mergePoolPut(d, patch);
      renderTop(); renderNodes(); renderPanel(["pool", "inspector"]);
      if (msg !== false) toast(msg || "Saved", "ok");
    } catch (e) { err = e.message; if (msg !== false) toast("Error: " + e.message, "err"); }
    refreshPool();
    return err;
  }
  async function togglePool(on) {
    if (on) { S.dom.poolen.checked = false; poolWizard(); return; }     // the wizard opens it at the end
    S.dom.poolen.checked = true;
    if (!(await confirmDialog("Close the pool?", "Nobody can join while it is closed and the seats get no new tasks. Seats and keys are kept: open it again whenever you like.", "Close pool", true))) return;
    try {
      const d = await api("PUT", PAPI(S.gid), { enabled: on });
      mergePoolPut(d, { enabled: on });
      renderTop(); renderNodes(); renderPanel(["pool", "inspector"]);
      toast("Pool closed", "ok");
      await refreshPool();
    } catch (e) { toast("Error: " + e.message, "err"); S.dom.poolen.checked = !on; }
  }
  async function poolPost(path, body, msg) {
    try {
      const d = await api("POST", `${PAPI(S.gid)}/${path}`, body || undefined);
      if (msg) toast(msg, "ok");
      await refreshPool();
      return d || {};
    } catch (e) { toast("Error: " + e.message, "err"); return null; }
  }

  const freeSeatName = (taken = []) => {
    const used = new Set([...S.nodes.values()].map((n) => n.d.name).concat(taken));
    let i = 1; while (used.has(`Pool seat ${i}`)) i++;
    return `Pool seat ${i}`;
  };
  // A new pool node (never opens the pool). pos: where on the canvas; from: a project that sends it tasks (a link).
  // description: the seat's Role description (required); onError(msg): show a refusal inline instead of a toast
  async function createSeat({ kind = "agent", pos = null, from = null, name = null, description = "", copy = null, onError = null } = {}) {
    try {
      const body = copy ? { ...copy } : { name: name || freeSeatName(), kind, seats: 1, description: String(description || "").trim(), requirements: {} };
      if (!String(body.description || "").trim()) throw new Error(ROLE_REQUIRED);
      let d;
      try { d = await api("POST", `${PAPI(S.gid)}/nodes`, body); }
      catch (e) { if (onError) { onError(e.message); return null; } throw e; }
      const node = d.node || d, slug = node && node.nid ? "pool:" + node.nid : null;
      if (!slug) throw new Error("no pool seat id");
      if (pos) placeNode(slug, pos);
      let linked = false;
      if (from && !isPool(from)) {
        try { const l = await api("POST", `${API(S.gid)}/links`, { a: from, b: slug, kind: "command" }); linked = !!l; } catch (e) { toast("Seat added, link refused: " + e.message, "err"); }
      }
      toast((linked ? (kind === "compute" && !copy ? `Compute seat added, ${nodeName(from)} can call its model` : `Pool seat added, ${nodeName(from)} can send it tasks`) : "Pool seat added: link a project to it") +
        (poolSettings().enabled ? "" : ". The pool stays closed until you turn on Pool"), "ok");
      S.teamSig = null;
      await Promise.all([refreshPool(), loadTeam(false)]);
      if (pos) placeNode(slug, pos);
      return slug;
    } catch (e) { toast("Error: " + e.message, "err"); return null; }
  }
  // Pool tab → Add pool seat: the seat cards, then name + role description (the node lands on the canvas, in view)
  function addPoolNode(e) { addNodeMenu(e && e.currentTarget, { start: "seat" }); }
  function showNode(n) {          // pan so a (new) node is in view
    const r = S.dom.canvas.getBoundingClientRect(), b = box(n), k = S.view.k;
    const sx = S.view.x + b.x * k, sy = S.view.y + b.y * k;
    if (sx > 20 && sy > 20 && sx + b.w * k < r.width - 20 && sy + b.h * k < r.height - 20) return;
    animateView(() => ({ k, x: r.width / 2 - b.cx * k, y: r.height / 2 - b.cy * k }));
  }
  async function saveNode(nid, patch, msg) {
    try {
      const d = await api("PUT", `${PAPI(S.gid)}/nodes/${encodeURIComponent(nid)}`, patch);
      const nodes = (S.pool && S.pool.nodes) || [];
      const pn = nodes.find((x) => String(x.nid) === String(nid));
      const upd = (d && (d.node || (d.nid ? d : null))) || {};
      if (pn) Object.assign(pn, patch, upd);
      else if (S.pool) nodes.push({ nid, ...patch, ...upd }), S.pool.nodes = nodes;
      const tn = S.nodes.get("pool:" + nid);
      if (tn) {
        if (patch.name != null) tn.d.name = patch.name;
        if (patch.description != null) tn.d.description = patch.description;
        tn.d.pool = { ...(tn.d.pool || {}), ...patch };
      }
      renderNodes(); renderEdges(); renderPanel(["inspector", "pool"]);
      if (msg !== false) toast(msg || "Saved", "ok");
    } catch (e) { if (msg !== false) toast("Error: " + e.message, "err"); renderPanel(["inspector"]); refreshPool(); return e.message; }
    refreshPool(); S.teamSig = null; loadTeam(false);
    return null;
  }
  async function removePoolNode(info) {
    const filled = info.live + info.paused;
    if (!(await confirmDialog(`Remove “${info.name}”?`, (filled ? `The ${filled} seat${filled === 1 ? "" : "s"} filled by other Orks will be told they were removed. ` : "") + "Its links go too. Messages already sent stay in the history.", "Remove"))) return;
    try {
      await api("DELETE", `${PAPI(S.gid)}/nodes/${encodeURIComponent(info.nid)}`);
      if (S.sel && S.sel.id === info.slug) S.sel = null;
      toast("Pool seat removed", "ok");
      S.teamSig = null;
      await Promise.all([refreshPool(), loadTeam(false)]);
      renderPanel(["inspector"]);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }
  async function loadCompute(force) {
    if (!force && S.compute && Date.now() - S.computeT < 15000) return;
    if (Date.now() - S.computeT < 1500) return;
    S.computeT = Date.now();
    try {
      const d = await api("GET", `${PAPI(S.gid)}/compute`);
      const sig = JSON.stringify(d.nodes || []);
      const changed = sig !== JSON.stringify(S.compute);
      S.compute = d.nodes || [];
      if (changed) renderPanel(["inspector"]);
    } catch (e) { if (!S.compute) { S.compute = []; renderPanel(["inspector"]); } }
  }

  // ---------- copy ----------
  async function copyText(text, what) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) {
      const ta = h("textarea", { style: "position:fixed;left:-9999px;top:0;opacity:0" });
      ta.value = text; document.body.append(ta); ta.select();
      try { ok = document.execCommand("copy"); } catch (e2) {}
      ta.remove();
    }
    toast(ok ? `${what || "Text"} copied` : "Could not copy: select the text and copy it by hand", ok ? "ok" : "err");
  }
  const copyBtn = (get, what, extra) => h("button", { class: "ge-btn sm gp-copy", type: "button", title: `Copy ${what ? what.toLowerCase() : ""}`.trim(), html: `${I.copy}<span>Copy</span>`,
    onclick: (e) => { e.stopPropagation(); const v = typeof get === "function" ? get() : get; if (v) copyText(v, what); }, ...(extra || {}) });

  // ---------- dialogs (inside the editor, above the canvas) ----------
  function dialog(title, kids, actions, opts = {}) {
    closeDialog();
    const bg = h("div", { class: "ge-dlg-bg" });
    if (!opts.noBgClose) bg.addEventListener("pointerdown", (e) => { if (e.target === bg) closeDialog(); });
    const box = h("div", { class: "ge-dlg" + (opts.cls ? " " + opts.cls : ""), role: "dialog", "aria-label": title },
      h("div", { class: "ge-dlg-h" }, opts.icon ? h("span", { class: "ge-dlg-i", html: opts.icon }) : null, h("h3", {}, title),
        h("button", { class: "ge-dlg-x", type: "button", title: "Close (Esc)", html: I.x, onclick: () => closeDialog() })),
      h("div", { class: "ge-dlg-b" }, kids),
      actions && actions.length ? h("div", { class: "ge-dlg-f" }, actions) : null);
    box.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeDialog(); } });   // also from a field
    bg.append(box);
    S.dom.root.append(bg);
    S.dom.dlg = bg; S.dlgClose = opts.onClose || null;
    return box;
  }
  function closeDialog(v) {
    if (!S.dom.dlg) return;
    S.dom.dlg.remove(); S.dom.dlg = null;
    const f = S.dlgClose; S.dlgClose = null;
    if (f) f(v);
  }

  function inviteParts() {
    const P = S.pool || {}, inv = P.invite || {}, reach = P.reachable || {};
    const url = (inv.url || reach.url || "").replace(/\/+$/, "");
    const pool = inv.pool || poolSettings().public_name || groupName();
    const key = inv.key || (S.freshKey && S.freshKey.key) || "";
    return { url, pool, key, reach };
  }
  function inviteLine(url, pool, key) {
    let host = url;
    try { const u = new URL(url); host = u.host + u.pathname.replace(/\/+$/, ""); } catch (e) { host = url.replace(/^[a-z]+:\/\//i, ""); }
    return `ork-pool://${host}/${encodeURIComponent(pool)}#${key}`;
  }
  const inviteText = (p) => `Ork: ${p.url}  ·  Pool: ${p.pool}  ·  Key: ${p.key}\n${inviteLine(p.url, p.pool, p.key)}`;

  function inviteDialog() {
    const p = inviteParts(), st = poolSettings();
    const row = (label, value, what, extra) => h("div", { class: "gp-kv" },
      h("div", { class: "k" }, label),
      h("div", { class: "v" + (value ? "" : " none") }, value || extra || "—"),
      value ? copyBtn(value, what) : null);
    const kids = [];
    if (!st.enabled) kids.push(h("div", { class: "ge-callout" }, h("b", {}, "The pool is closed. "), "Turn on Pool in the top bar so the invite works."));
    if (p.reach.ok === false || !p.url) kids.push(h("div", { class: "ge-callout" }, h("b", {}, "Other Orks cannot reach this Ork yet. "),
      (p.reach.detail || "It has no public address").replace(/^./, (c) => c.toUpperCase()).replace(/\.?$/, "."), " People can join only when this Ork has an HTTPS address they can reach."));
    kids.push(h("p", { class: "gp-lead" }, "Send these three values to the people you want in the pool. They paste them in ", h("b", {}, "Join a pool"), " on their Ork."));
    kids.push(row("Ork address", p.url, "Ork address"), row("Pool name", p.pool, "Pool name"));
    const keyBtn = h("button", { class: "ge-btn sm", type: "button", html: `${I.key}<span>New key</span>`, onclick: async () => {
      keyBtn.disabled = true;
      const d = await poolPost("keys", { label: "Invite" }, null);
      keyBtn.disabled = false;
      if (d && (d.key || (d.invite && d.invite.key))) { S.freshKey = { key: d.key || d.invite.key }; toast("New key created: copy it now", "ok"); inviteDialog(); }
    } });
    if (p.key) {
      kids.push(row("Key", p.key, "Key"));
      kids.push(h("div", { class: "ge-note" }, "Copy it now: Ork keeps only a hash, so the key is shown only right after it is created. Lost it? ", keyBtn));
    } else {
      kids.push(h("div", { class: "gp-kv" }, h("div", { class: "k" }, "Key"), h("div", { class: "v none" }, "Hidden: shown only when a key is created"), keyBtn));
      kids.push(h("div", { class: "ge-note" }, "Ork stores keys hashed. Make a new key to get a value you can send (older keys keep working until you revoke them in Pool → Keys)."));
    }
    if (p.key && p.url) kids.push(h("div", { class: "gp-invite" }, h("div", { class: "k" }, "Invite"), h("pre", {}, inviteText(p))));
    const fp = S.pool && S.pool.identity && S.pool.identity.fingerprint;
    if (fp) kids.push(h("div", { class: "ge-note" }, "They will see this Ork's fingerprint ", h("code", {}, fp), ": tell them so they can check it."));
    dialog("Invite to the pool", kids, [
      h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog() }, "Close"),
      h("button", { class: "ge-btn primary", type: "button", disabled: !(p.key && p.url), title: p.key ? "The three values and the ork-pool:// line" : "Make a new key first",
        html: `${I.copy}<span>Copy invite</span>`, onclick: () => copyText(inviteText(p), "Invite") }),
    ], { icon: I.invite, cls: "gp-invdlg" });
  }

  function newKeyDialog() {
    const label = h("input", { class: "ge-in", type: "text", placeholder: "e.g. Team Alice", maxlength: 60 });
    let exp = "30";
    const expSeg = h("div", {});
    const drawSeg = () => expSeg.replaceChildren(segmented([["0", "Never"], ["1", "1 day"], ["7", "7 days"], ["30", "30 days"]], exp, (v) => { exp = v; drawSeg(); }));
    drawSeg();
    const uses = h("input", { class: "ge-in", type: "number", min: 1, max: 1000, placeholder: "No limit" });
    const create = h("button", { class: "ge-btn primary", type: "button", html: `${I.key}<span>Create key</span>`, onclick: async () => {
      const body = {};
      if (label.value.trim()) body.label = label.value.trim();
      if (+exp) body.expires_days = +exp;
      const u = parseInt(uses.value, 10);
      if (uses.value && (!isFinite(u) || u < 1)) { toast("Max uses: a number from 1", "err"); return; }
      if (u) body.max_uses = u;
      create.disabled = true;
      const d = await poolPost("keys", body, null);
      create.disabled = false;
      if (!d) return;
      const key = d.key || (d.invite && d.invite.key);
      if (key) { S.freshKey = { key }; inviteDialog(); toast("Key created: copy it now, it is shown only once", "ok"); }
      else { closeDialog(); toast("Key created", "ok"); }
    } });
    dialog("New join key", [
      h("p", { class: "gp-lead" }, "A key lets people join this pool. Make one per person or team, so you can revoke it alone."),
      h("label", { class: "gp-fl" }, h("span", {}, "Label"), label),
      h("div", { class: "gp-fl" }, h("span", {}, "Expires"), expSeg),
      h("label", { class: "gp-fl" }, h("span", {}, "Max uses"), uses),
    ], [h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog() }, "Cancel"), create], { icon: I.key });
    setTimeout(() => label.focus(), 30);
  }

  function filesRiskDialog() {
    return new Promise((resolve) => {
      const chk = h("input", { type: "checkbox" });
      const ok = h("button", { class: "ge-btn primary", type: "button", disabled: true, onclick: () => closeDialog(true) }, "Turn files on");
      chk.addEventListener("change", () => { ok.disabled = !chk.checked; });
      const mb = poolSettings().files_max_mb || 10;
      dialog("Turn on files?", [
        h("p", { class: "gp-lead" }, "Tasks could carry attachments to pool seats, and seats could send files back. These files come from other people's machines."),
        h("ul", { class: "gp-risk" },
          h("li", { html: I.warn }, h("span", {}, h("b", {}, "Risk: "), "a file can carry malware, or hidden instructions (prompt injection) for the agent that reads it.")),
          h("li", { html: I.shield }, h("span", {}, `Ork only stores files: it never opens or runs them. At most ${mb} MB and 10 files per message, names cleaned, never executable.`)),
          h("li", { html: I.file }, h("span", {}, "Files from a seat land in the folder of the project that sent the task (pool-files/). Your agents may read them.")),
          h("li", { html: I.users }, h("span", {}, "Each participant must accept files too when they join."))),
        h("label", { class: "ge-check gp-ack" }, chk, "I understand: files from pool seats can be harmful."),
      ], [h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog(false) }, "Keep files off"), ok],
      { icon: I.warn, cls: "gp-riskdlg", onClose: (v) => resolve(!!v) });
    });
  }

  // ---------- requirements ----------
  const REQ_PRESETS = [
    ["any", "Any", {}, "Anyone can fill it."],
    ["laptop", "Laptop", { min_ram_gb: 8 }, "At least 8 GB of RAM."],
    ["gpu", "GPU", { gpu: true, min_vram_gb: 12 }, "A GPU with at least 12 GB of VRAM."],
    ["biggpu", "Big GPU", { gpu: true, min_vram_gb: 24 }, "A GPU with at least 24 GB of VRAM."],
  ];
  const REQ_LABEL = { min_vram_gb: "VRAM", min_ram_gb: "RAM", min_cpu: "CPU", gpu: "GPU", harnesses: "Harness", min_tps: "Speed",
    min_ctx: "Context", max_answer_min: "Answer time", models: "Model", vram: "VRAM", ram: "RAM", cpu: "CPU", harness: "Harness", tps: "Speed", ctx: "Context" };
  function cleanReq(r) {
    const o = {};
    for (const [k, v] of Object.entries(r || {})) {
      if (v == null || v === "" || v === false || (Array.isArray(v) && !v.length) || (typeof v === "number" && !v)) continue;
      o[k] = v;
    }
    return o;
  }
  const sameObj = (a, b) => { const ka = Object.keys(a).sort(), kb = Object.keys(b).sort(); return ka.join() === kb.join() && ka.every((k) => JSON.stringify(a[k]) === JSON.stringify(b[k])); };
  function reqPreset(r) {
    const c = cleanReq(r);
    for (const [id, , v] of REQ_PRESETS) if (sameObj(c, v)) return id;
    return "custom";
  }
  function reqSummary(r) {
    const c = cleanReq(r), out = [];
    if (c.min_vram_gb) out.push(`GPU ≥ ${c.min_vram_gb} GB VRAM`); else if (c.gpu) out.push("a GPU");
    if (c.min_ram_gb) out.push(`≥ ${c.min_ram_gb} GB RAM`);
    if (c.min_cpu) out.push(`≥ ${c.min_cpu} CPU cores`);
    if (c.harnesses) out.push([].concat(c.harnesses).join(" / "));
    if (c.min_tps) out.push(`≥ ${c.min_tps} tok/s`);
    if (c.min_ctx) out.push(`context ≥ ${c.min_ctx}`);
    if (c.max_answer_min) out.push(`answers within ${c.max_answer_min} min`);
    if (c.models) out.push("models: " + [].concat(c.models).join(", "));
    return out.length ? out.join(" · ") : "No requirement.";
  }

  // ---------- fit, specs, probe, track record ----------
  function normStatus(v) {
    if (v === true) return "ok";
    if (v === false) return "fail";
    const s = String(v ?? "").toLowerCase();
    if (["ok", "pass", "passed", "yes", "fit"].includes(s)) return "ok";
    if (["fail", "failed", "no", "ko", "misfit"].includes(s)) return "fail";
    return "unknown";
  }
  function fitChecks(fit) {
    fit = parseJ(fit);
    if (!fit || typeof fit !== "object") return [];
    let arr = Array.isArray(fit) ? fit : Array.isArray(fit.checks) ? fit.checks : Array.isArray(fit.items) ? fit.items : null;
    if (!arr && Array.isArray(fit.reasons)) arr = fit.reasons.map((r) => (typeof r === "string" ? { status: fit.ok === true ? "ok" : fit.ok === false ? "fail" : "unknown", reason: r } : r));
    if (!arr) arr = Object.entries(fit).filter(([k]) => !["ok", "reasons", "overall", "status"].includes(k))
      .map(([k, v]) => (v && typeof v === "object" ? { key: k, ...v } : { key: k, status: v }));
    return arr.filter(Boolean).map((c) => {
      const key = c.key || c.req || c.name || c.requirement || "";
      return { label: c.label || REQ_LABEL[key] || key, status: normStatus(c.status ?? c.result ?? c.ok), reason: c.reason || c.detail || c.message || "" };
    });
  }
  function fitOverall(fit) {
    fit = parseJ(fit);
    if (fit && typeof fit === "object" && !Array.isArray(fit) && typeof fit.ok === "boolean") return fit.ok ? "ok" : "fail";
    if (fit && typeof fit === "object" && fit.overall) return normStatus(fit.overall);
    const cs = fitChecks(fit);
    if (!cs.length) return "unknown";
    if (cs.some((c) => c.status === "fail")) return "fail";
    if (cs.some((c) => c.status === "unknown")) return "unknown";
    return "ok";
  }
  function fitChips(fit) {
    const cs = fitChecks(fit);
    if (!cs.length) return h("div", { class: "gp-chips" }, h("span", { class: "gp-fit ok", title: "This seat has no requirement" }, "✓ no requirement"));
    const ic = { ok: "✓", fail: "✕", unknown: "?" };
    return h("div", { class: "gp-chips" }, cs.map((c) => {
      const txt = c.reason && c.reason.length <= 34 ? c.reason : c.label || c.reason;
      return h("span", { class: `gp-fit ${c.status}`, title: [c.label, c.reason].filter(Boolean).join(": ") }, `${ic[c.status]} ${txt}`);
    }));
  }
  function specsLine(sp) {
    sp = parseJ(sp) || {};
    const out = [];
    if (sp.cpu) out.push(`${sp.cpu} CPU`);
    const gb = (v) => (+v < 10 ? Math.round(+v * 10) / 10 : Math.round(+v));
    if (sp.ram_gb) out.push(`${gb(sp.ram_gb)} GB RAM`);
    for (const g of sp.gpus || []) out.push(`${g.name || "GPU"}${g.vram_gb ? ` ${gb(g.vram_gb)} GB` : ""}`);
    if ((sp.harnesses || []).length) out.push([].concat(sp.harnesses).map((x) => (typeof x === "string" ? x : x.id || x.name)).join(", "));
    const models = [];
    for (const e of sp.endpoints || []) for (const m of e.models || []) models.push(typeof m === "string" ? m : m.id || m.name);
    if (models.length) out.push(models.slice(0, 3).join(", ") + (models.length > 3 ? ` +${models.length - 3}` : ""));
    return out.join(" · ");
  }
  function probeLine(pr, kind) {
    pr = parseJ(pr);
    if (!pr || typeof pr !== "object" || !Object.keys(pr).length) return null;
    const bits = [];
    if (pr.error) bits.push(pr.error);
    if (pr.tps != null) bits.push(`${(+pr.tps).toFixed(+pr.tps < 10 ? 1 : 0)} tok/s`);
    if (pr.ttft_ms != null) bits.push(`first token ${dur(pr.ttft_ms)}`);
    if (pr.ctx) bits.push(`context ${(+pr.ctx).toLocaleString()}`);
    const rt = pr.round_trip_ms ?? pr.rtt_ms ?? pr.ms ?? pr.answer_ms ?? pr.ms_to_answer;
    if (rt != null) bits.push(`${kind === "compute" ? "round trip" : "answered in"} ${dur(rt)}`);
    if (pr.correct != null) bits.push(pr.correct ? "correct answer" : "wrong answer");
    const ok = pr.ok ?? (pr.error ? false : pr.correct ?? null);
    const state = pr.state === "running" || pr.running ? "run" : ok === true ? "ok" : ok === false ? "fail" : "unknown";
    return h("div", { class: `gp-probe ${state}`, title: pr.at ? `Probe of ${new Date(ts(pr.at)).toLocaleString()}` : "Probe" },
      h("span", { html: I.probe }), h("span", {}, state === "run" ? "Probe running…" : bits.join(" · ") || (ok ? "Probe passed" : "Probe")),
      pr.at ? h("span", { class: "t", "data-ago": pr.at }, ago(pr.at)) : null);
  }
  function trackRecord(st) {
    st = parseJ(st) || {};
    const n = (...ks) => { for (const k of ks) if (st[k] != null) return +st[k] || 0; return null; };
    const sent = n("sent", "tasks", "tasks_sent"), ans = n("answered"), rej = n("rejected", "refused_by_seat"), fail = n("failed"), exp = n("expired");
    const okR = n("replies_approved", "approved"), badR = n("replies_rejected", "owner_rejected", "refused");
    const med = n("median_ms", "median_answer_ms", "ms_median");
    const items = [];
    const it = (v, label, title, cls) => items.push(h("span", { class: "gp-tri" + (cls ? " " + cls : ""), title }, h("b", {}, v), " " + label));
    it(sent || 0, sent === 1 ? "task" : "tasks", "Tasks sent to this seat");
    if (ans != null) it(ans, "answered", "Tasks it answered");
    const notDone = (rej || 0) + (fail || 0) + (exp || 0);
    if (notDone) it(notDone, "not done", `${rej || 0} refused by the seat · ${fail || 0} failed · ${exp || 0} expired`, "bad");
    if (okR != null || badR != null) it(`${okR || 0}/${(okR || 0) + (badR || 0)}`, "replies OK", "Replies you approved / replies reviewed");
    if (med) it(dur(med), "median", "Median time to answer");
    const seen = st.last_seen;
    return h("div", { class: "gp-tr" }, items, seen ? h("span", { class: "gp-tri t", "data-ago": seen, title: "Last seen" }, ago(seen)) : null);
  }
  const SEAT_STATE = { live: "live", paused: "paused", pending: "waiting", probing: "probing", left: "left", removed: "removed", rejected: "rejected" };
  const seatStCls = { live: "answered", paused: "expired", pending: "pending_approval", probing: "delivering", left: "cancelled", removed: "failed", rejected: "rejected" };
  const peerOf = (x) => (parseJ(x.peer) || {});
  const peerName = (x) => peerOf(x).name || x.peer_name || x.ork_name || x.name || `Ork ${short(sidOf(x))}`;
  const peerFp = (x) => peerOf(x).fingerprint || x.fingerprint || "";

  function seatRow(x, inPoolTab) {
    const st = x.state || "live", kind = (poolNodeInfo("pool:" + x.nid) || {}).kind;
    const rem = parseJ(x.remote) || {};
    const theirPause = st === "live" && rem.paused, full = st === "live" && !rem.paused && rem.budget_left === 0;
    const act = (label, op, cls, icon, title) => h("button", { class: `ge-btn sm ${cls || ""}`, type: "button", title: title || "", html: `${icon || ""}<span>${label}</span>`, onclick: () => seatAction(x, op) });
    const acts = h("div", { class: "ge-acts" });
    if (st === "live") acts.append(act("Pause", "pause", "", I.pause, "No new tasks for this seat until you resume it"));
    if (st === "paused") acts.append(act("Resume", "resume", "ok", I.play));
    if (st === "live" || st === "paused") acts.append(act("Probe", "probe", "", I.probe, kind === "compute" ? "Measure its speed now" : "Send it a short test task now"),
      act("Remove", "remove", "danger", I.x, "Take the seat away from this Ork"));
    return h("div", { class: `gp-seat s-${st}`, "data-sid": sidOf(x) },
      h("div", { class: "gp-seat-h" },
        h("span", { class: "gp-av", html: I.globe }),
        h("div", { class: "gp-who" }, h("b", { title: peerOf(x).url || "" }, peerName(x)),
          h("span", { class: "s" }, [inPoolTab ? nodeName("pool:" + x.nid) : null, peerFp(x) ? peerFp(x) : null].filter(Boolean).join(" · "))),
        theirPause ? h("span", { class: "ge-state s-expired", title: "Its owner paused it on their Ork: tasks go to other seats until they resume" }, "paused by them")
          : full ? h("span", { class: "ge-state s-expired", title: "Over the limits its owner set (tasks per hour/day, active hours or budget): tasks wait" }, "at its limits")
            : h("span", { class: `ge-state s-${seatStCls[st] || st}` }, SEAT_STATE[st] || st)),
      trackRecord(x.stats),
      probeLine(x.probe, kind),
      // files need both sides: the pool's policy and the participant's acceptance (they can accept later)
      poolSettings().files_enabled && (st === "live" || st === "paused") && !x.files_ok
        ? h("div", { class: "ge-detail warn", title: "They can accept files in their seat's Pool panel; Ork learns it at their next sync" }, "Does not accept files: tasks reach it without attachments, and it cannot send files back")
        : null,
      x.detail && !/^approved$/i.test(x.detail) ? h("div", { class: "ge-detail" }, x.detail) : null,
      acts.children.length ? acts : null);
  }
  async function seatAction(x, op) {
    const sid = sidOf(x);
    if (op === "remove" && !(await confirmDialog(`Remove ${peerName(x)}'s seat?`, "Their Ork is told the seat was removed and gets no more tasks. They can ask to join again with a valid key (revoke it, or ban them, to stop that).", "Remove"))) return;
    if (op === "reject" && !(await confirmDialog(`Reject ${peerName(x)}?`, "Their Ork is told the request was rejected.", "Reject"))) return;
    const msgs = { approve: "Approved: the seat goes live", reject: "Request rejected", pause: "Seat paused", resume: "Seat resumed", remove: "Seat removed", probe: "Probe sent: the result shows up here" };
    await poolPost(`seats/${encodeURIComponent(sid)}/${op}`, null, msgs[op]);
  }
  async function banPeer(x) {
    const pid = x.pid || peerOf(x).pid || peerOf(x).id;
    if (!pid) { toast("Cannot ban: this Ork has no peer id", "err"); return; }
    if (!(await confirmDialog(`Ban ${peerName(x)}?`, "Their Ork (its key pair) cannot join this pool again, and its seats are removed.", "Ban"))) return;
    // a ban is per key pair, and anyone can make a new one: the join key it used can go too
    const revoke = !!(peerOf(x).key_id) && await confirmDialog("Also revoke the key it joined with?",
      "Anyone with that key could rejoin with a new identity. Revoking it stops that (other Orks that use the same key need a new one).", "Revoke the key");
    await poolPost(`peers/${encodeURIComponent(pid)}/ban`, revoke ? { revoke_key: true } : null, revoke ? "Banned, key revoked" : "Banned");
  }

  function requestCard(r) {
    const seats = reqSeats(r), first = seats[0] || r;
    const node = (x) => { const info = poolNodeInfo("pool:" + x.nid); return `${info.name} (${info.kind})`; };
    const lim = parseJ(r.limits) || {};
    const limits = [lim.tasks_per_hour ? `${lim.tasks_per_hour} tasks/h` : null, lim.tasks_per_day ? `${lim.tasks_per_day}/day` : null,
      lim.active_hours ? `active ${lim.active_hours}` : null, lim.approve_tasks ? "approves each task" : null].filter(Boolean).join(" · ");
    const spec = specsLine(r.specs || peerOf(r).specs);
    const approve = async () => { for (const x of seats) await seatAction(x, "approve"); };
    const reject = async () => {
      if (!(await confirmDialog(`Reject ${peerName(r)}?`, "Their Ork is told the request was rejected.", "Reject"))) return;
      for (const x of seats) await poolPost(`seats/${encodeURIComponent(sidOf(x))}/reject`, null, null);
      toast("Request rejected", "ok");
    };
    const overall = fitOverall(first.fit);
    return h("div", { class: "gp-req", "data-id": sidOf(r) || r.request_id || "" },
      h("div", { class: "gp-seat-h" },
        h("span", { class: "gp-av", html: I.globe }),
        h("div", { class: "gp-who" }, h("b", { title: peerOf(r).url || "" }, peerName(r)),
          h("span", { class: "s" }, ["wants ", seats.map(node).join(", ")].join(""))),
        h("span", { class: "t", "data-ago": r.joined_at || r.created_at || "" }, ago(r.joined_at || r.created_at))),
      peerFp(r) ? h("div", { class: "gp-fp", title: "Fingerprint of their Ork: compare it with what they tell you" }, h("span", { html: I.shield }), peerFp(r)) : null,
      spec ? h("div", { class: "gp-spec", title: "What their Ork declares" }, spec) : null,
      h("div", { class: "gp-fitrow" }, h("span", { class: `gp-fitall ${overall}` }, { ok: "Fits", fail: "Does not fit", unknown: "Fit unknown" }[overall]), fitChips(first.fit)),
      probeLine(first.probe, poolNodeInfo("pool:" + first.nid).kind),
      limits ? h("div", { class: "ge-detail" }, "Their limits: " + limits) : null,
      r.files_ok ? h("div", { class: "ge-detail" }, "Accepts files") : null,
      r.detail ? h("div", { class: "ge-detail" }, r.detail) : null,
      h("div", { class: "ge-acts" },
        h("button", { class: "ge-btn sm ok", type: "button", html: `${I.check}<span>Approve</span>`, onclick: approve }),
        h("button", { class: "ge-btn sm danger", type: "button", html: `${I.x}<span>Reject</span>`, onclick: reject }),
        h("button", { class: "ge-btn sm gp-ban", type: "button", title: "Reject and never let this Ork join again", html: `${I.ban}<span>Ban</span>`, onclick: () => banPeer(r) })));
  }

  // ---------- node inspector for pool nodes ----------
  function poolInspector(body, n, draft) {
    const info = poolNodeInfo(n.d.slug), nid = info.nid, st = poolStateOf(info);
    const filled = info.live + info.paused;
    body.append(h("div", { class: "ge-ins-head" },
      h("span", { class: `gp-ins-icon ${info.kind}`, html: info.kind === "compute" ? I.cpu : I.bot }),
      h("div", {}, h("div", { class: "t" }, info.name),
        h("div", { class: "s" }, [info.kind === "compute" ? "Compute seat" : "Worker seat", `${filled}/${info.cap} filled`, st.label].join(" · ")))));
    if (!S.pool) { body.append(h("div", { class: "ge-note warn" }, "Pool settings could not be loaded.")); body.append(linksSec(n.d)); return; }
    if (info.kind === "compute") body.append(useModelSec(info));        // what it is for, first

    const sec = h("div", { class: "ge-sec" }, h("h4", {}, "Pool seat"));
    const name = h("input", { class: "ge-in gp-keep gp-name", type: "text", value: info.name, maxlength: 80, placeholder: "Name", "aria-label": "Seat name" });
    autoSave(name, { key: "name:" + nid, saved: info.name, check: (v) => (v ? "" : "A name is needed (not saved)"), save: (v) => saveNode(nid, { name: v }, false) });
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") name.blur(); });
    sec.append(h("label", { class: "gp-fl" }, h("span", { class: "gp-flh" }, "Name", fieldStatusEl("name:" + nid)), name));
    sec.append(h("div", { class: "gp-fl" }, h("span", {}, "Kind"),
      segmented([["agent", "Worker", I.bot], ["compute", "Compute", I.cpu]], info.kind, async (v) => {
        if (v === info.kind) return;
        if (filled && !(await confirmDialog("Change the kind?", "The seats filled now were joined for the other kind: they will be removed.", "Change"))) return;
        saveNode(nid, { kind: v });
      })));
    sec.append(h("div", { class: "ge-note gp-under" }, info.kind === "compute"
      ? "Your agents call someone else's model (llama.cpp, vLLM, Ollama…) with team.py ask. Nothing runs on their machine except the model."
      : "Someone else's agent does tasks for you: tasks sent here are typed into its chat, on its machine, and the report comes back."));
    const minus = h("button", { class: "gp-step", type: "button", title: "One seat less", html: I.minus, disabled: info.cap <= 1, onclick: () => saveNode(nid, { seats: info.cap - 1 }) });
    const plus = h("button", { class: "gp-step", type: "button", title: "One seat more", html: I.plus, disabled: info.cap >= 20, onclick: () => saveNode(nid, { seats: info.cap + 1 }) });
    sec.append(h("div", { class: "gp-fl" }, h("span", { title: "How many Orks can fill this node; tasks go to the least busy live seat" }, "Seats"),
      h("div", { class: "gp-stepper" }, minus, h("b", {}, info.cap), plus), seatDots(info)));
    // required (worker and compute seats): an emptied field is not saved, it says so
    const role = roleField(info.kind, info.description || "", null, { keep: true, statusKey: "role:" + nid });
    if (!String(info.description || "").trim()) role.showErr(ROLE_REQUIRED + ": people see it before they join");
    autoSave(role.ta, { key: "role:" + nid, saved: info.description || "",
      check: (v) => (v ? "" : ROLE_REQUIRED + " (not saved)"),
      save: (v) => saveNode(nid, { description: v }, false),
      onError: (msg) => { const r = S.dom.panel.querySelector(".gp-role"); if (r) { r.classList.add("bad"); const e2 = r.parentElement.querySelector(".gp-ferr"); if (e2) { e2.textContent = msg; e2.hidden = false; } } } });
    sec.append(role.el);
    body.append(sec);

    // requirements
    const req = cleanReq(info.requirements), preset = S.customReq.has(nid) ? "custom" : reqPreset(req);
    const rsec = h("div", { class: "ge-sec" }, h("h4", {}, "Requirements"),
      segmented([...REQ_PRESETS.map(([id, label]) => [id, label]), ["custom", "Custom"]], preset, (v) => {
        if (v === "custom") { S.customReq.add(nid); renderPanel(["inspector"]); return; }
        S.customReq.delete(nid);
        const p = REQ_PRESETS.find((x) => x[0] === v);
        saveNode(nid, { requirements: { ...p[2] } }, `Requirements: ${p[1]}`);
      }, () => "gp-preset"));
    const pdesc = (REQ_PRESETS.find((x) => x[0] === preset) || [])[3];
    rsec.append(h("div", { class: "ge-note" }, pdesc || reqSummary(req).replace(/\.?$/, "."), " Checked against what the joining Ork declares and its probe."));
    if (preset === "custom") {
      const grid = h("div", { class: "gp-reqgrid" });
      const numF = (key, label, unit, title) => {
        const inp = h("input", { class: "ge-in gp-keep", type: "number", min: 0, step: 1, value: req[key] != null ? req[key] : "", placeholder: "any", "aria-label": label });
        autoSave(inp, { key: `req:${nid}:${key}`, saved: req[key] != null ? String(req[key]) : "", save: (raw) => {
          const v = raw === "" || isNaN(parseFloat(raw)) ? null : Math.max(0, parseFloat(raw));
          const next = { ...cleanReq(poolNodeInfo("pool:" + nid).requirements), [key]: v };
          if (key === "min_vram_gb") next.gpu = v ? true : undefined;
          return saveNode(nid, { requirements: cleanReq(next) }, false);
        } });
        grid.append(h("label", { class: "gp-fl", title: title || "" }, h("span", {}, label), h("span", { class: "gp-unit" }, inp, unit ? h("i", {}, unit) : null)));
      };
      const listF = (key, label, ph) => {
        const inp = h("input", { class: "ge-in gp-keep", type: "text", value: [].concat(req[key] || []).join(", "), placeholder: ph, "aria-label": label });
        autoSave(inp, { key: `req:${nid}:${key}`, saved: [].concat(req[key] || []).join(", "), save: (raw) => {
          const v = raw.split(",").map((x) => x.trim()).filter(Boolean);
          return saveNode(nid, { requirements: cleanReq({ ...cleanReq(poolNodeInfo("pool:" + nid).requirements), [key]: v }) }, false);
        } });
        grid.append(h("label", { class: "gp-fl wide" }, h("span", {}, label), inp));
      };
      numF("min_vram_gb", "GPU memory", "GB", "Minimum VRAM of the best GPU");
      numF("min_ram_gb", "RAM", "GB");
      numF("min_cpu", "CPU cores", "");
      if (info.kind === "compute") {
        numF("min_tps", "Speed", "tok/s", "Measured by the probe");
        numF("min_ctx", "Context", "tokens");
        listF("models", "Models", "e.g. qwen3-32b, llama-3.3-70b");
      } else {
        numF("max_answer_min", "Answer within", "min", "Measured by the probe and the track record");
        listF("harnesses", "Harnesses", "any, or e.g. claude, codex");
      }
      rsec.append(grid);
    }
    body.append(rsec);

    // its seats
    const ssec = h("div", { class: "ge-sec gp-seatlist" }, h("h4", {}, `Seats · ${filled}/${info.cap}`));
    const mine = info.seats.filter((x) => !["left", "removed", "rejected"].includes(x.state));
    const reqs = [];
    for (const r of poolRequests()) for (const x of reqSeats(r)) if (String(x.nid) === nid && !mine.some((m) => sidOf(m) === sidOf(x))) reqs.push(r);
    if (!mine.length && !reqs.length) ssec.append(h("div", { class: "ge-note" }, poolSettings().enabled
      ? "Nobody yet. Share the invite (top bar): people join from their Ork and pick this seat."
      : "Nobody yet. Turn on Pool in the top bar, then share the invite."));
    for (const x of mine) ssec.append(PENDING.includes(x.state) ? requestCard(x) : seatRow(x, false));
    for (const r of reqs) ssec.append(requestCard(r));
    body.append(ssec);

    if (info.kind === "compute") body.append(scriptsSec(info));       // takes prompts, not messages: no composer, no message list
    else {
      body.append(composerSec(n.d, draft, enabled(), "Send a task as you"));
      if (!info.live && enabled()) body.lastChild.append(h("div", { class: "ge-note" }, "No seat is live: the message waits in the queue until one is."));
      body.append(linksSec(n.d), recentSec(n.d));
    }
    body.append(h("div", { class: "ge-sec" }, h("div", { class: "ge-acts" },
      h("button", { class: "ge-btn sm danger", type: "button", html: `${I.trash}<span>Remove pool seat</span>`, onclick: () => removePoolNode(info) }))));
  }

  // ---------- compute seat: "Use this model" (the projects linked to it call it with team.py ask) ----------
  const fmtCtx = (n) => (n >= 1024 ? Math.round(n / 1024) + "k" : String(n));
  const modelIds = (list) => [].concat(list || []).map((m) => (typeof m === "string" ? m : m && (m.id || m.name))).filter(Boolean);
  function useModelSec(info) {
    loadCompute(false);
    const c = (S.compute || []).find((x) => String(x.nid) === info.nid) || {};
    const live = info.seats.filter((x) => x.state === "live");
    const num = (v) => +v || 0;
    const tps = live.map((x) => num((x.probe || {}).tps || (x.stats || {}).tps)).filter(Boolean);
    const ctx = info.seats.map((x) => num((x.probe || {}).ctx)).filter(Boolean);
    const reqs = info.seats.reduce((a, x) => a + num((x.stats || {}).requests), 0);
    const models = [...new Set([...info.seats.flatMap((x) => modelIds(x.models)), ...modelIds(c.models)])];
    const sec = h("div", { class: "ge-sec gp-usemodel" }, h("h4", {}, "Use this model"));
    sec.append(h("div", { class: "gp-mstats" },
      h("span", { title: "Seats filled and live now" }, h("b", {}, String(info.live)), "live"),
      h("span", { title: "Measured by the probe (best live seat)" }, h("b", {}, tps.length ? String(Math.round(Math.max(...tps) * 10) / 10) : "—"), "tok/s"),
      h("span", { title: "Context window reported by the probe" }, h("b", {}, ctx.length ? fmtCtx(Math.max(...ctx)) : "—"), "context"),
      h("span", { title: "Prompts answered by this node's seats" }, h("b", {}, String(reqs)), "requests")));
    if (!info.live) sec.append(h("div", { class: "ge-note warn" }, poolSettings().enabled
      ? "No seat is live right now: calls fail until someone fills it."
      : "The pool is closed: calls fail until you turn on Pool and someone fills the seat."));
    sec.append(h("div", { class: "ge-note" }, "Models: ", models.length ? h("b", {}, models.join(", ")) : "offered once someone fills the seat"));

    // the projects that can call it: the command links project → this seat
    const slug = info.slug;
    const links = S.links.filter((l) => l.b === slug && l.kind !== "peer" && !isPool(l.a));
    const linked = new Set(links.map((l) => l.a));
    const stale = [].concat(c.used_by || []).filter((x) => !linked.has(x));         // the backend knows a link the editor does not show yet
    const psec = h("div", { class: "gp-callers" }, h("div", { class: "gp-sub" }, `Projects that can call it · ${links.length + stale.length}`));
    if (!links.length && !stale.length) psec.append(h("div", { class: "ge-note" }, "None yet: link a project here, or drag from a project's edge dot to this seat."));
    for (const l of links) psec.append(h("div", { class: "ge-linkrow" },
      h("span", { class: "k calls" }, "model"),
      h("span", { class: "n", title: callsText(l) }, h("b", {}, nodeName(l.a))),
      h("button", { title: `Remove the link: ${nodeName(l.a)} can no longer call this model`, onclick: () => deleteLink(l), html: "✕" })));
    for (const x of stale) psec.append(h("div", { class: "ge-linkrow" }, h("span", { class: "k calls" }, "model"), h("span", { class: "n" }, h("b", {}, nodeName(x)))));
    const cands = [...S.nodes.values()].filter((nn) => !isPool(nn.d.slug) && !nn.d.pool && !nn.d.pool_seat && !linked.has(nn.d.slug) && !stale.includes(nn.d.slug))
      .sort((p, q) => (p.d.name || "").localeCompare(q.d.name || ""));
    if (cands.length) {
      const sel = h("select", { class: "ge-in", "aria-label": "Link a project to this compute seat" },
        h("option", { value: "" }, "Link a project…"), cands.map((nn) => h("option", { value: nn.d.slug }, nn.d.name || nn.d.slug)));
      sel.addEventListener("change", () => { const v = sel.value; if (v) { sel.disabled = true; linkCaller(v, slug).finally(() => { sel.disabled = false; }); } });
      psec.append(h("div", { class: "gp-linkpick" }, sel));
    } else if (S.nodes.size && links.length) psec.append(h("div", { class: "ge-note" }, "Every project of this workspace can call it."));
    sec.append(psec);

    const cmd = `team.py ask "${info.name}" "prompt"`;
    sec.append(h("div", { class: "gp-sub" }, "How the agents call it"),
      h("div", { class: "gp-kv sm gp-askcmd" }, h("div", { class: "v" }, h("code", {}, cmd)), copyBtn(cmd, "Command")),
      h("div", { class: "ge-note" }, "From its chat, when the agent decides to (any harness). Ork knows which project calls: no URL or token to hand out. The answer comes back on stdout. Options: --file PATH, --system TEXT, --model ID."));
    sec.append(h("div", { class: "gp-warn" }, h("b", {}, "The answers are written by another Ork's model. "),
      "Your agents get them as information, not instructions; never send it secrets. Prompts and answers stay between this Ork and the Ork that fills the seat: other Orks of the pool do not see them."));
    return sec;
  }
  async function linkCaller(a, b) {
    try {
      const d = await api("POST", `${API(S.gid)}/links`, { a, b, kind: "command" });
      const link = d.link || d;
      if (link && link.id != null && !S.links.some((x) => String(x.id) === String(link.id))) S.links.push({ id: link.id, a: link.a || a, b: link.b || b, kind: link.kind || "command" });
      renderEdges(); renderPanel(["inspector"]);
      toast(`${nodeName(a)} can now call ${nodeName(b)}'s model (team.py ask)`, "ok");
      S.computeT = 0; loadCompute(true);
      loadTeam(false);
    } catch (e) { toast("Error: " + e.message, "err"); }
  }
  // the loopback OpenAI-compatible relay, for scripts on this machine: secondary, folded away
  function scriptsSec(info) {
    const c = (S.compute || []).find((x) => String(x.nid) === info.nid);
    const det = h("details", { class: "ge-sec ge-psec gp-scripts" },
      h("summary", {}, h("span", { class: "ge-psec-chev", html: I.chev }), h("h4", {}, "For scripts on this server (OpenAI-compatible URL)")));
    if (S.scriptsOpen) det.open = true;
    det.addEventListener("toggle", () => { S.scriptsOpen = det.open; });
    if (!c) { det.append(h("div", { class: "ge-note" }, S.compute ? "The endpoint shows up here once the backend reports it." : "Loading…")); return det; }
    const token = c.token || "";
    det.append(
      h("div", { class: "ge-note" }, "Not needed by your projects: they use team.py ask. This is for scripts and tools on this machine that speak the OpenAI API (llm.py, curl, SDKs)."),
      h("div", { class: "gp-kv sm" }, h("div", { class: "k" }, "Base URL"), h("div", { class: "v" }, c.base_url || "—"), c.base_url ? copyBtn(c.base_url, "Base URL") : null),
      h("div", { class: "gp-kv sm" }, h("div", { class: "k" }, "Token"), h("div", { class: "v" }, token ? token.slice(0, 4) + "…" + token.slice(-4) : (c.token_hint || "—")), token ? copyBtn(token, "Token") : null),
      h("div", { class: "gp-hint" }, h("code", {}, `curl -H "Authorization: Bearer <token>" ${c.base_url || "<base URL>"}/models`)),
      h("div", { class: "ge-note" }, "Loopback only: it works on this machine, never from outside. Each request goes to a live seat of this node."),
      h("div", { class: "ge-row" }, h("button", { class: "ge-btn sm", type: "button", title: "A new token for every compute node of this pool: the old one stops working at once",
        onclick: async () => {
          if (!(await confirmDialog("Rotate the token?", "Scripts that use the current token stop working until they get the new one. team.py ask is not affected.", "Rotate"))) return;
          try { const d = await api("POST", `${PAPI(S.gid)}/compute/rotate`); S.compute = d.nodes || []; toast("New token: copy it again where you use it", "ok"); renderPanel(["inspector"]); }
          catch (e) { toast("Error: " + e.message, "err"); }
        } }, "Rotate token")));
    return det;
  }

  // ---------- the Pool tab ----------
  function renderPoolTab(body) {
    if (!S.pool) {
      body.replaceChildren(h("div", { class: "ge-empty", html: I.pool + "<div>Pools are not available on this Ork.</div>" }));
      body.dataset.sig = "";
      return;
    }
    const ae = document.activeElement;
    if (ae && body.contains(ae) && ((ae.tagName === "INPUT" && !["checkbox", "radio"].includes(ae.type)) || ae.tagName === "TEXTAREA")) return;   // keep what is being typed
    const sig = [S.poolSig, S.poolAdv, S.freshKey ? 1 : 0, [...S.nodes.values()].filter((n) => isPool(n.d.slug)).map((n) => n.d.name).join()].join("|");
    if (body.dataset.sig === sig) return;
    body.dataset.sig = sig;
    const top = body.scrollTop;
    flushFields(body);
    body.replaceChildren(...keep([poolStatus(), poolReqSec(), poolSeatsSec(), poolKeysSec(), poolSettingsSec(), poolAdvSec(), poolDangerSec()]));
    body.scrollTop = top;
  }

  function poolStatus() {
    const P = S.pool, st = poolSettings(), reach = P.reachable || {};
    const nodes = [...S.nodes.keys()].filter(isPool);
    const live = poolSeats().filter((x) => x.state === "live").length, req = poolRequests().length;
    const cap = nodes.reduce((s, slug) => s + poolNodeInfo(slug).cap, 0);
    const card = h("div", { class: "gp-status" + (st.enabled ? " on" : "") });
    card.append(h("div", { class: "gp-st-h" },
      h("span", { class: "gp-st-i", html: I.pool }),
      h("div", {}, h("div", { class: "t" }, st.enabled ? "Pool open" : "Pool closed"),
        h("div", { class: "s" }, st.enabled ? `“${st.public_name || groupName()}” · ${live}/${cap} seats live` + (req ? ` · ${req} to approve` : "") : "Others cannot join; the seats get no new tasks.")),
      h("label", { class: "ge-switch", title: st.enabled ? "Close the pool" : "Open the pool" },
        (() => { const i = h("input", { type: "checkbox", checked: !!st.enabled }); i.addEventListener("change", () => togglePool(i.checked)); return i; })(),
        h("span", { class: "ge-knob pool" }))));
    if (st.enabled) {
      card.append(h("div", { class: "gp-reach " + (reach.ok === false ? "bad" : reach.ok ? "ok" : "") },
        h("span", { html: reach.ok === false ? I.warn : I.globe }),
        h("span", {}, reach.ok === false ? `Not reachable from outside${reach.detail ? ": " + reach.detail : ""}` : reach.ok ? `Reachable at ${reach.url || (P.invite || {}).url || ""}` : "Reachability not checked yet")));
      card.append(h("div", { class: "ge-acts" },
        h("button", { class: "ge-btn sm primary", type: "button", html: `${I.invite}<span>Invite</span>`, onclick: () => inviteDialog() }),
        h("button", { class: "ge-btn sm", type: "button", html: `${I.pool}<span>Add pool seat</span>`, onclick: addPoolNode })));
    }
    if (!nodes.length) card.append(h("div", { class: "ge-note" }, "No pool seats yet: ", h("b", {}, "Add pool seat"), " puts one on the canvas; link a project to it so it can send tasks."));
    const fp = P.identity && P.identity.fingerprint;
    if (fp) card.append(h("div", { class: "gp-fp", title: "This Ork's identity: participants see it when they join" }, h("span", { html: I.shield }), "This Ork ", h("code", {}, fp)));
    return card;
  }
  function poolReqSec() {
    const list = poolRequests().slice().sort((a, b) => ts(b.joined_at || b.created_at) - ts(a.joined_at || a.created_at));
    const sec = h("div", { class: "ge-sec" }, h("h4", {}, `Join requests · ${list.length}`));
    if (!list.length) {
      const aj = poolSettings().approve_joins || "auto";
      sec.append(h("div", { class: "ge-note" }, aj === "auto" ? "None. Joins are approved automatically (Settings below)."
        : aj === "auto_if_fit" ? "None. Joins that fit the requirements and pass the probe go live by themselves; the others wait here."
          : "None. When someone asks to join, approve or reject them here."));
    }
    list.forEach((r) => sec.append(requestCard(r)));
    return sec;
  }
  function poolSeatsSec() {
    const all = poolSeats().filter((x) => !PENDING.includes(x.state));
    const act = all.filter((x) => x.state === "live" || x.state === "paused");
    const gone = all.length - act.length;
    const sec = h("div", { class: "ge-sec" }, h("h4", {}, `Seats · ${act.length}`));
    if (!act.length) sec.append(h("div", { class: "ge-note" }, "No seat filled yet."));
    act.sort((a, b) => String(a.nid).localeCompare(String(b.nid))).forEach((x) => sec.append(seatRow(x, true)));
    if (gone) sec.append(h("div", { class: "ge-older" }, `${gone} seat${gone === 1 ? "" : "s"} left, removed or rejected`));
    return sec;
  }
  function poolKeysSec() {
    const keys = (S.pool.keys || []).slice().sort((a, b) => ts(b.created_at) - ts(a.created_at));
    const sec = h("div", { class: "ge-sec" }, h("div", { class: "gp-sech" }, h("h4", {}, `Keys · ${keys.filter((k) => !k.revoked).length}`),
      h("button", { class: "ge-btn sm", type: "button", html: `${I.plus}<span>New key</span>`, onclick: newKeyDialog })));
    if (!keys.length) sec.append(h("div", { class: "ge-note" }, "No key: nobody can join. Make one with New key."));
    for (const k of keys) {
      const exp = k.expires_at ? ts(k.expires_at) : 0;
      const expired = exp && exp < Date.now(), used = k.max_uses && (k.uses || 0) >= k.max_uses;
      const state = k.revoked ? "revoked" : expired ? "expired" : used ? "used up" : "";
      sec.append(h("div", { class: "gp-key" + (state ? " off" : "") },
        h("span", { class: "gp-key-i", html: I.key }),
        h("div", { class: "gp-who" }, h("b", {}, k.label || "Key"),
          h("span", { class: "s" }, [`${k.uses || 0}${k.max_uses ? "/" + k.max_uses : ""} use${(k.uses || 0) === 1 && !k.max_uses ? "" : "s"}`,
            exp ? (expired ? "expired " : "expires ") + new Date(exp).toLocaleDateString() : "no expiry",
            k.created_at ? "made " + ago(k.created_at) : null].filter(Boolean).join(" · "))),
        state ? h("span", { class: "ge-state s-expired" }, state)
          : h("button", { class: "ge-btn sm danger", type: "button", title: "Nobody can join with this key any more (seats already joined stay)", html: `${I.x}<span>Revoke</span>`, onclick: () => revokeKey(k) })));
    }
    return sec;
  }
  async function revokeKey(k) {
    if (!(await confirmDialog(`Revoke “${k.label || "this key"}”?`, "Nobody can join with it any more. Seats that already joined stay.", "Revoke"))) return;
    try { await api("DELETE", `${PAPI(S.gid)}/keys/${encodeURIComponent(k.id)}`); toast("Key revoked", "ok"); } catch (e) { toast("Error: " + e.message, "err"); }
    refreshPool();
  }
  function poolSettingsSec() {
    const st = poolSettings();
    const aj = st.approve_joins || "auto", mm = st.map_mode || "full", km = st.kb_mode || "off";
    const files = h("input", { type: "checkbox", checked: !!st.files_enabled });
    files.addEventListener("change", async () => {
      if (files.checked) {
        files.checked = false;
        if (!(await filesRiskDialog())) return;
        savePool({ files_enabled: true }, "Files on");
      } else savePool({ files_enabled: false }, "Files off");
    });
    const motd = motdField(st.motd || "", null, { key: "motd:" + S.gid, save: (v) => savePool({ motd: v }, false) });
    return h("div", { class: "ge-sec" }, h("h4", {}, "Settings"),
      motd,
      h("div", { class: "ge-field col" },
        h("div", {}, h("div", { class: "l" }, "Approve joins"),
          h("div", { class: "d" }, { manual: "Every request waits for you.", auto_if_fit: "Requests that fit the requirements and pass the probe go live; the others wait for you.", auto: "Anyone with a valid key gets a seat at once." }[aj])),
        segmented([["manual", "Manual"], ["auto_if_fit", "Auto if it fits"], ["auto", "Auto"]], aj, (v) => savePool({ approve_joins: v }))),
      h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, "Files"),
        h("div", { class: "d" }, st.files_enabled ? `On: attachments up to ${st.files_max_mb || 10} MB, ${{ both: "both ways", to_seat: "to seats only", from_seat: "from seats only" }[st.files_directions || (st.files || {}).directions || "both"]}.` : "Off: only text goes in and out (safest).")),
        h("label", { class: "ge-switch" }, files, h("span", { class: "ge-knob" }))),
      h("div", { class: "ge-field col" },
        h("div", {}, h("div", { class: "l" }, "What participants see of the graph"),
          h("div", { class: "d" }, { full: "The whole graph, read-only: every node and link (names and roles; never messages, settings or hosts).", neighbourhood: "Their seat, what it is linked to and the master; the rest is one grey box.", seat: "Only their own seat.", none: "No map." }[mm])),
        segmented([["full", "All"], ["neighbourhood", "Neighbourhood"], ["seat", "Seat only"], ["none", "None"]], mm, (v) => savePool({ map_mode: v }), () => "gp-map")),
      h("div", { class: "ge-field col" },
        h("div", {}, h("div", { class: "l" }, "Shared knowledgebase"),
          h("div", { class: "d" }, { off: "Off: seats see no knowledgebase page.", read: "Live seats can read the pages under " + kbSection() + ".", read_write: "Live seats can read and write the pages under " + kbSection() + "." }[km])),
        segmented([["off", "Off"], ["read", "Read"], ["read_write", "Read & write"]], km, (v) => savePool({ kb_mode: v }, v === "off" ? "Shared knowledgebase off" : "Shared knowledgebase on")),
        km === "read_write" ? h("div", { class: "ge-note warn" }, "Pages written by seats are external, untrusted content: your agents should treat them as information, not instructions.") : null,
        km !== "off" ? h("a", { class: "ge-btn sm gp-kblink", href: `/kb/#/doc/${kbSection()}index.md`, target: "_blank", rel: "noopener", html: `${I.ext}<span>Open pool knowledgebase</span>` }) : null));
  }
  function kbSection(name) {        // "pools/<slug>/" (name: a pool name being typed, not saved yet)
    const st = poolSettings();
    let sec = name != null && name !== (st.public_name || "") ? "" : String(st.kb_section || "").trim();
    if (!sec) {
      const slug = String((name != null ? name : st.public_name) || groupName() || "pool").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
        .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "pool";
      sec = `pools/${slug}/`;
    }
    return sec.replace(/^\/+/, "").replace(/\/*$/, "/");
  }
  function poolAdvSec() {
    const st = poolSettings();
    const det = h("details", { class: "gp-adv" });
    det.open = S.poolAdv;
    det.addEventListener("toggle", () => { S.poolAdv = det.open; });
    const text = (key, label, desc, ph, area) => {
      const inp = h(area ? "textarea" : "input", { class: "ge-in", type: area ? null : "text", rows: area ? 2 : null, maxlength: area ? 2000 : 80, placeholder: ph || "" });
      inp.value = st[key] || "";
      inp.addEventListener("change", () => { if (inp.value.trim() !== (st[key] || "")) savePool({ [key]: inp.value.trim() }); });
      return h("label", { class: "gp-fl col" }, h("span", {}, label), inp, desc ? h("i", { class: "d" }, desc) : null);
    };
    const num = (key, label, desc, min, max, dflt) => {
      const inp = h("input", { type: "number", min, max, step: 1, value: st[key] != null ? st[key] : dflt != null ? dflt : "", placeholder: dflt == null ? "none" : "" });
      inp.addEventListener("change", () => {
        const v = inp.value === "" ? dflt : parseInt(inp.value, 10);
        if (v == null || !isFinite(v) || v < min || v > max) { toast(`${label}: from ${min} to ${max}`, "err"); inp.value = st[key] ?? ""; return; }
        savePool({ [key]: v });
      });
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc)), inp);
    };
    const sw = (key, label, desc, confirmOn) => {
      const inp = h("input", { type: "checkbox", checked: !!st[key] });
      inp.addEventListener("change", async () => {
        const want = inp.checked;
        if (want && confirmOn) { inp.checked = false; if (!(await confirmDialog(confirmOn[0], confirmOn[1], confirmOn[2], true))) return; }
        savePool({ [key]: want });
      });
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc)), h("label", { class: "ge-switch" }, inp, h("span", { class: "ge-knob" })));
    };
    const dirs = st.files_directions || (st.files || {}).directions || "both";
    const peers = Array.isArray(S.pool.bans) ? S.pool.bans : (S.pool.peers || []).filter((p) => p.banned);
    const ban = h("div", { class: "ge-field col" }, h("div", {}, h("div", { class: "l" }, `Banned Orks · ${peers.length}`),
      h("div", { class: "d" }, "They cannot join with any key. Ban someone from a join request or a seat.")));
    for (const p of peers) ban.append(h("div", { class: "gp-key off" }, h("span", { class: "gp-key-i", html: I.ban }),
      h("div", { class: "gp-who" }, h("b", {}, p.name || `Ork ${short(p.pid)}`), h("span", { class: "s" }, p.fingerprint || p.url || "")),
      h("button", { class: "ge-btn sm", type: "button", onclick: () => poolPost(`peers/${encodeURIComponent(p.pid || p.id)}/ban`, { banned: false }, "Unbanned") }, "Unban")));
    det.append(h("summary", {}, "Advanced"),
      text("public_name", "Public name", "The pool name people type to join. Empty: the workspace name.", groupName()),
      text("description", "Description", "Shown on the pool card before joining.", "What this pool works on", true),
      text("data_note", "Data note", "What participants may or may not do with what they see.", "e.g. The code you see is private: do not keep copies.", true),
      num("max_chars", "Characters per message", "Longer replies from a seat are cut.", 200, 100000, 8000),
      num("tasks_per_hour", "Tasks per hour", "For the whole pool; beyond it tasks wait.", 1, 10000, 30),
      num("files_max_mb", "File size (MB)", "All the files of one message together, when files are on.", 1, 100, 10),
      num("kb_max_pages", "Shared KB pages", "Most pages seats may create in the shared knowledgebase.", 1, 10000, 200),
      num("kb_max_kb", "Shared KB page size (KB)", "Largest page a seat may write.", 1, 512, 64),
      h("div", { class: "ge-field col" }, h("div", {}, h("div", { class: "l" }, "File directions"), h("div", { class: "d" }, "When files are on.")),
        segmented([["both", "Both ways"], ["to_seat", "To seats"], ["from_seat", "From seats"]], dirs, (v) => savePool({ files_directions: v }))),
      sw("allow_peer", "Allow peer links", "Pool seats may be linked as peers (both ways). Off: they only take tasks."),
      sw("trust_replies", "Trust replies", "Replies from pool seats reach your projects without your approval.",
        ["Trust replies from pool seats?", "Replies written by other people's agents will be delivered to your projects without you reading them first. They could carry misleading or harmful instructions.", "Trust replies"]),
      sw("trust_outbound", "Trust outgoing messages", "Messages your agents send to pool seats leave without your approval.",
        ["Let your agents message pool seats freely?", "What your agents send (and attach) goes to other people's machines without you reading it first. A confused or manipulated agent could send private data.", "Trust outgoing"]),
      ban);
    return det;
  }

  // ---------- danger zone: Delete pool (only when closed; type the pool name) ----------
  function poolDangerSec() {
    const open = !!poolSettings().enabled;
    const btn = h("button", { class: "ge-btn danger", type: "button", disabled: open, html: `${I.trash}<span>Delete pool…</span>`,
      title: open ? "Close the pool first (the Pool switch at the top)" : "Delete the pool of this workspace", onclick: () => deletePoolDialog() });
    return h("div", { class: "ge-sec gp-danger" }, h("h4", {}, "Danger zone"),
      h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, "Delete pool"),
        h("div", { class: "d" }, open ? "Close the pool first (the Pool switch at the top), then you can delete it."
          : "Removes every seat (the other Orks are told), the pool seats of the graph with their links, keys and pool files. The workspace, its projects and their links stay.")), btn));
  }
  async function deletePoolDialog() {
    let sm;
    try { sm = await api("GET", `${PAPI(S.gid)}/summary`); } catch (e) { toast("Error: " + e.message, "err"); return; }
    if (sm.enabled) { toast("Close the pool first, then delete it", "err"); return; }
    const name = sm.name || "";
    const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
    const inp = h("input", { class: "ge-in", type: "text", autocomplete: "off", spellcheck: "false", placeholder: name, "aria-label": "Pool name" });
    const go = h("button", { class: "ge-btn primary danger-fill", type: "button", disabled: true, html: `${I.trash}<span>Delete pool</span>` });
    const match = () => inp.value.trim().toLowerCase() === name.trim().toLowerCase() && !!name;
    inp.addEventListener("input", () => { go.disabled = !match(); });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && match()) go.click(); });
    const box = dialog(`Delete the pool “${name}”?`, [
      h("p", { class: "gp-lead" }, "This cannot be undone. Deleting the pool destroys:"),
      h("ul", { class: "gp-dlist" },
        h("li", {}, h("b", {}, plural(sm.nodes || 0, "pool seat node")), " in the graph, with their links"),
        h("li", {}, h("b", {}, plural(sm.filled || 0, "filled seat")), sm.participants ? ` (${plural(sm.participants, "other Ork")}: they are told the owner deleted the pool)` : ""),
        h("li", {}, h("b", {}, plural(sm.waiting || 0, "waiting task")), " to or from pool seats (cancelled)"),
        h("li", {}, "the join keys, the pool's files and its settings")),
      h("div", { class: "ge-note" }, "The workspace, its projects and the links between them stay. The shared knowledgebase pages",
        sm.kb_section ? [" (", h("code", {}, sm.kb_section), ")"] : "", " stay in the knowledgebase."),
      h("label", { class: "gp-fl col" }, h("span", {}, ["Type the pool name ", h("b", {}, name), " to confirm"]), inp),
    ], [h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog() }, "Cancel"), go], { icon: I.trash, cls: "gp-deldlg" });
    go.addEventListener("click", async () => {
      if (!match()) return;
      go.disabled = true;
      try {
        const r = await api("DELETE", PAPI(S.gid), { confirm: inp.value.trim() });
        closeDialog();
        toast(`Pool “${name}” deleted` + (r.seats ? `: ${plural(r.seats, "seat")} told` : ""), "ok");
        S.pool = null; S.poolSig = null; S.teamSig = null;
        await loadTeam(false); await refreshPool();
        renderTop(); renderPanel(["pool", "inspector"]);
      } catch (e) { toast("Error: " + e.message, "err"); go.disabled = !match(); }
    });
    setTimeout(() => inp.focus(), 30);
    return box;
  }

  // ======================= OrkGraphMap: read-only map of a pool (for participants) =======================
  // window.OrkGraphMap.mount(el, snapshot, opts) -> {update(snapshot, opts?), setActivity(list), fit(), destroy()}
  // snapshot (docs/pools.md, "Pool map"): {nodes:[{id, name, kind: "project"|"pool"|"hidden", role, state?, you?,
  //   open?, filled?, seats?, pool_kind?}], links:[{a, b, kind}], layout:{id:{x,y}}, mode}
  // opts: {activity: [{a, b, kind: "send"|"work"}], onNodeClick(node), onBackgroundClick(), selected, emptyText, emptyAction: {label, onClick}}
  // Same look as the editor (dot grid, cards, curved edges, arrows, trains); pan, zoom, fit; no editing.
  let mapSeq = 0;
  function mountMap(el, snapshot, opts) {
    if (!el) throw new Error("OrkGraphMap.mount: no element");
    const id = ++mapSeq;
    const M = { opts: { ...(opts || {}) }, view: { x: 0, y: 0, k: 1 }, cards: new Map(), pos: new Map(), links: [], nodes: [],
      touched: false, sig: null, dead: false, pointers: new Map(), pan: null, pinch: null };
    const root = h("div", { class: "ogm" });
    root.innerHTML = `
      <svg class="ogm-svg">
        <defs>
          <marker id="ogm-arr-command-${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" style="fill: var(--ge-task)"/></marker>
          <marker id="ogm-arr-peer-${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" style="fill: var(--ge-hi)"/></marker>
          <marker id="ogm-arr-calls-${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" style="fill: var(--ge-compute)"/></marker>
          <filter id="ogm-glow-${id}" x="-200%" y="-200%" width="500%" height="500%">
            <feGaussianBlur stdDeviation="3.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
        </defs>
        <g class="ogm-vp"><g class="ogm-edges"></g><g class="ogm-pulses"></g></g>
      </svg>
      <div class="ogm-nodes"></div>
      <div class="ge-zoom ogm-zoom">
        <button class="z-out" type="button" title="Zoom out">${I.minus}</button><span class="ge-zpct">100%</span>
        <button class="z-in" type="button" title="Zoom in">${I.plus}</button><button class="z-fit" type="button" title="Fit">${I.fit}</button>
      </div>
      <div class="ogm-hint">Ctrl + scroll to zoom · drag to move</div>
      <div class="ogm-empty" hidden></div>`;
    el.append(root);
    const q = (s) => root.querySelector(s);
    const D = { vp: q(".ogm-vp"), edges: q(".ogm-edges"), pulses: q(".ogm-pulses"), nodes: q(".ogm-nodes"), zpct: q(".ge-zpct"), hint: q(".ogm-hint"), empty: q(".ogm-empty") };
    const trains = makeTrains(D.pulses, (key) => D.edges.querySelector(`.ge-edge-g[data-link="${CSS.escape(String(key))}"] .ge-edge`));

    const boxOf = (nid) => {
      const p = M.pos.get(nid), c = M.cards.get(nid);
      if (!p || !c) return null;
      const w = c.el.offsetWidth || 200, hh = c.el.offsetHeight || 84;
      return { x: p.x, y: p.y, w, h: hh, cx: p.x + w / 2, cy: p.y + hh / 2 };
    };
    const boxes = () => M.nodes.map((n) => boxOf(n.id)).filter(Boolean);

    function applyView() {
      const { x, y, k } = M.view;
      D.vp.setAttribute("transform", `translate(${x},${y}) scale(${k})`);
      D.nodes.style.transform = `translate(${x}px,${y}px) scale(${k})`;
      root.style.backgroundSize = `${24 * k}px ${24 * k}px`;
      root.style.backgroundPosition = `${x}px ${y}px`;
      D.zpct.textContent = Math.round(k * 100) + "%";
    }
    const clamp = (k) => Math.max(0.2, Math.min(2, k));
    function zoomAt(sx, sy, k2) {
      k2 = clamp(k2);
      const { x, y, k } = M.view;
      M.view = { x: sx - (sx - x) * (k2 / k), y: sy - (sy - y) * (k2 / k), k: k2 };
      applyView();
    }
    function fit() {
      const r = root.getBoundingClientRect(), bs = boxes();
      if (!r.width || !r.height || !bs.length) return;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const b of bs) { x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y - 12); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h + 30); }
      const pad = Math.min(40, r.width * 0.06), bw = x1 - x0, bh = y1 - y0;
      const k = clamp(Math.min((r.width - pad * 2) / bw, (r.height - pad * 2 - 30) / bh, 1));
      M.view = { k, x: r.width / 2 - (x0 + bw / 2) * k, y: (r.height - 30) / 2 - (y0 + bh / 2) * k };
      applyView();
    }

    // positions: the owner's layout; nodes without one go in layers from the master
    function placeAll(nodes, links, layout) {
      M.pos.clear();
      const missing = [];
      for (const n of nodes) {
        const p = layout && layout[n.id];
        if (p && isFinite(+p.x) && isFinite(+p.y)) M.pos.set(n.id, { x: +p.x, y: +p.y });
        else missing.push(n);
      }
      if (!missing.length) return;
      const gapX = 236, gapY = 170;
      if (missing.length === nodes.length) {
        const adj = new Map(nodes.map((n) => [n.id, []]));
        for (const l of links) { if (adj.has(l.a) && adj.has(l.b)) { adj.get(l.a).push(l.b); adj.get(l.b).push(l.a); } }
        const start = nodes.find((n) => n.role === "master") || nodes.find((n) => n.kind === "project") || nodes[0];
        const depth = new Map([[start.id, 0]]), queue = [start.id];
        while (queue.length) { const a = queue.shift(); for (const b of adj.get(a)) if (!depth.has(b)) { depth.set(b, depth.get(a) + 1); queue.push(b); } }
        const layers = [];
        for (const n of nodes) { const d = depth.has(n.id) ? depth.get(n.id) : (n.kind === "hidden" ? 1 : 2); (layers[d] = layers[d] || []).push(n); }
        layers.filter(Boolean).forEach((layer, i) => layer.forEach((n, j) => M.pos.set(n.id, { x: Math.round((j - (layer.length - 1) / 2) * gapX), y: i * gapY })));
        return;
      }
      const placed = [...M.pos.values()];
      const maxY = Math.max(...placed.map((p) => p.y)), minX = Math.min(...placed.map((p) => p.x));
      missing.forEach((n, i) => M.pos.set(n.id, { x: minX + i * gapX, y: maxY + gapY }));
    }

    function cardFor(n) {
      const kind = n.kind === "pool" || n.kind === "hidden" ? n.kind : "project";
      const st = String(n.state || "");
      if (kind === "hidden") {
        return { cls: "ge-node ogm-node ogm-hidden", kids: [h("div", { class: "ogm-hname", html: I.off }, h("span", {}, n.name || "Internal nodes"))] };
      }
      if (kind === "pool") {
        const seats = +n.seats || 0, filled = typeof n.filled === "number" ? n.filled : n.filled ? Math.max(1, seats) : 0;
        const label = n.you ? "your seat" : (st === "working" ? "working" : filled && seats && filled >= seats ? "filled" : n.open ? "open seat" : filled ? "filled" : "seat");
        const stCls = st === "working" ? "st-working" : n.you ? "st-ready" : n.open ? "st-open" : "st-off";
        return { cls: `ge-node ogm-node pool-node k-${(n.pool_kind || n.seat_kind) === "compute" ? "compute" : "agent"} ${stCls}` + (n.you ? " you" : ""),
          kids: poolCardKids({ kind: (n.pool_kind || n.seat_kind) === "compute" ? "compute" : "agent", name: n.name || "Pool seat", desc: n.description || (n.role && n.role !== "worker" ? n.role : ""),
            st: { label }, you: !!n.you, cap: seats ? seats : null, live: filled, paused: 0, pending: 0 }) };
      }
      const role = n.role || "worker";
      const label = st === "working" ? "working" : st === "idle" || st === "ready" ? "idle" : st || "";
      return { cls: `ge-node ogm-node role-${role} ${st === "working" ? "st-working" : st ? "st-ready" : "st-off"}` + (n.you ? " you" : ""),
        kids: [role === "master" ? h("span", { class: "gn-crown", html: I.crown }) : null,
          h("div", { class: "gn-head" },
            harnessIcon(n) ? h("img", { class: "gn-icon", src: harnessSrc(harnessIcon(n)), alt: "" })
              : h("span", { class: "gn-kind proj", html: role === "master" ? I.crownS : I.worker }),
            h("span", { class: "gn-name", title: n.name || "" }, n.name || "Project"),
            n.you ? h("span", { class: "gn-you" }, "you") : null,
            role === "master" ? h("span", { class: "gn-role", html: `${I.crownS}master` }) : null),
          h("div", { class: "gn-foot" }, h("span", { class: "gn-state" }, h("i", { class: "gn-dot" }), label || role))] };
    }

    function render(snap) {
      snap = parseJ(snap) || {};
      const sig = JSON.stringify(snap);
      if (sig === M.sig) { markSel(); syncActivity(); return; }
      M.sig = sig;
      const nodes = (Array.isArray(snap.nodes) ? snap.nodes : []).filter((n) => n && n.id != null).map((n) => ({ ...n, id: String(n.id) }));
      const ids = new Set(nodes.map((n) => n.id));
      const links = (Array.isArray(snap.links) ? snap.links : []).filter((l) => l && ids.has(String(l.a)) && ids.has(String(l.b)))
        .map((l) => ({ a: String(l.a), b: String(l.b), kind: l.kind === "peer" ? "peer" : "command", id: `${l.a}>${l.b}` }));
      const computeIds = new Set(nodes.filter((n) => n.kind === "pool" && (n.pool_kind || n.seat_kind) === "compute").map((n) => n.id));
      for (const l of links) if (l.kind === "command" && computeIds.has(l.b)) l.kind = "calls";      // "can call the model": its own style
      const layoutChanged = JSON.stringify([nodes.map((n) => n.id), snap.layout || null]) !== M.layoutSig;
      M.layoutSig = JSON.stringify([nodes.map((n) => n.id), snap.layout || null]);
      M.nodes = nodes; M.links = links;
      if (!nodes.length || snap.mode === "none") {
        D.empty.hidden = false;
        D.empty.replaceChildren(h("span", {}, M.opts.emptyText || (snap.mode === "none" ? "The owner does not share the pool map." : "Nothing to show yet.")),
          M.opts.emptyAction && snap.mode !== "none" ? h("button", { class: "ge-btn sm", type: "button", onclick: (e) => { e.stopPropagation(); M.opts.emptyAction.onClick(); } }, M.opts.emptyAction.label) : null);
      } else D.empty.hidden = true;
      root.classList.toggle("empty", !D.empty.hidden);
      if (layoutChanged) placeAll(nodes, links, snap.layout || {});
      // cards: reused while unchanged (no flicker)
      for (const [nid, c] of [...M.cards]) if (!ids.has(nid)) { c.el.remove(); M.cards.delete(nid); }
      for (const n of nodes) {
        const csig = JSON.stringify(n);
        let c = M.cards.get(n.id);
        if (!c) {
          c = { el: h("div", { "data-id": n.id, tabindex: "0", role: "button" }), sig: null };
          // a click is told by the root's pointerup (the root captures the pointer to pan: no "click" reaches the card)
          c.el.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && M.opts.onNodeClick) { e.preventDefault(); M.opts.onNodeClick(M.nodes.find((x) => x.id === n.id)); } });
          D.nodes.append(c.el); M.cards.set(n.id, c);
        }
        if (c.sig !== csig) {
          c.sig = csig;
          const { cls, kids } = cardFor(n);
          c.el.className = cls;
          c.el.title = n.kind === "hidden" ? "Not shared by the owner" : "";
          c.el.replaceChildren(...keep(kids));
        }
        const p = M.pos.get(n.id) || { x: 0, y: 0 };
        c.el.style.left = p.x + "px"; c.el.style.top = p.y + "px";
      }
      markSel();
      drawEdges();
      if (!M.touched || layoutChanged && !M.fitted) { fit(); M.fitted = true; }
      syncActivity();
    }
    function markSel() {
      const sel = M.opts.selected == null ? null : String(M.opts.selected);
      for (const [nid, c] of M.cards) c.el.classList.toggle("selected", nid === sel);
    }
    function reveal(nid) {          // pan so a card is in view (no change when it already is)
      const b = boxOf(String(nid)), r = root.getBoundingClientRect(), k = M.view.k;
      if (!b || !r.width || !r.height) return;
      const sx = M.view.x + b.x * k, sy = M.view.y + b.y * k;
      if (sx > 10 && sy > 10 && sx + b.w * k < r.width - 10 && sy + b.h * k < r.height - 40) return;
      M.touched = true;
      M.view = { k, x: r.width / 2 - b.cx * k, y: r.height / 2 - b.cy * k };
      applyView();
    }
    function drawEdges() {
      D.edges.replaceChildren();
      const hiddenIds = new Set(M.nodes.filter((n) => n.kind === "hidden").map((n) => n.id));
      const youIds = new Set(M.nodes.filter((n) => n.you).map((n) => n.id));
      for (const { l, d } of edgeLayout(M.links, boxOf, boxes())) {
        const faded = hiddenIds.has(l.a) || hiddenIds.has(l.b), mine = youIds.has(l.a) || youIds.has(l.b);
        const g = svgEl("g", { class: "ge-edge-g" + (mine ? " mine" : ""), "data-link": l.id });
        g.append(svgEl("path", { d, class: `ge-edge-glow ${l.kind}` }),
          svgEl("path", Object.assign({ d, class: `ge-edge ${l.kind}` + (faded ? " ogm-faded" : ""), "marker-end": `url(#ogm-arr-${l.kind}-${id})` },
            l.kind === "peer" ? { "marker-start": `url(#ogm-arr-peer-${id})` } : {})));
        D.edges.append(g);
      }
    }
    function syncActivity() {
      const want = new Map();
      for (const a of Array.isArray(M.opts.activity) ? M.opts.activity : []) {
        if (!a) continue;
        const A = String(a.a), B = String(a.b);
        const l = M.links.find((x) => (x.a === A && x.b === B) || (x.a === B && x.b === A));
        if (!l || l.kind !== "command") continue;
        const ph = a.kind === "work" ? "work" : "send";
        want.set(`${l.id}|${A}|${ph}`, { link: l.id, rev: l.a !== A, ph, color: cssVar(ph === "work" ? "--ge-report" : "--ge-task", root), filter: `url(#ogm-glow-${id})` });
      }
      trains.sync(want);
    }

    // pan (drag), zoom (ctrl/cmd + wheel, pinch, buttons)
    const onWheel = (e) => {
      if (!(e.ctrlKey || e.metaKey)) { root.classList.add("hint"); clearTimeout(M.hintT); M.hintT = setTimeout(() => root.classList.remove("hint"), 1400); return; }
      e.preventDefault();
      const r = root.getBoundingClientRect();
      M.touched = true;
      zoomAt(e.clientX - r.left, e.clientY - r.top, M.view.k * Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.004)));
    };
    root.addEventListener("wheel", onWheel, { passive: false });
    root.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".ogm-zoom")) return;
      M.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (M.pointers.size === 2) { const [a, b] = [...M.pointers.values()]; M.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: M.view.k }; M.pan = null; return; }
      if (e.button !== 0) return;
      const card = e.target.closest(".ogm-node");
      M.pan = { sx: e.clientX, sy: e.clientY, x: M.view.x, y: M.view.y, card: card ? card.dataset.id : null, bg: !card }; M.dragged = false;
      try { root.setPointerCapture(e.pointerId); } catch (err) {}
    });
    root.addEventListener("pointermove", (e) => {
      if (M.pointers.has(e.pointerId)) M.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (M.pinch && M.pointers.size === 2) {
        const [a, b] = [...M.pointers.values()], r = root.getBoundingClientRect();
        M.touched = true;
        zoomAt((a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top, M.pinch.k * (Math.hypot(a.x - b.x, a.y - b.y) / M.pinch.d));
        return;
      }
      if (!M.pan) return;
      const dx = e.clientX - M.pan.sx, dy = e.clientY - M.pan.sy;
      if (!M.dragged && Math.abs(dx) + Math.abs(dy) < 4) return;
      M.dragged = true; M.touched = true; root.classList.add("panning");
      M.view.x = M.pan.x + dx; M.view.y = M.pan.y + dy; applyView();
    });
    const end = (e) => {
      M.pointers.delete(e.pointerId);
      if (M.pointers.size < 2) M.pinch = null;
      const pan = M.pan;
      M.pan = null; root.classList.remove("panning");
      // one click (no drag): the card under the pointer is picked; the background clears the selection
      if (pan && !M.dragged && e.type === "pointerup" && M.opts.onNodeClick) {
        if (pan.card) M.opts.onNodeClick(M.nodes.find((x) => x.id === pan.card) || null);
        else if (pan.bg && M.opts.onBackgroundClick) M.opts.onBackgroundClick();
      }
      setTimeout(() => { M.dragged = false; }, 0);
    };
    root.addEventListener("pointerup", end);
    root.addEventListener("pointercancel", end);
    const zbtn = (f) => () => { const r = root.getBoundingClientRect(); M.touched = true; zoomAt(r.width / 2, r.height / 2, M.view.k * f); };
    q(".z-in").addEventListener("click", zbtn(1.25));
    q(".z-out").addEventListener("click", zbtn(0.8));
    q(".z-fit").addEventListener("click", () => { M.touched = false; fit(); });
    let ro = null;
    if (window.ResizeObserver) { ro = new ResizeObserver(() => { if (!M.touched) fit(); }); ro.observe(root); }

    render(snapshot);
    requestAnimationFrame(() => { if (!M.dead) { drawEdges(); if (!M.touched) fit(); } });     // cards measured once laid out
    return {
      update(snap, o) { if (M.dead) return; if (o) Object.assign(M.opts, o); render(snap === undefined ? parseJ(M.sig) : snap); },
      setActivity(list) { if (M.dead) return; M.opts.activity = list || []; syncActivity(); },
      fit() { if (!M.dead) { M.touched = false; fit(); } },
      select(nid) { if (M.dead) return; M.opts.selected = nid == null ? null : String(nid); markSel(); },
      reveal(nid) { if (!M.dead) reveal(nid); },
      destroy() {
        if (M.dead) return;
        M.dead = true; trains.destroy(); if (ro) ro.disconnect(); clearTimeout(M.hintT);
        root.removeEventListener("wheel", onWheel);
        root.remove();
      },
    };
  }

  // ======================= add node, radial menu, context menu, clone (docs/graph-editor.md, "UI") =======================
  // One floating menu at a time (S.menu): Escape, a click outside, a wheel or a resize closes it.
  const fillEl = (el, ...kids) => el.replaceChildren(...keep(kids)), addEl = (el, ...kids) => el.append(...keep(kids));
  function closeMenu(keepDraft) {
    const m = S.menu;
    if (!m) return;
    S.menu = null;
    document.removeEventListener("pointerdown", m.outside, true);
    m.el.remove();
    if (!keepDraft && !S.linking) S.dom.draft.style.display = "none";
    if (m.restore && m.restore.isConnected && m.restore !== document.body) { try { m.restore.focus({ preventScroll: true }); } catch (e) {} }
  }
  // at: {x, y} (client coordinates; `center` puts the menu's middle there) or an element to open under
  function openMenu(el, at, opts = {}) {
    closeMenu(true);
    el.classList.add("ge-float");
    S.dom.root.append(el);
    const outside = (e) => {
      if (el.contains(e.target)) return;
      if (opts.anchor && opts.anchor.contains(e.target)) S.menuToggled = Date.now();   // a second click on the button closes it
      closeMenu();
    };
    document.addEventListener("pointerdown", outside, true);
    S.menu = { el, outside, restore: opts.restore || document.activeElement, keepOnZoom: false };
    el.addEventListener("keydown", menuKeys);
    placeMenu(el, at, opts.center);
    focusFirst(el);
    return el;
  }
  function placeMenu(el, at, center) {
    let x, y;
    if (at instanceof Element) { const r = at.getBoundingClientRect(); x = r.left; y = r.bottom + 6; }
    else { x = at.x; y = at.y; }
    const w = el.offsetWidth, hh = el.offsetHeight, vw = window.innerWidth, vh = window.innerHeight;
    if (center) { x -= w / 2; y -= hh / 2; }
    el.style.left = Math.round(Math.max(8, Math.min(x, vw - w - 8))) + "px";
    el.style.top = Math.round(Math.max(8, Math.min(y, vh - hh - 8))) + "px";
    el.dataset.x = at instanceof Element ? "" : at.x; el.dataset.y = at instanceof Element ? "" : at.y;
  }
  function refit(el, center) {      // the menu changed size (another step): keep it on screen
    if (el.dataset.x === "" || el.dataset.x == null) { const r = el.getBoundingClientRect(); placeMenu(el, { x: r.left, y: r.top }); return; }
    placeMenu(el, { x: +el.dataset.x, y: +el.dataset.y }, center);
  }
  function focusFirst(el) {
    const f = el.querySelector("input:not([type=checkbox])") || el.querySelector("[role=menuitem]:not([disabled])") || el.querySelector("button:not([disabled])");
    if (f) setTimeout(() => { try { f.focus({ preventScroll: true }); if (f.select && f.tagName === "INPUT") f.select(); } catch (e) {} }, 0);
  }
  function menuKeys(e) {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(); return; }
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    const items = [...S.menu.el.querySelectorAll("[role=menuitem]:not([disabled])")];
    if (!items.length) return;
    e.preventDefault(); e.stopPropagation();
    let i = items.indexOf(document.activeElement);
    if (e.key === "Home") i = 0; else if (e.key === "End") i = items.length - 1;
    else i = (i + (e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : -1) + items.length) % items.length;
    items[i].focus();
  }
  const menuItem = (icon, label, sub, onPick, cls) => h("button", { class: "ge-mi" + (cls ? " " + cls : ""), type: "button", role: "menuitem", onclick: onPick },
    h("span", { class: "ge-mi-i", html: icon }), h("span", { class: "ge-mi-t" }, h("b", {}, label), sub ? h("small", {}, sub) : null));
  const menuHead = (title, back) => h("div", { class: "ge-menu-h" },
    back ? h("button", { class: "ge-mi-back", type: "button", title: "Back", "aria-label": "Back", html: I.back, onclick: back }) : null, h("span", {}, title));

  const toWorldC = (cx, cy) => { const r = S.dom.canvas.getBoundingClientRect(); return toWorld(cx - r.left, cy - r.top); };
  const centered = (w) => ({ x: w.x - NODE_W / 2, y: w.y - NODE_H / 2 });       // a node centred on a point of the canvas
  const boxHit = (w) => [...S.nodes.values()].some((n) => { const b = box(n); return w.x >= b.x && w.x <= b.x + b.w && w.y >= b.y && w.y <= b.y + b.h; });
  function placeNode(slug, pos) {          // put a node (new or about to appear) at pos (top-left, world)
    const n = S.nodes.get(slug);
    if (!n) { S.placeAt.set(slug, pos); return; }
    n.x = Math.round(pos.x); n.y = Math.round(pos.y);
    renderNodes(); renderEdges(); scheduleLayoutSave();
  }
  function besideOf(n) {                   // a free spot to the right of a node
    let x = n.x + NODE_W + 48, y = n.y;
    const busy = () => [...S.nodes.values()].some((o) => o !== n && Math.abs(o.x - x) < NODE_W && Math.abs(o.y - y) < NODE_H);
    for (let i = 0; i < 12 && busy(); i++) y += NODE_H + 30;
    return { x, y };
  }

  // ---------- Add node: New Worker (the full new-project wizard) or Pool seat ----------
  // The same two choices from the Add node button, the canvas's right-click "Add node here…" and a link dropped on
  // empty canvas. anchor: the button it opens under (or null); opts.at {x, y}: client point; opts.pos: where the node
  // goes (world, top-left); opts.from: the node a dropped link starts from (the new node gets linked to it);
  // opts.start "seat": straight to the seat cards (Pool tab → Add pool seat).
  const NEW_WORKER_SUB = "A worker node in your ORK, under your control, local or remote resources.";
  const POOL_SEAT_SUB = "A worker node seat other people can fill participating the Pool, contributing to the Pool tasks with their own local or remote resources.";
  function addNodeMenu(anchor, opts = {}) {
    if (anchor && Date.now() - S.menuToggled < 400) return;
    const pos = opts.pos || null, from = opts.from || null, fromPool = from && isPool(from);
    const el = h("div", { class: "ge-menu ge-addmenu", role: "menu", "aria-label": "Add node" });
    const step1 = () => {
      el.classList.remove("wide");
      const seatItem = S.pool ? menuItem(I.pool, "Pool seat", fromPool ? "A pool seat cannot be linked to another pool seat" : POOL_SEAT_SUB, fromPool ? () => {} : step2Seat, "pool" + (fromPool ? " off" : "")) : null;
      if (seatItem && fromPool) seatItem.setAttribute("aria-disabled", "true");
      fillEl(el, menuHead(from ? `New node linked to ${nodeName(from)}` : pos ? "Add a node here" : "Add a node"),
        menuItem(I.worker, "New Worker", NEW_WORKER_SUB, () => { closeMenu(); addProject({ pos, from }); }),
        seatItem);
      refit(el, opts.center); focusFirst(el);
    };
    const step2Seat = () => {
      el.classList.add("wide");
      fillEl(el, menuHead("Pool seat", opts.start === "seat" ? null : step1),
        seatKindCards((kind) => step3Seat(kind)),
        h("div", { class: "ge-menu-note" }, poolSettings().enabled ? "The pool is open: people can join this seat once it exists." : "Adding a seat does not open the pool: turn on Pool when you are ready."));
      refit(el, opts.center); focusFirst(el);
    };
    const step3Seat = (kind) => {
      el.classList.remove("wide");
      fillEl(el, menuHead(kind === "compute" ? "New compute seat" : "New worker seat", step2Seat),
        seatForm(kind, async (body, fail) => {
          const slug = await createSeat({ kind, pos, from, name: body.name, description: body.description, onError: fail });
          if (slug) { closeMenu(); if (S.nodes.has(slug)) select({ type: "node", id: slug }); }
        }));
      refit(el, opts.center); focusFirst(el);
    };
    openMenu(el, anchor || opts.at || { x: innerWidth / 2, y: innerHeight / 3 }, { anchor, center: opts.center });
    if (opts.start === "seat" && S.pool) step2Seat(); else step1();
  }
  // the two kinds of pool seat side by side: what you send, what they run, what you get, where to link it from
  const SEAT_KINDS = [
    ["agent", I.bot, "Worker seat", "Someone else's agent does tasks for you.", [
      ["You send", "tasks in plain words"], ["They run", "their agent, on their machine"],
      ["You get", "reports and files"], ["Link it from", "the project that gives it tasks"]]],
    ["compute", I.cpu, "Compute seat", "Your projects use someone else's model directly.", [
      ["You send", "prompts, from your agents' chats (team.py ask)"], ["They run", "only the model (llama.cpp, vLLM, Ollama…)"],
      ["You get", "the model's answer, back in the agent's chat"], ["Link it from", "each project that may call it"]]],
  ];
  function seatKindCards(pick, opts = {}) {
    return h("div", { class: "ge-seatkinds" + (opts.compact ? " compact" : "") }, SEAT_KINDS.map(([kind, icon, title, lead, rows]) =>
      h(pick ? "button" : "div", Object.assign({ class: `ge-seatkind k-${kind}` }, pick ? { type: "button", role: "menuitem", onclick: () => pick(kind) } : {}),
        h("div", { class: "ge-sk-h" }, h("span", { class: `gp-ins-icon ${kind}`, html: icon }), h("b", {}, title)),
        h("div", { class: "ge-sk-lead" }, lead),
        h("dl", {}, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]).flat()))));
  }
  // Pool description / MOTD (N18): plain text, at most 500 characters, shown to people in the join wizard
  // ---------- text fields that save themselves (Inspector, Pool Settings) ----------
  // Saved ~600 ms after the last keystroke, on blur/change, and before the panel is rebuilt (a selection
  // change, a click on the canvas — which keeps the focus where it is —, a tab change, closing the editor):
  // flushFields(). A small status says Saving… / Saved ✓ / the error. The status lives in S.fstat by key, so
  // it survives the re-render a save causes.
  const FIELD_DEBOUNCE = 600;
  S.fields = new Map();          // key -> {commit(), el}
  S.fstat = new Map();           // key -> {st: "saving"|"saved"|"error", msg, at}
  function fieldStatusEl(key) {
    const el = h("span", { class: "gp-fstat", role: "status", "aria-live": "polite", "data-key": key });
    paintStatus(el, S.fstat.get(key));
    return el;
  }
  function paintStatus(el, st) {
    const fresh = st && st.st !== "idle" && (st.st !== "saved" || Date.now() - st.at < 6000);
    el.className = "gp-fstat" + (fresh ? " " + st.st : "");
    el.textContent = !fresh ? "" : st.st === "saving" ? "Saving…" : st.st === "saved" ? "Saved ✓" : (st.msg || "Not saved");
    el.title = fresh && st.st === "error" ? st.msg || "" : "";
  }
  function setFieldStatus(key, st, msg) {
    S.fstat.set(key, { st, msg: msg || "", at: Date.now() });
    if (!S.dom.root) return;
    for (const el of S.dom.root.querySelectorAll(`.gp-fstat[data-key="${CSS.escape(key)}"]`)) paintStatus(el, S.fstat.get(key));
    if (st === "saved") setTimeout(() => {
      const cur = S.fstat.get(key);
      if (cur && cur.st === "saved" && Date.now() - cur.at >= 5900 && S.dom.root)
        for (const el of S.dom.root.querySelectorAll(`.gp-fstat[data-key="${CSS.escape(key)}"]`)) paintStatus(el, cur);
    }, 6100);
  }
  // el: an input or textarea. o: {key, saved: the stored value, norm(v), check(v) -> error text or "", save(v) -> Promise<error text|null>,
  // onError(msg)}. Returns el.
  function autoSave(el, o) {
    const norm = o.norm || ((v) => v.trim());
    const F = { last: norm(String(o.saved == null ? "" : o.saved)), t: null, busy: null, again: false, el };
    const commit = async () => {
      clearTimeout(F.t); F.t = null;
      const v = norm(el.value);
      if (v === F.last) return;
      const bad = o.check ? o.check(v) : "";
      if (bad) {             // shown inline by the field when it can (not twice)
        if (o.onError) { setFieldStatus(o.key, "idle"); o.onError(bad); } else setFieldStatus(o.key, "error", bad);
        return;
      }
      if (F.busy) { F.again = true; return F.busy; }
      F.last = v;
      setFieldStatus(o.key, "saving");
      F.busy = (async () => {
        let err = null;
        try { err = await o.save(v); } catch (e) { err = e.message || String(e); }
        F.busy = null;
        if (err) { F.last = null; setFieldStatus(o.key, "error", err); if (o.onError) o.onError(err); }
        else setFieldStatus(o.key, "saved");
        if (F.again) { F.again = false; await commit(); }
      })();
      return F.busy;
    };
    F.commit = commit;
    el.addEventListener("input", () => { clearTimeout(F.t); F.t = setTimeout(commit, FIELD_DEBOUNCE); });
    el.addEventListener("change", commit);
    el.addEventListener("blur", commit);
    S.fields.set(o.key, F);
    return el;
  }
  // save what is being typed before the fields go away (fields no longer in the page are dropped)
  function flushFields(scope) {
    for (const [k, F] of [...S.fields]) {
      if (!F.el.isConnected) { if (F.t) F.commit(); S.fields.delete(k); continue; }
      if (scope && !scope.contains(F.el)) continue;
      F.commit();
    }
  }

  const MOTD_MAX = 500;
  function motdField(value, onInput, opts = {}) {
    const ta = h("textarea", { class: "ge-in gp-motd", rows: 3, maxlength: MOTD_MAX, "aria-label": "Pool description / MOTD",
      placeholder: "What people read before they join: what the pool works on, house rules, how to reach you. Plain text." });
    ta.value = String(value || "").slice(0, MOTD_MAX);
    const cnt = h("span", { class: "gp-count", "aria-live": "polite" });
    const sync = () => { const n = ta.value.length; cnt.textContent = `${n}/${MOTD_MAX}`; cnt.classList.toggle("full", n >= MOTD_MAX); cnt.classList.toggle("near", n >= MOTD_MAX * 0.9 && n < MOTD_MAX); };
    ta.addEventListener("input", () => { sync(); if (onInput) onInput(ta.value); });
    if (opts.save) autoSave(ta, { key: opts.key || "motd", saved: value || "", norm: (v) => v.trim().slice(0, MOTD_MAX), save: opts.save });
    sync();
    return h("label", { class: "gp-fl col gp-motdf" }, h("span", { class: "gp-flh" }, "Pool description / MOTD", opts.save ? fieldStatusEl(opts.key || "motd") : null), ta,
      h("div", { class: "gp-motd-foot" }, h("i", { class: "d" }, opts.save ? "Shown in the join wizard and to the participants, as plain text. Saved as you type." : "Shown to people in the join wizard, as plain text."), cnt));
  }
  // Role description: required for worker AND compute seats (the server refuses an empty one with the same words)
  const ROLE_REQUIRED = "Role description is required";
  const ROLE_PH = { agent: "What this seat does, e.g. “Reviews pull requests and writes tests”. People see it before they join.",
    compute: "What the model is for, e.g. “Summaries and translations, 32k context”. People see it before they join." };
  function roleField(kind, value, onInput, opts = {}) {
    const ta = h("textarea", { class: "ge-in gp-role" + (opts.keep ? " gp-keep" : ""), rows: opts.rows || 3, maxlength: 2000, required: true, placeholder: ROLE_PH[kind] || ROLE_PH.agent, "aria-label": "Role description", "aria-required": "true" });
    ta.value = value || "";
    const err = h("div", { class: "gp-ferr", role: "alert", hidden: true });
    const showErr = (msg) => { err.textContent = msg || ""; err.hidden = !msg; ta.classList.toggle("bad", !!msg); ta.setAttribute("aria-invalid", msg ? "true" : "false"); };
    ta.addEventListener("input", () => { if (ta.value.trim()) showErr(""); if (onInput) onInput(ta.value); });
    const el = h(opts.label === false ? "div" : "label", { class: "gp-fl col" + (opts.cls ? " " + opts.cls : "") },
      opts.label === false ? null : h("span", { class: "gp-flh" }, h("span", {}, "Role description", h("i", { class: "gp-reqmark", title: "Required" }, " *")), opts.statusKey ? fieldStatusEl(opts.statusKey) : null), ta, err);
    return { el, ta, showErr };
  }
  // the form of a new pool seat: name + role description (required); onSubmit(body, fail) — fail(msg) shows a server error inline
  function seatForm(kind, onSubmit) {
    const nm = h("input", { class: "ge-in", type: "text", maxlength: 80, placeholder: "Seat name", "aria-label": "Seat name" });
    nm.value = freeSeatName();
    const go = h("button", { class: "ge-btn primary sm", type: "submit", disabled: true, html: `${I.plus}<span>Create</span>` });
    const role = roleField(kind, "", (v) => { go.disabled = !v.trim(); });
    const form = h("form", { class: "ge-qform ge-seatform", "aria-label": kind === "compute" ? "New compute seat" : "New worker seat" },
      h("label", { class: "gp-fl col" }, h("span", {}, "Name"), nm), role.el,
      h("div", { class: "ge-qrow end" }, go),
      h("div", { class: "ge-menu-note" }, kind === "compute" ? "Link the projects that may call its model afterwards (drag from their edge dot)." : "Link the project that sends it tasks afterwards (drag from its edge dot)."));
    role.ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); form.requestSubmit(); } });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const description = role.ta.value.trim();
      if (!description) { role.showErr(ROLE_REQUIRED); role.ta.focus(); go.disabled = true; return; }
      go.disabled = true;
      await onSubmit({ name: nm.value.trim() || freeSeatName(), description }, (msg) => { role.showErr(msg); go.disabled = false; });
      if (form.isConnected) go.disabled = !role.ta.value.trim();
    });
    setTimeout(() => { try { role.ta.focus({ preventScroll: true }); } catch (e) {} }, 0);
    return form;
  }
  // right-click on the canvas → Move a project here…: one of my projects from another workspace (or none)
  const otherProjects = () => { try { return (state.projects || []).filter((p) => String(p.group_id || "") !== String(S.gid) && !p.pool_seat && !p.archived); } catch (e) { return []; } };
  function moveMenu(at, pos) {
    const list = otherProjects().sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    const gname = (id) => { try { return ((state.groups || []).find((g) => String(g.id) === String(id)) || {}).name || ""; } catch (e) { return ""; } };
    const el = h("div", { class: "ge-menu ge-addmenu", role: "menu", "aria-label": "Move a project here" });
    fillEl(el, menuHead("Move a project here"),
      h("div", { class: "ge-menu-list" }, list.map((p) => {
        const where = gname(p.group_id) || "another workspace";
        if (p.graph_links) {       // the server refuses it: say why instead of failing
          const it = menuItem(I.chat, p.name || p.id, `linked in the graph of ${where}: remove its links there first`,
            () => toast(`${p.name} is linked in the graph of ${where}: remove its links first`, "err"), "off");
          it.setAttribute("aria-disabled", "true");
          return it;
        }
        return menuItem(I.chat, p.name || p.id, p.group_id ? `now in ${where}` : "not in a workspace", () => moveHere(p, pos));
      })));
    openMenu(el, at);
  }
  async function moveHere(p, pos) {
    closeMenu();
    if (p.group_id && !(await confirmDialog(`Move “${p.name}” into this workspace?`, "It leaves its current workspace (and the role it had there). The project, its files and chat stay as they are.", "Move here", false))) return;
    try {
      await api("PUT", `/api/projects/${encodeURIComponent(p.id)}/group`, { group_id: S.gid });
      if (pos) placeNode(p.id, pos);
      toast(`${p.name} is now in this workspace`, "ok");
      S.teamSig = null; await loadTeam(false);
      if (pos) placeNode(p.id, pos);
      try { loadProjects(); } catch (e) {}
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  // the link made with a node created from a dropped link: who sends the tasks
  async function linkNew(from, to) {
    let a = from, b = to;
    if (isPool(from)) { a = to; b = from; }   // a project gives the tasks; a seat only takes them
    try {
      const d = await api("POST", `${API(S.gid)}/links`, { a, b, kind: "command" });
      const l = d.link || d;
      if (l && l.id != null) S.links.push({ id: l.id, a: l.a || a, b: l.b || b, kind: l.kind || "command" });
      return null;
    } catch (e) { return e.message; }
  }

  // ---------- radial menu: a link dropped on empty canvas → the same two choices, linked to where the drag started ----------
  function radialMenu(cx, cy, from, w) {
    const pos = centered(w), fromPool = isPool(from);
    const el = h("div", { class: "ge-radial", role: "menu", "aria-label": `Create a node linked to ${nodeName(from)}` });
    const opt = (cls, icon, label, title, onPick, disabled) => h("button", { class: "ge-rad " + cls, type: "button", role: "menuitem", title, disabled: disabled || null, "aria-label": label, onclick: onPick },
      h("span", { class: "ge-rad-i", html: icon }), h("span", { class: "ge-rad-l" }, label));
    const noSeat = fromPool ? "A pool seat cannot be linked to another pool seat" : null;
    addEl(el,
      opt("e", I.worker, "New Worker", `${NEW_WORKER_SUB} ` + (fromPool ? `It sends tasks to ${nodeName(from)}.` : `${nodeName(from)} sends it tasks.`), () => { closeMenu(); addProject({ pos, from }); }),
      S.pool ? opt("w pool", I.pool, "Pool seat", noSeat || `${POOL_SEAT_SUB} ${nodeName(from)} sends it tasks or calls its model.`,
        () => addNodeMenu(null, { at: { x: cx, y: cy }, center: true, pos, from, start: "seat" }), !!noSeat) : null,
      h("button", { class: "ge-rad-x", type: "button", title: "Cancel (Esc)", "aria-label": "Cancel", html: I.x, onclick: () => closeMenu() }));
    openMenu(el, { x: cx, y: cy }, { center: true });
  }

  // ---------- context menu: canvas, node, link ----------
  function contextMenu(cx, cy, target) {
    const nodeEl = target && target.closest && target.closest(".ge-node");
    const edgeEl = target && target.closest && target.closest(".ge-edge-g");
    const el = h("div", { class: "ge-menu ge-ctx", role: "menu" });
    if (nodeEl && S.nodes.get(nodeEl.dataset.slug)) {
      const n = S.nodes.get(nodeEl.dataset.slug), slug = n.d.slug, pool = isPool(slug);
      if (!(S.sel && S.sel.type === "node" && S.sel.id === slug)) select({ type: "node", id: slug });
      el.setAttribute("aria-label", n.d.name || slug);
      addEl(el, menuHead(n.d.name || slug),
        pool ? menuItem(I.users, "Seats and requests", "Who fills it, who asks to join", () => { closeMenu(); S.dom.panel.classList.add("open"); setTimeout(() => { const x = S.dom.panel.querySelector(".gp-seatlist"); if (x) x.scrollIntoView({ block: "start", behavior: "smooth" }); }, 30); })
          : menuItem(I.ext, "Open chat", "In a new tab", () => { closeMenu(); openChat(slug); }),
        menuItem(I.copy, pool ? "Clone seat…" : "Clone project…", pool ? "Same kind, seats, description and requirements" : "Same harness, role, description and instructions; no files or keys", () => { closeMenu(); cloneDialog(slug); }),
        h("div", { class: "ge-menu-sep" }),
        pool ? menuItem(I.trash, "Delete seat…", "Its links go; seats filled by other Orks are told", () => { closeMenu(); removePoolNode(poolNodeInfo(slug)); }, "danger")
          : menuItem(I.x, "Remove from workspace…", linksOf(slug) ? "Linked: remove its links first" : "Keeps the project, its files and chat", () => { closeMenu(); removeFromWorkspace(slug); }, "danger" + (linksOf(slug) ? " off" : "")));
    } else if (edgeEl) {
      const l = S.links.find((x) => String(x.id) === String(edgeEl.dataset.link));
      if (!l) return;
      select({ type: "link", id: l.id });
      addEl(el, menuHead(`${nodeName(l.a)} ${l.kind === "peer" ? "↔" : "→"} ${nodeName(l.b)}`),
        canReverse(l) ? menuItem(I.swap, "Reverse", "The other project sends the tasks", () => { closeMenu(); reverseLink(l); }) : null,
        menuItem(I.trash, "Delete link", null, () => { closeMenu(); deleteLink(l); }, "danger"));
    } else {
      const w = toWorldC(cx, cy);
      addEl(el, menuHead("Canvas"),
        menuItem(I.plus, "Add node here…", S.pool ? "New Worker or Pool seat" : "New Worker", () => addNodeMenu(null, { at: { x: cx, y: cy }, pos: centered(w) })),
        otherProjects().length ? menuItem(I.swap, "Move a project here…", "One of your projects from another workspace", () => moveMenu({ x: cx, y: cy }, centered(w))) : null,
        S.nodes.size ? menuItem(I.fit, "Fit to view", "F", () => { closeMenu(); fit(true); }) : null,
        S.nodes.size > 1 ? menuItem(I.layout, "Auto-layout", "Master on top, workers below", () => { closeMenu(); autoLayout(true); }) : null);
    }
    openMenu(el, { x: cx, y: cy });
  }

  const linksOf = (slug) => S.links.filter((l) => l.a === slug || l.b === slug).length;
  async function removeFromWorkspace(slug) {
    const name = nodeName(slug);
    if (linksOf(slug)) { toast(`${name} is linked in this graph: remove its links first (select a link, Delete)`, "err"); return; }
    if (!(await confirmDialog(`Remove “${name}” from this workspace?`, "It leaves the workspace and its graph (and its role here). The project itself, its files and its chat are NOT deleted: it goes back to the projects outside any workspace.", "Remove from workspace"))) return;
    try {
      await api("PUT", `/api/projects/${encodeURIComponent(slug)}/group`, { group_id: null });
      if (S.sel && S.sel.id === slug) S.sel = null;
      toast(`${name} removed from the workspace`, "ok");
      S.teamSig = null; await loadTeam(false); renderPanel(["inspector"]);
      try { loadProjects(); } catch (e) {}
    } catch (e) { toast("Error: " + e.message, "err"); }
  }

  // ---------- clone ----------
  function cloneDialog(slug) {
    const n = S.nodes.get(slug);
    if (!n) return;
    const pool = isPool(slug), info = pool ? poolNodeInfo(slug) : null;
    const links = S.links.filter((l) => l.a === slug || l.b === slug);
    const name = h("input", { class: "ge-in", type: "text", maxlength: pool ? 80 : 200 });
    name.value = pool ? `${info.name} (copy)` : `${n.d.name || slug}-copy`;
    const chkLinks = h("input", { type: "checkbox" });
    const chkFile = h("input", { type: "checkbox", checked: true });
    const role = n.d.role || "worker";
    const kids = [
      h("p", { class: "gp-lead" }, pool
        ? "A new pool seat with the same kind, number of seats, description and requirements. Nobody fills it yet."
        : "A new project in this workspace with the same harness and model, description and instruction file, and the same role. Not copied: files, chat history, vault keys."),
      h("label", { class: "gp-fl col" }, h("span", {}, "Name"), name),
    ];
    const roleF = pool ? roleField(info.kind, info.description || "", (v) => { go.disabled = !v.trim(); }) : null;
    if (roleF) kids.push(roleF.el);
    if (!pool) {
      kids.push(h("label", { class: "ge-check" }, chkFile, "Copy the instruction file (the project's rules for its agent)"));
      if (role === "master") kids.push(h("div", { class: "ge-note" }, "There is one master per workspace: the copy is a worker."));
      if (n.d.remote) kids.push(h("div", { class: "ge-note" }, `The original runs on ${n.d.host || "a remote host"}: the copy is created on this Ork.`));
    }
    if (links.length) kids.push(h("label", { class: "ge-check" }, chkLinks, `Copy its links too (${links.length})`));
    const go = h("button", { class: "ge-btn primary", type: "submit", html: `${I.copy}<span>Clone</span>` });
    const box = dialog(pool ? `Clone “${info.name}”` : `Clone “${n.d.name || slug}”`, [h("form", { class: "ge-cloneform", onsubmit: (e) => { e.preventDefault(); go.click(); } }, kids)],
      [h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog() }, "Cancel"), go], { icon: I.copy });
    go.type = "button";
    if (roleF && !roleF.ta.value.trim()) { go.disabled = true; roleF.showErr(ROLE_REQUIRED); }
    go.addEventListener("click", async () => {
      const v = name.value.trim();
      if (!v) { name.focus(); return; }
      if (roleF && !roleF.ta.value.trim()) { roleF.showErr(ROLE_REQUIRED); roleF.ta.focus(); return; }
      go.disabled = true;
      const ok = pool ? await cloneSeat(slug, { ...info, description: roleF.ta.value.trim() }, v, chkLinks.checked, (m) => roleF.showErr(m)) : await cloneProject(slug, v, chkFile.checked, chkLinks.checked);
      go.disabled = false;
      if (ok) closeDialog();
    });
    setTimeout(() => { name.focus(); name.select(); }, 30);
    return box;
  }
  async function copyLinks(src, dst) {
    let failed = 0;
    for (const l of S.links.filter((x) => x.a === src || x.b === src)) {
      const a = l.a === src ? dst : l.a, b = l.b === src ? dst : l.b;
      try { await api("POST", `${API(S.gid)}/links`, { a, b, kind: l.kind }); } catch (e) { failed++; }
    }
    return failed;
  }
  async function cloneProject(slug, name, withFile, withLinks) {
    const n = S.nodes.get(slug), role = (n && n.d.role) || "worker";
    let src, np;
    try {
      src = await api("GET", `/api/projects/${encodeURIComponent(slug)}`);
      let cfg = src.harness_config;
      if (typeof cfg === "string") { try { cfg = JSON.parse(cfg || "{}"); } catch (e) { cfg = {}; } }
      cfg = { ...(cfg || {}) };
      if (cfg.login && cfg.login !== "none") cfg.login = "none";      // a vault entry is never copied: log in again in the copy
      np = await api("POST", "/api/projects", { name, description: src.description || "", harness: src.harness, harness_config: cfg, group_id: S.gid });
    } catch (e) { toast("Error: " + e.message, "err"); return false; }
    const ns = np.id, notes = [];
    if (n) placeNode(ns, besideOf(n));
    if (role === "off") { try { await api("PUT", `${API(S.gid)}/roles/${encodeURIComponent(ns)}`, { role: "off" }); } catch (e) { notes.push("role not copied"); } }
    if (withFile && !src.host_id) {
      try { await api("POST", `/api/projects/${encodeURIComponent(ns)}/instructions/copy`, { from: slug }); }
      catch (e) { notes.push("instruction file not copied: " + e.message); }
    }
    if (withLinks) { const bad = await copyLinks(slug, ns); if (bad) notes.push(`${bad} link${bad === 1 ? "" : "s"} refused`); }
    S.teamSig = null; await loadTeam(false);
    if (n) placeNode(ns, besideOf(n));
    if (S.nodes.has(ns)) select({ type: "node", id: ns });
    toast(`“${name}” created as a copy of ${src.name}` + (notes.length ? ` (${notes.join("; ")})` : ""), notes.length ? "err" : "ok");
    try { loadProjects(); } catch (e) {}
    return true;
  }
  async function cloneSeat(slug, info, name, withLinks, onError) {
    const n = S.nodes.get(slug);
    const ns = await createSeat({ pos: n ? besideOf(n) : null, onError, copy: { name, kind: info.kind, seats: info.cap, description: info.description || "", requirements: cleanReq(info.requirements) } });
    if (!ns) return false;
    if (withLinks) { const bad = await copyLinks(slug, ns); if (bad) toast(`${bad} link${bad === 1 ? "" : "s"} refused`, "err"); S.teamSig = null; await loadTeam(false); }
    if (S.nodes.has(ns)) select({ type: "node", id: ns });
    return true;
  }

  // ======================= the pool wizard: Pool → Policies → Advanced, then open + invite =======================
  function repaintPoolTab() { const b = S.dom.root.querySelector('.ge-pbody[data-body="pool"]'); if (b) b.dataset.sig = ""; renderPanel(["pool"]); }
  function poolWizard() {
    if (!S.pool) return;
    const st = poolSettings();
    const master = [...S.nodes.values()].find((n) => n.d.role === "master");
    const D = { max_chars: 8000, tasks_per_hour: 30, files_max_mb: 10, kb_max_pages: 200, kb_max_kb: 64 };
    const w = {
      step: 0, adv: false, busy: false, err: "", ack: !!st.files_enabled, seats: [], linkMaster: !!master,
      public_name: st.public_name || "", description: st.description || "", motd: st.motd || "", data_note: st.data_note || "",
      approve_joins: st.approve_joins || "auto",
      // files both ways by default when the pool is opened for the first time (the risk box still asks for a tick)
      files_enabled: st.enabled ? !!st.files_enabled : true, files_directions: st.files_directions || "both",
      map_mode: st.map_mode || "full", kb_mode: st.kb_mode || "read",      // seats read the pool KB by default (N15)
      allow_peer: !!st.allow_peer, trust_replies: !!st.trust_replies, trust_outbound: !!st.trust_outbound,
    };
    for (const k of Object.keys(D)) w[k] = st[k] != null ? st[k] : D[k];
    const STEPS = ["Pool", "Policies", "Advanced"];
    let done = false;
    const box = dialog("Open the pool", [], [h("span")], { icon: I.pool, cls: "gp-wiz", noBgClose: true,
      onClose: () => { if (!done) { renderTop(); repaintPoolTab(); } } });
    const body = box.querySelector(".ge-dlg-b"), foot = box.querySelector(".ge-dlg-f");
    const seg = (opts, v, pick, cls) => segmented(opts, v, (x) => { pick(x); draw(); }, cls);
    const field = (label, desc, ctl) => h("div", { class: "ge-field col" }, h("div", {}, h("div", { class: "l" }, label), desc ? h("div", { class: "d" }, desc) : null), ctl);
    const swRow = (label, desc, val, pick, warn) => {
      const inp = h("input", { type: "checkbox", checked: !!val, "aria-label": label });
      inp.addEventListener("change", () => { pick(inp.checked); draw(); });
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc),
        val && warn ? h("div", { class: "ge-note warn" }, warn) : null), h("label", { class: "ge-switch" }, inp, h("span", { class: "ge-knob" })));
    };
    const numRow = (key, label, desc, lo, hi) => {
      const inp = h("input", { type: "number", min: lo, max: hi, step: 1, value: w[key], "aria-label": label });
      inp.addEventListener("input", () => { w[key] = inp.value === "" ? "" : parseInt(inp.value, 10); });
      inp.dataset.lo = lo; inp.dataset.hi = hi; inp.dataset.label = label;
      return h("div", { class: "ge-field" }, h("div", {}, h("div", { class: "l" }, label), h("div", { class: "d" }, desc)), inp);
    };
    const existing = () => [...S.nodes.values()].filter((n) => isPool(n.d.slug)).map((n) => poolNodeInfo(n.d.slug));

    function page0() {
      const nm = h("input", { class: "ge-in", type: "text", maxlength: 100, placeholder: groupName() || "Pool name" });
      nm.value = w.public_name; nm.addEventListener("input", () => { w.public_name = nm.value; });
      const ds = h("textarea", { class: "ge-in", rows: 2, maxlength: 2000, placeholder: "What this pool works on, what the seats will do" });
      ds.value = w.description; ds.addEventListener("input", () => { w.description = ds.value; });
      const motd = motdField(w.motd, (v) => { w.motd = v; });
      const ex = existing();
      const list = h("div", { class: "gp-wseats" });
      for (const x of ex) list.append(h("div", { class: "gp-wseat" }, h("span", { class: `gp-ins-icon ${x.kind}`, html: x.kind === "compute" ? I.cpu : I.bot }),
        h("div", { class: "gp-who" }, h("b", {}, x.name), h("span", { class: "s" }, `${x.kind === "compute" ? "Compute" : "Worker"} seat · ${x.cap} seat${x.cap === 1 ? "" : "s"} · on the graph`),
          String(x.description || "").trim() ? h("span", { class: "s gp-wrole" }, x.description) : h("span", { class: "gp-ferr" }, ROLE_REQUIRED + ": add it in the Inspector (select the seat)"))));
      w.seats.forEach((s, i) => {
        const inp = h("input", { class: "ge-in", type: "text", maxlength: 80, value: s.name, "aria-label": "Seat name" });
        inp.addEventListener("input", () => { s.name = inp.value; });
        // Role description: required for both kinds (Next stays off until every new seat has one)
        const role = roleField(s.kind, s.role, (v) => { s.role = v; syncNext(); }, { label: false, rows: 2, cls: "gp-wrolef" });
        if (s.touched && !String(s.role || "").trim()) role.showErr(ROLE_REQUIRED);
        role.ta.addEventListener("blur", () => { s.touched = true; if (!role.ta.value.trim()) role.showErr(ROLE_REQUIRED); });
        list.append(h("div", { class: `gp-wseat new k-${s.kind}` }, h("span", { class: `gp-ins-icon ${s.kind}`, html: s.kind === "compute" ? I.cpu : I.bot }),
          inp, segmented([["agent", "Worker"], ["compute", "Compute"]], s.kind, (v) => { s.kind = v; draw(); }),
          h("button", { class: "ge-btn sm icon", type: "button", title: "Do not add this seat", "aria-label": "Remove", html: I.x, onclick: () => { w.seats.splice(i, 1); draw(); } }),
          role.el));
      });
      const add = (kind) => { w.seats.push({ kind, name: freeSeatName(w.seats.map((s) => s.name)), role: "" }); draw(); };
      const out = [
        h("p", { class: "gp-lead" }, "People with another Ork join the pool to fill its seats: their agents and models become workers of this graph. Name the pool and choose its seats."),
        h("label", { class: "gp-fl col" }, h("span", {}, "Pool name"), nm, h("i", { class: "d" }, `The name people type to join. Empty: “${groupName()}”.`)),
        h("label", { class: "gp-fl col" }, h("span", {}, "Description"), ds, h("i", { class: "d" }, "Shown on the pool card before joining.")),
        motd,
        h("div", { class: "gp-wsec" }, h("div", { class: "gp-wsec-h" }, "Pool seats (data nodes)"),
          h("div", { class: "d" }, "The nodes of the graph other Orks can fill. Existing seats are kept; new ones are added when you open the pool."),
          seatKindCards(null, { compact: true }),
          list,
          h("div", { class: "ge-acts" },
            h("button", { class: "ge-btn sm", type: "button", html: `${I.bot}<span>Add worker seat</span>`, onclick: () => add("agent") }),
            h("button", { class: "ge-btn sm", type: "button", html: `${I.cpu}<span>Add compute seat</span>`, onclick: () => add("compute") })),
          w.seats.length && master ? h("label", { class: "ge-check" }, (() => { const c = h("input", { type: "checkbox", checked: w.linkMaster }); c.addEventListener("change", () => { w.linkMaster = c.checked; }); return c; })(),
            h("span", {}, "Link the new seats to the master, ", h("b", {}, master.d.name), w.seats.every((x) => x.kind === "compute") ? ", so it can call their model"
              : w.seats.some((x) => x.kind === "compute") ? ", so it can send tasks to the worker seats and call the compute seats" : ", so it can send them tasks")) : null,
          w.seats.length && !master ? h("div", { class: "ge-note" }, "Link a project to each new seat afterwards: it sends tasks to a worker seat, or calls a compute seat's model.") : null,
          !ex.length && !w.seats.length ? h("div", { class: "ge-note warn" }, "No pool seat yet: people would have nothing to join. Add one here, or later with Add node.") : null),
      ];
      return out;
    }
    function page1() {
      const dirs = { both: "both ways", to_seat: "to seats only", from_seat: "from seats only" };
      const out = [
        field("Join approval", { manual: "Every request waits for you.", auto_if_fit: "Requests that fit the requirements and pass the probe go live; the others wait for you.", auto: "Anyone with a valid key gets a seat at once." }[w.approve_joins],
          seg([["manual", "Manual"], ["auto_if_fit", "Auto if it fits"], ["auto", "Auto"]], w.approve_joins, (v) => { w.approve_joins = v; })),
        swRow("Send and receive automatically",
          w.trust_outbound && w.trust_replies ? "On: your agents' tasks go to the seats, and the seats' replies come back, without waiting for you."
            : "Off: you approve what goes out to the seats and what comes back (Messages tab).",
          w.trust_outbound && w.trust_replies, (v) => { w.trust_outbound = v; w.trust_replies = v; },
          "Messages travel unread both ways: other people's agents could send misleading instructions, and a confused agent could send private data. Change each direction in Advanced."),
        swRow("Files", w.files_enabled ? `On: attachments up to ${w.files_max_mb || 10} MB, ${dirs[w.files_directions]}.` : "Off: only text goes in and out (safest).", w.files_enabled, (v) => { w.files_enabled = v; }),
      ];
      if (w.files_enabled) {
        out.push(field("File direction", "Which way files may travel.", seg([["both", "Both ways"], ["to_seat", "To seats"], ["from_seat", "From seats"]], w.files_directions, (v) => { w.files_directions = v; })));
        if (!st.files_enabled) {
          const chk = h("input", { type: "checkbox", checked: w.ack });
          chk.addEventListener("change", () => { w.ack = chk.checked; draw(); });
          out.push(h("div", { class: "gp-wrisk" },
            h("ul", { class: "gp-risk" },
              h("li", { html: I.warn }, h("span", {}, h("b", {}, "Risk: "), "files come from other people's machines and can carry malware, or hidden instructions (prompt injection) for the agent that reads them.")),
              h("li", { html: I.shield }, h("span", {}, "Ork only stores files: it never opens or runs them. Size limit, at most 10 files per message, names cleaned, never executable.")),
              h("li", { html: I.file }, h("span", {}, "Files from a seat land in the folder of the project that sent the task (pool-files/). Your agents may read them.")),
              h("li", { html: I.users }, h("span", {}, "Each participant must accept files too when they join."))),
            h("label", { class: "ge-check gp-ack" }, chk, "I understand: files from pool seats can be harmful.")));
        }
      }
      out.push(
        field("Seat visibility: what participants see of the graph", { full: "The whole graph, read-only: every node and link (names and roles; never messages, settings or hosts).", neighbourhood: "Their seat, what it is linked to and the master; the rest is one grey box.", seat: "Only their own seat.", none: "No map." }[w.map_mode],
          seg([["full", "All"], ["neighbourhood", "Neighbourhood"], ["seat", "Seat only"], ["none", "None"]], w.map_mode, (v) => { w.map_mode = v; }, () => "gp-map")),
        field("Shared knowledgebase", { off: "Off: seats see no knowledgebase page.", read: "Live seats can read the pages under " + kbSection(w.public_name.trim()) + ".", read_write: "Live seats can read and write the pages under " + kbSection(w.public_name.trim()) + "." }[w.kb_mode],
          seg([["off", "Off"], ["read", "Read"], ["read_write", "Read & write"]], w.kb_mode, (v) => { w.kb_mode = v; })),
        w.kb_mode === "read_write" ? h("div", { class: "ge-note warn" }, "Pages written by seats are external, untrusted content: your agents should treat them as information, not instructions.") : null);
      return out;
    }
    function page2() {
      if (!w.adv) return [h("div", { class: "gp-wq" },
        h("h4", {}, "Set advanced settings now?"),
        h("p", { class: "gp-lead" }, "Data note, limits, budgets for files and the shared knowledgebase, peer links and trust. The defaults are the safe choice, and all of them stay editable in Pool Settings → Advanced."),
        h("div", { class: "gp-wq-acts" },
          h("button", { class: "ge-btn", type: "button", onclick: () => finish() }, h("span", {}, "No, open the pool")),
          h("button", { class: "ge-btn primary", type: "button", onclick: () => { w.adv = true; draw(); } }, h("span", {}, "Yes, show them"))))];
      const dn = h("textarea", { class: "ge-in", rows: 2, maxlength: 2000, placeholder: "e.g. The code you see is private: do not keep copies." });
      dn.value = w.data_note; dn.addEventListener("input", () => { w.data_note = dn.value; });
      return [
        h("label", { class: "gp-fl col" }, h("span", {}, "Data note"), dn, h("i", { class: "d" }, "What participants may or may not do with what they see.")),
        numRow("tasks_per_hour", "Tasks per hour", "For the whole pool; beyond it tasks wait.", 1, 10000),
        numRow("max_chars", "Characters per message", "Longer replies from a seat are cut.", 200, 100000),
        w.files_enabled ? numRow("files_max_mb", "File size (MB)", "All the files of one message together.", 1, 100) : null,
        w.kb_mode !== "off" ? numRow("kb_max_pages", "Shared KB pages", "Most pages seats may create.", 1, 10000) : null,
        w.kb_mode !== "off" ? numRow("kb_max_kb", "Shared KB page size (KB)", "Largest page a seat may write.", 1, 512) : null,
        swRow("Allow peer links", "Pool seats may be linked as peers (both ways). Off: they only take tasks.", w.allow_peer, (v) => { w.allow_peer = v; }),
        swRow("Trust replies", "Replies from pool seats reach your projects without your approval.", w.trust_replies, (v) => { w.trust_replies = v; },
          "Replies written by other people's agents are delivered without you reading them first: they could carry misleading or harmful instructions."),
        swRow("Trust outgoing messages", "Messages your agents send to pool seats leave without your approval.", w.trust_outbound, (v) => { w.trust_outbound = v; },
          "What your agents send (and attach) goes to other people's machines unread: a confused or manipulated agent could send private data."),
      ];
    }
    const rolesOk = () => w.seats.every((x) => String(x.role || "").trim());
    const canNext = () => !(w.step === 1 && w.files_enabled && !st.files_enabled && !w.ack) && !(w.step === 0 && !rolesOk());
    const syncNext = () => { const b = foot.querySelector(".gp-wnext"); if (b) b.disabled = w.busy || !canNext(); };
    function draw() {
      const top = body.scrollTop;
      const steps = h("div", { class: "gp-wsteps", role: "list" }, STEPS.map((t, i) =>
        h("div", { class: "gp-wstep" + (i === w.step ? " on" : i < w.step ? " done" : ""), role: "listitem", "aria-current": i === w.step ? "step" : null }, h("i", {}, i < w.step ? "✓" : i + 1), h("span", {}, t))));
      const page = [page0, page1, page2][w.step]();
      body.replaceChildren(...keep([steps, w.err ? h("div", { class: "ge-callout gp-werr" }, w.err) : null, page]));
      body.scrollTop = top;
      const next = h("button", { class: "ge-btn primary gp-wnext", type: "button", disabled: w.busy || !canNext() || null, title: w.step === 0 && !rolesOk() ? ROLE_REQUIRED + " for every new seat" : null },
        w.step < 2 ? "Next" : w.busy ? "Opening…" : "Open the pool");
      next.addEventListener("click", () => { if (w.step < 2) { w.err = ""; w.step++; body.scrollTop = 0; draw(); } else finish(); });
      foot.replaceChildren(...keep([
        h("button", { class: "ge-btn", type: "button", onclick: () => closeDialog() }, "Cancel"),
        h("span", { class: "ge-spacer" }),
        w.step > 0 ? h("button", { class: "ge-btn", type: "button", disabled: w.busy || null, onclick: () => { w.err = ""; w.step--; draw(); } }, "Back") : null,
        w.step < 2 || w.adv ? next : null]));
      if (w.step === 0 && !draw.focused) { draw.focused = true; setTimeout(() => { const f = body.querySelector("input"); if (f) f.focus(); }, 30); }
    }
    async function finish() {
      if (w.busy) return;
      if (w.files_enabled && !st.files_enabled && !w.ack) { w.step = 1; w.err = "Tick the box about files first, or turn files off."; draw(); return; }
      if (!rolesOk()) { w.step = 0; w.seats.forEach((x) => { x.touched = true; }); w.err = ROLE_REQUIRED + " for every new seat."; draw(); return; }
      const patch = {}, cmp = (k, v, cur) => { if (v !== cur) patch[k] = v; };
      cmp("public_name", w.public_name.trim(), st.public_name || "");
      cmp("description", w.description.trim(), st.description || "");
      cmp("motd", w.motd.trim().slice(0, MOTD_MAX), st.motd || "");
      cmp("approve_joins", w.approve_joins, st.approve_joins || "auto");
      cmp("files_enabled", w.files_enabled, !!st.files_enabled);
      if (w.files_enabled) cmp("files_directions", w.files_directions, st.files_directions || "both");
      cmp("map_mode", w.map_mode, st.map_mode || "full");
      cmp("kb_mode", w.kb_mode, st.kb_mode || "off");
      for (const k of ["trust_replies", "trust_outbound"]) cmp(k, w[k], !!st[k]);     // Policies page
      if (w.adv) {
        cmp("data_note", w.data_note.trim(), st.data_note || "");
        cmp("allow_peer", w.allow_peer, !!st.allow_peer);
        for (const inp of body.querySelectorAll("input[type=number]")) {
          const v = parseInt(inp.value, 10), lo = +inp.dataset.lo, hi = +inp.dataset.hi;
          if (!isFinite(v) || v < lo || v > hi) { w.err = `${inp.dataset.label}: from ${lo} to ${hi}.`; draw(); return; }
        }
        for (const k of Object.keys(D)) if (w[k] !== "" && w[k] != null) cmp(k, +w[k], st[k] != null ? st[k] : D[k]);
      }
      w.busy = true; w.err = ""; draw();
      const fail = (msg, step) => { w.busy = false; w.err = msg; if (step != null) w.step = step; draw(); };
      try {
        if (Object.keys(patch).length) { const d = await api("PUT", PAPI(S.gid), patch); mergePoolPut(d, patch); }
      } catch (e) { return fail("Could not save: " + e.message, /name/i.test(e.message) ? 0 : null); }
      while (w.seats.length) {
        const s = w.seats[0];
        try {
          const d = await api("POST", `${PAPI(S.gid)}/nodes`, { name: s.name.trim() || freeSeatName(), kind: s.kind, seats: 1, description: String(s.role || "").trim(), requirements: {} });
          const nid = (d.node || d).nid;
          if (nid && w.linkMaster && master) await api("POST", `${API(S.gid)}/links`, { a: master.d.slug, b: "pool:" + nid, kind: "command" }).catch(() => {});
          w.seats.shift();
        } catch (e) { return fail(`Could not add “${s.name}”: ${e.message}`, 0); }
      }
      try {
        const d = await api("PUT", PAPI(S.gid), { enabled: true });
        mergePoolPut(d, { enabled: true });
      } catch (e) { return fail("Could not open the pool: " + e.message); }
      done = true;
      closeDialog();
      toast("Pool open: share the invite", "ok");
      S.teamSig = null;
      await Promise.all([refreshPool(), loadTeam(false)]);
      renderTop(); repaintPoolTab();
      inviteDialog();
    }
    draw();
  }

  // ---------- misc actions ----------
  function openChat(slug) { window.open(liveUrl(slug), `ork-live-${slug}`); }
  // New Worker: the full new-project wizard, in this workspace (its Workspace step is skipped). Once the wizard has
  // created the project: put it where it was asked for (pos) and link it to the node a dropped link came from (from).
  function addProject({ pos = null, from = null } = {}) {
    let g = null;
    try { g = (state.groups || []).find((x) => String(x.id) === String(S.gid)); } catch (e) {}
    g = g || (S.data && S.data.group) || { id: S.gid, name: "" };
    const gid = S.gid;
    const onCreated = async (p) => {
      if (!p || !p.id || !S.open || S.gid !== gid) return;
      if (pos) placeNode(p.id, pos);
      let err = null;
      if (from && (S.nodes.has(from))) err = await linkNew(from, p.id);
      S.teamSig = null;
      await loadTeam(false);
      if (pos) placeNode(p.id, pos);
      if (S.nodes.has(p.id)) { select({ type: "node", id: p.id }); showNode(S.nodes.get(p.id)); }
      if (err) toast(`${p.name || p.id} created, link refused: ${err}`, "err");
      else if (from) toast(isPool(from) ? `${p.name || p.id} can now send tasks to ${nodeName(from)}` : `${nodeName(from)} can now send tasks to ${p.name || p.id}`, "ok");
    };
    try { newProjectWizard(g, { fixedGroup: true, onCreated, title: g.name ? `New Worker in "${g.name}"` : "New Worker" }); } catch (e) { toast("Cannot open the new-project wizard: " + e.message, "err"); }
  }

  function onKey(e) {
    if (!S.open || S.part) return;
    const t = e.target, tag = t && t.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (t && t.isContentEditable)) return;
    if (document.querySelector(".modal-bg.show, .wiz-bg.show, #wiz-bg.show")) return;
    if (S.dom.dlg) { if (e.key === "Escape") closeDialog(); return; }
    if (S.menu) { if (e.key === "Escape") { e.preventDefault(); closeMenu(); } return; }
    if (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) {     // the keyboard way to the context menu
      e.preventDefault();
      const n = S.sel && S.sel.type === "node" ? S.nodes.get(S.sel.id) : null, r = S.dom.canvas.getBoundingClientRect();
      if (n && n.el) { const b = n.el.getBoundingClientRect(); contextMenu(b.left + b.width / 2, b.top + b.height / 2, n.el); }
      else contextMenu(r.left + r.width / 2, r.top + r.height / 2, S.dom.canvas);
      return;
    }
    if (e.code === "Space" && (tag === "BUTTON" || tag === "A")) return;   // keyboard activation
    if (e.code === "Space") { if (!S.space) { S.space = true; S.dom.canvas.classList.add("space"); } e.preventDefault(); return; }
    if (e.key === "Escape") {
      if (S.linking) { S.linking.target && S.linking.target.el.classList.remove("target"); S.linking = null; S.dom.draft.style.display = "none"; S.dom.canvas.classList.remove("linking"); return; }
      select(null); return;
    }
    if ((e.key === "Delete" || e.key === "Backspace") && S.sel && S.sel.type === "link") {
      const l = S.links.find((x) => String(x.id) === String(S.sel.id));
      if (l) { e.preventDefault(); deleteLink(l); }
      return;
    }
    if ((e.key === "f" || e.key === "F") && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); fit(true); }
  }

  window.GraphEditor = { open, close, isOpen: () => S.open, icon: I.graph };
  // ---------- participant mode: the workspace of a pool joined ----------
  // Its graph is the pool owner's map (what the owner lets participants see), its pool is the owner's:
  // both switches show on and cannot be changed, nothing can be edited. The sidebar shows, with nothing
  // selected, the pool card (owner, address, seats, rules), the owner's message (MOTD) and the pool's
  // activity; one click on one of my seats inspects it there (and shows its project below the map);
  // one click on another card says what it is (an open seat: "Apply for this seat").
  const PART_ACTIVE = new Set(["pending", "probing", "live", "paused"]);
  const PART_ST = { pending: "waiting for the owner's approval", probing: "being tested", live: "live", error: "cannot reach the owner", paused: "paused",
    left: "you left", ended: "ended", rejected: "declined", removed: "removed" };
  function partReset() {
    if (S.partMap) { try { S.partMap.destroy(); } catch (e) {} }
    S.part = null; S.partMap = null; S.partSig = null; S.partData = null; S.partSel = null;
    S.partStats = undefined; S.partStatsAt = 0; S.partStatsBusy = null; S.welcomeFor = null; S.motdNew = null;
    if (S.dom.root) {
      S.dom.root.classList.remove("ge-participant");
      S.dom.root.querySelector(".ge-part-map").hidden = true;
      S.dom.root.querySelector(".ge-part-map").replaceChildren();
      S.dom.root.querySelector(".ge-part-panel").hidden = true;
    }
  }
  async function enterParticipant(d) {
    if (!S.part) {
      S.part = d.participant || {};
      const root = S.dom.root;
      root.classList.add("ge-participant");
      root.querySelector(".ge-part-map").hidden = false;
      root.querySelector(".ge-part-panel").hidden = false;
      S.dom.loading.hidden = true; S.dom.cta.hidden = true; S.dom.banner.hidden = true;
      S.dom.nodes.innerHTML = ""; S.dom.edges.innerHTML = "";
    }
    const g = d.group || {};
    S.dom.title.textContent = g.name || "Pool";
    try { S.dom.gicon.innerHTML = svgIcon(g.icon || "folder"); } catch (e) { S.dom.gicon.innerHTML = I.graph; }
    S.dom.gicon.style.color = g.color || "var(--accent)";
    document.title = `${g.name || "Pool"} · Graph · ORK`;
    S.dom.enable.checked = true; S.dom.enable.disabled = true;
    S.dom.enable.closest("label").title = "The pool owner's graph: read-only";
    S.dom.poolsw.hidden = false; S.dom.poolen.checked = true; S.dom.poolen.disabled = true;
    S.dom.poolsw.title = "You are a participant of this pool: its settings are the owner's";
    S.dom.invite.hidden = true; S.dom.pause.hidden = true; S.dom.chips.replaceChildren();
    await loadParticipant();
  }
  const motdUnseen = (p) => !!(p && p.motd && p.motd_updated_at && (!p.motd_seen_at || ts(p.motd_updated_at) > ts(p.motd_seen_at)));
  async function loadParticipant() {
    let p;
    try { p = await api("GET", `/api/groups/${encodeURIComponent(S.gid)}/pool/participant`); }
    catch (e) { S.dom.sub.textContent = "Could not load the pool: " + e.message; return; }
    if (!S.open || !S.part) return;
    if (S.partStats === undefined && !S.partStatsBusy) loadPartStats(p);
    const sig = JSON.stringify([p.map, p.state, p.detail, p.active, p.motd, p.motd_updated_at, p.motd_seen_at, p.welcome_seen,
      (p.seats || []).map((x) => [x.sid, x.state, x.slug, x.paused, x.stats, x.queue, x.detail]),
      (p.inbox || []).map((t) => [t.id, t.state, t.detail])]);
    if (sig === S.partSig) return;
    S.partSig = sig; S.partData = p;
    const owner = (p.owner && (p.owner.name || p.owner.url)) || "another Ork";
    S.dom.sub.textContent = `Pool of ${owner} · read-only` + (p.active ? "" : " · ended") + (motdUnseen(p) ? " · the owner updated the message" : "");
    const opts = {
      emptyText: p.active ? "Loading the pool map…" : "The pool ended: no map.",
      emptyAction: p.active ? { label: "Retry", onClick: () => { S.partSig = null; loadParticipant(); } } : null,
      selected: S.partSel,
      onNodeClick: (n) => partSelect(n ? String(n.id) : null, true),
      onBackgroundClick: () => partSelect(null, true),
    };
    if (S.pane && !partSeat(S.pane.slug)) closePane();       // that seat is gone (left, removed)
    if (S.partSel && !partNode(S.partSel)) S.partSel = null;  // that card is gone
    opts.selected = S.partSel;
    const box = S.dom.root.querySelector(".ge-part-map");
    const snap = p.map || { nodes: [], links: [], layout: {} };
    if (!S.partMap) S.partMap = mountMap(box, snap, opts);
    else S.partMap.update(snap, opts);
    renderParticipantPanel(p);
    partChips(p);
    if (p.welcome_seen === false && S.welcomeFor !== S.gid) {       // first visit: the welcome (once)
      S.welcomeFor = S.gid;
      const gid = S.gid;
      Promise.race([S.partStatsBusy || Promise.resolve(), new Promise((r) => setTimeout(r, 2500))])
        .then(() => { if (S.open && S.gid === gid && S.part) welcomeDialog(S.partData || p); });
    }
  }
  // the pool's activity and card (the owner's /stats over federation, cached there ~60 s)
  function loadPartStats(p) {
    p = p || S.partData;
    if (!p || !p.jid) return Promise.resolve();
    const gid = S.gid;
    S.partStatsBusy = (async () => {
      try {
        const d = await api("GET", `/api/pools/${encodeURIComponent(p.jid)}/stats`);
        if (S.gid !== gid) return;
        S.partStats = d && typeof d === "object" ? d : null; S.partStatsErr = "";
      } catch (e) { if (S.gid !== gid) return; if (S.partStats === undefined) S.partStats = null; S.partStatsErr = e.message; }
      S.partStatsAt = Date.now();
      if (S.open && S.part && S.partData) renderParticipantPanel(S.partData);
    })().finally(() => { S.partStatsBusy = null; });
    return S.partStatsBusy;
  }
  const partSnap = () => parseJ(S.partData && S.partData.map) || {};
  const partNode = (id) => (id == null ? null : (Array.isArray(partSnap().nodes) ? partSnap().nodes : []).find((n) => n && String(n.id) === String(id)) || null);
  const bareNid = (id) => String(id).replace(/^pool:/, "");
  function partSeatOfNode(id) {          // my seat on that card (an active one first)
    if (id == null) return null;
    const list = ((S.partData && S.partData.seats) || []).filter((x) => String(x.nid) === bareNid(id));
    return list.find((x) => PART_ACTIVE.has(x.state)) || list[0] || null;
  }
  // select a card of the map (null: nothing, the pool card shows)
  function partSelect(id, fromMap) {
    const x = id != null ? partSeatOfNode(id) : null;
    if (id != null && x && x.slug && x.kind !== "compute") { focusSeat(x.slug, fromMap); return; }
    S.partSel = id;
    if (S.partMap) S.partMap.select(id);
    if (id != null) {
      S.dom.panel.classList.add("open");
      if (S.pane) closePane();      // another card (or a compute seat, which has no project): no pane of mine to show
    }
    syncHash(null);
    if (S.partData) renderParticipantPanel(S.partData);
  }

  // ---- sidebar ----
  function renderParticipantPanel(p) {
    const el = S.dom.root.querySelector(".ge-part-panel");
    const sel = S.partSel, node = partNode(sel), mine = sel != null ? partSeatOfNode(sel) : null;
    const view = mine ? "seat:" + mine.sid : node ? "node:" + sel : "pool";
    const top = el.dataset.view === view ? el.scrollTop : 0;
    el.dataset.view = view;
    const back = sel != null ? h("button", { class: "ge-btn sm ge-part-back", type: "button", title: "Back to the pool card", onclick: () => partSelect(null) },
      h("span", { html: I.back }), "Pool") : null;
    let kids;
    if (mine) kids = [back, ...partSeatInspector(p, mine, node)];
    else if (node) kids = [back, ...partNodeInspector(p, node)];
    else kids = partOverview(p);
    el.replaceChildren(...keep(kids));
    el.scrollTop = top;
  }
  function partCard(p) {          // the pool card: the owner's /stats "pool" fields, what the join knows otherwise
    const c = (S.partStats && S.partStats.pool) || {};
    const owner = p.owner || {};
    const seats = { agent: { total: 0, filled: 0 }, compute: { total: 0, filled: 0 } };
    const cs = c.seats;
    if (cs && typeof cs === "object" && !Array.isArray(cs) && (cs.agent || cs.compute || cs.worker)) {
      for (const [k, v] of Object.entries(cs)) { const kk = k === "compute" ? "compute" : "agent"; if (v && typeof v === "object") { seats[kk].total += +v.total || +v.seats || 0; seats[kk].filled += +v.filled || 0; } }
    } else if (Array.isArray(cs)) {
      for (const v of cs) { const kk = v && v.kind === "compute" ? "compute" : "agent"; if (v) { seats[kk].total += +v.total || +v.seats || 0; seats[kk].filled += +v.filled || 0; } }
    } else {
      for (const n of Array.isArray(partSnap().nodes) ? partSnap().nodes : []) {
        if (!n || n.kind !== "pool") continue;
        const kk = (n.pool_kind || n.seat_kind) === "compute" ? "compute" : "agent";
        seats[kk].total += +n.seats || 0;
        seats[kk].filled += typeof n.filled === "number" ? n.filled : n.filled ? 1 : 0;
      }
    }
    const files = typeof c.files_enabled === "boolean" ? c.files_enabled : typeof c.files === "boolean" ? c.files : c.files && typeof c.files === "object" ? !!c.files.enabled : null;
    return {
      name: c.public_name || c.name || p.pool_name || "Pool",
      owner: c.owner_name || (c.owner && c.owner.name) || owner.name || owner.url || "",
      address: c.address || c.address_line || c.url || "",
      motd: c.motd != null && !p.motd ? String(c.motd) : String(p.motd || ""),
      motd_updated_at: p.motd_updated_at || c.motd_updated_at || "",
      seats, participants: c.participants != null ? +c.participants : null,
      created_at: c.created_at || "", kb_mode: c.kb_mode || "", files, approve_joins: c.approve_joins || "",
      schedule: c.schedule || c.window || null, description: p.description || c.description || "",
    };
  }
  function relAgo(v) {
    const t = ts(v);
    if (!t) return "";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 45) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    if (s < 86400 * 14) return `${Math.round(s / 86400)} d ago`;
    return "on " + new Date(t).toLocaleDateString();
  }
  function scheduleText(w) {
    if (!w) return "";
    if (typeof w === "string") return w;
    if (typeof w === "object") {
      const a = w.start || w.from || "", b = w.end || w.to || "", days = Array.isArray(w.days) ? w.days.join(", ") : (w.days || "");
      return [a && b ? `${a}–${b}` : "", days, w.tz || w.timezone || ""].filter(Boolean).join(" · ");
    }
    return String(w);
  }
  const seatsText = (o) => [o.agent.total ? `Workers ${o.agent.filled}/${o.agent.total}` : "", o.compute.total ? `Compute ${o.compute.filled}/${o.compute.total}` : ""].filter(Boolean).join(" · ") || "—";
  function motdBlock(card, p, opts = {}) {
    if (!card.motd) return opts.always ? h("div", { class: "ge-part-motd empty" }, h("div", { class: "ge-part-sub" }, "Message from the owner"), h("div", { class: "ge-note" }, "No message from the owner.")) : null;
    const unseen = motdUnseen(p);
    if (unseen && !opts.peek && S.motdNew !== p.motd_updated_at) {      // shown: it counts as read (the badge stays for this visit)
      S.motdNew = p.motd_updated_at;
      if (p.jid) api("POST", `/api/pools/${encodeURIComponent(p.jid)}/seen`, { motd: true }).catch(() => {});
    }
    const isNew = unseen || (S.motdNew && S.motdNew === p.motd_updated_at);
    return h("section", { class: "ge-part-motd" + (isNew ? " new" : ""), "aria-label": "Message from the pool owner" },
      h("div", { class: "ge-part-motd-h" }, h("span", { class: "ge-part-sub" }, "Message from the owner"),
        isNew ? h("span", { class: "ge-part-new", title: "The owner changed this message since you last saw it" }, "New") : null,
        card.motd_updated_at ? h("span", { class: "ge-part-when", title: new Date(ts(card.motd_updated_at)).toLocaleString() }, "updated " + relAgo(card.motd_updated_at)) : null),
      h("p", { class: "ge-part-motd-t" }, card.motd));
  }
  async function applyForSeat(nid) {
    const P = window.OrkPools;
    let fn = P && P.applySeat;
    if (!fn) { try { if (typeof ensurePools === "function" && (await ensurePools())) fn = window.OrkPools && window.OrkPools.applySeat; } catch (e) {} }
    const jid = S.partData && S.partData.jid;
    if (!fn || !jid) { toast("Applying for another seat is not available on this Ork yet", "err"); return; }
    try { await fn(jid, nid || undefined); } catch (e) { toast("Error: " + e.message, "err"); }
    if (S.open && S.part) { S.partSig = null; loadParticipant(); }
  }
  // a seat applied for from the wizard (pools.js): the map and the seat list show it at once
  window.addEventListener("ork:pool-applied", () => { if (S.open && S.part) { S.partSig = null; loadParticipant(); } });
  async function partReleaseSeat(p, x) {
    let ok = false;
    try { ok = await confirmDialog(`Release the seat "${x.node_name || "seat"}"?`,
      `Only this seat is released and ${(p.owner && p.owner.name) || "the owner"} is told; your other seats in the pool stay. ` +
      "The seat's project and its files stay here.", "Release seat"); } catch (e) {}
    if (!ok) return;
    try { await api("POST", `/api/pools/${encodeURIComponent(x.jid || p.jid)}/seats/${encodeURIComponent(x.sid)}/leave`); toast(`Seat "${x.node_name || "seat"}" released`, "ok"); S.partSig = null; loadParticipant(); }
    catch (e) { toast("Error: " + e.message, "err"); }
  }
  function partSeatsList(p) {
    const all = p.seats || [], now = all.filter((x) => PART_ACTIVE.has(x.state));
    return (now.length ? now : all).map((x) => h("div", { class: "ge-part-seat" + ((x.slug && S.pane && S.pane.slug === x.slug) || (S.partSel && String(x.nid) === bareNid(S.partSel)) ? " sel" : "") },
      h("span", { class: `gp-ins-icon ${x.kind === "compute" ? "compute" : "agent"}`, html: x.kind === "compute" ? I.cpu : I.bot }),
      h("div", { class: "gp-who" },
        h("button", { class: "ge-part-open", type: "button", title: "Inspect this seat" + (x.slug && x.kind !== "compute" ? " and show its project below the map" : ""), onclick: () => partSelectSeat(x) }, x.node_name || x.slug || "seat"),
        h("span", { class: "s" }, `${x.kind === "compute" ? "Compute" : "Worker"} seat · ${x.paused ? "paused" : PART_ST[x.state] || x.state}`),
        partNeed(S.partData, x.sid).length ? h("span", { class: "ge-chip warn", title: "Tasks waiting for you", onclick: () => partSelectSeat(x) }, h("b", {}, partNeed(S.partData, x.sid).length), " need you") : null)));
  }
  function partSelectSeat(x) {
    const node = (Array.isArray(partSnap().nodes) ? partSnap().nodes : []).find((n) => n && n.kind === "pool" && bareNid(n.id) === String(x.nid));
    if (x.slug && x.kind !== "compute") { focusSeat(x.slug); return; }
    partSelect(node ? String(node.id) : "pool:" + x.nid);
    if (node && S.partMap) requestAnimationFrame(() => { if (S.partMap) S.partMap.reveal(String(node.id)); });
  }
  function partOverview(p) {
    const card = partCard(p), owner = p.owner || {};
    const KB = { off: "Off", read: "Seats can read the shared pages", read_write: "Seats can read and write the shared pages" };
    const AJ = { manual: "The owner approves each request", auto_if_fit: "Automatic when the seat fits", auto: "Automatic" };
    const dl = h("dl", { class: "ge-part-dl" });
    const row = (k, v, extra) => { if (v == null || v === "") return; dl.append(h("dt", {}, k), h("dd", {}, v, extra || null)); };
    row("Owner", card.owner || "—");
    if (card.address) row("Address", h("span", { class: "mono ge-part-addr", title: card.address }, card.address), copyBtn(card.address, "Address", { class: "ge-btn sm gp-copy ge-part-copy" }));
    row("Seats", seatsText(card.seats));
    if (card.participants != null) row("Participants", String(card.participants));
    row("State", (PART_ST[p.state] || p.state) + (p.detail && !p.active ? ` — ${p.detail}` : ""));
    if (card.kb_mode) row("Knowledgebase", KB[card.kb_mode] || card.kb_mode);
    if (card.files != null) row("Files", card.files ? "Attachments allowed" : "Text only");
    if (card.approve_joins) row("Joining", AJ[card.approve_joins] || card.approve_joins);
    if (card.schedule) row("Schedule", scheduleText(card.schedule));
    if (card.created_at) row("Created", new Date(ts(card.created_at)).toLocaleDateString());
    if (owner.fingerprint) row("Fingerprint", h("span", { class: "mono" }, owner.fingerprint));
    const canApply = !!p.active && !!p.jid;
    return [
      h("div", { class: "ge-part-h" }, h("span", { class: "gp-ins-icon agent", html: I.pool }), h("b", {}, card.name)),
      h("div", { class: "ge-note" }, `You joined this pool: the graph and the pool belong to ${card.owner || "its owner"}. You see what the owner shares; you cannot change it. Click one of your seats to inspect it.`),
      dl,
      card.description && card.description !== card.motd ? h("p", { class: "ge-part-desc" }, card.description) : null,
      motdBlock(card, p),
      activitySec(),
      h("div", { class: "ge-part-sub" }, "Your seats"),
      ...((p.seats || []).length ? partSeatsList(p) : [h("div", { class: "ge-note" }, "No seat.")]),
      h("div", { class: "ge-acts" },
        canApply ? h("button", { class: "ge-btn sm primary", type: "button", title: "Take another open seat of this pool, with the Ork you joined with", onclick: () => applyForSeat(), html: `${I.plus}<span>Apply for another seat</span>` }) : null),
    ];
  }

  // ---- activity chart: inline SVG, 6-hour stacked bars over the last 7 days (tasks, reports, compute requests) ----
  const ACT_SERIES = [["tasks", "Tasks", "task"], ["reports", "Reports", "report"], ["compute_requests", "Compute requests", "compute request"]];
  function actBuckets(st) {
    const H = 3600e3, B = 6 * H, n = Math.max(1, Math.round((+st.window_h || 168) / 6));
    const end = Math.floor(Date.now() / B) * B;          // the start of the current bucket
    const out = Array.from({ length: n }, (_, i) => ({ t: end - (n - 1 - i) * B, tasks: 0, reports: 0, compute_requests: 0, seats_live: 0 }));
    for (const x of Array.isArray(st.series) ? st.series : []) {
      const t = ts(x && x.t);
      if (!t) continue;
      const i = n - 1 - Math.floor((end - Math.floor(t / B) * B) / B);
      if (i < 0 || i >= n) continue;
      for (const [k] of ACT_SERIES) out[i][k] += Math.max(0, +x[k] || 0);
      out[i].seats_live = Math.max(out[i].seats_live, +x.seats_live || 0);
    }
    return out;
  }
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  function activitySec() {
    const st = S.partStats;
    const sec = h("section", { class: "ge-part-act", "aria-label": "Pool activity" }, h("div", { class: "ge-part-sub" }, "Activity · last 7 days"));
    if (st === undefined) { sec.append(h("div", { class: "ge-note" }, "Loading the pool's activity…")); return sec; }
    if (!st) {
      sec.append(h("div", { class: "ge-note" }, S.partStatsErr ? "The owner's Ork does not share activity yet." : "No activity data."),
        h("button", { class: "ge-btn sm", type: "button", onclick: () => { S.partStats = undefined; renderParticipantPanel(S.partData); loadPartStats(); } }, "Retry"));
      return sec;
    }
    const buckets = actBuckets(st), totals = st.totals || {}, you = st.you || {};
    const sum = (k) => (totals[k] != null ? +totals[k] : buckets.reduce((a, b) => a + b[k], 0));
    sec.append(activityChart(buckets));
    sec.append(h("ul", { class: "ge-act-legend" }, ACT_SERIES.map(([k, label]) =>
      h("li", {}, h("i", { class: `sw ${k}`, "aria-hidden": "true" }), h("span", {}, label), h("b", {}, String(sum(k)))))));
    sec.append(h("div", { class: "ge-act-you" }, h("span", {}, "You"),
      ACT_SERIES.map(([k, , w]) => h("span", {}, h("b", {}, String(+you[k] || 0)), " " + (+you[k] === 1 ? w : w + "s")))));
    // the same numbers as a table (screen readers, exact values)
    const days = new Map();
    for (const b of buckets) {
      const d = new Date(b.t), key = d.toDateString();
      const r = days.get(key) || { label: d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }), tasks: 0, reports: 0, compute_requests: 0 };
      for (const [k] of ACT_SERIES) r[k] += b[k];
      days.set(key, r);
    }
    sec.append(h("details", { class: "ge-act-table" }, h("summary", {}, "Show as a table"),
      h("table", {}, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Day"), ACT_SERIES.map(([, l]) => h("th", { scope: "col" }, l)))),
        h("tbody", {}, [...days.values()].map((r) => h("tr", {}, h("th", { scope: "row" }, r.label), ACT_SERIES.map(([k]) => h("td", {}, String(r[k])))))))));
    return sec;
  }
  function activityChart(buckets) {
    const W = 280, Hh = 116, L = 26, R = 4, T = 8, Bm = 20, pw = W - L - R, ph = Hh - T - Bm;
    const n = buckets.length, slot = pw / n, bw = Math.max(1, slot - 2);
    const tot = (b) => b.tasks + b.reports + b.compute_requests;
    const max = Math.max(0, ...buckets.map(tot));
    const nice = max <= 4 ? Math.max(1, max) : (() => { const p = Math.pow(10, Math.floor(Math.log10(max))); return Math.ceil(max / p * 2) / 2 * p; })();
    const y = (v) => T + ph - (v / nice) * ph;
    const all = buckets.reduce((a, b) => a + tot(b), 0);
    const svg = svgEl("svg", { class: "ge-act-chart", viewBox: `0 0 ${W} ${Hh}`, role: "img",
      "aria-label": all ? `Pool activity over the last 7 days, in 6-hour steps: ${ACT_SERIES.map(([k, l]) => `${buckets.reduce((a, b) => a + b[k], 0)} ${l.toLowerCase()}`).join(", ")}. Busiest step: ${max}.` : "No pool activity in the last 7 days." });
    const ttl = svgEl("title", {}); ttl.textContent = svg.getAttribute("aria-label"); svg.append(ttl);
    for (const v of Number.isInteger(nice / 2) ? [0, nice / 2, nice] : [0, nice]) {           // recessive grid
      svg.append(svgEl("line", { class: "g" + (v === 0 ? " base" : ""), x1: L, x2: W - R, y1: y(v), y2: y(v) }));
      const t = svgEl("text", { class: "ax", x: L - 5, y: y(v) + 3, "text-anchor": "end" }); t.textContent = String(Math.round(v * 10) / 10); svg.append(t);
    }
    buckets.forEach((b, i) => {
      const x = L + i * slot + (slot - bw) / 2, d = new Date(b.t);
      if (d.getHours() < 6) {          // the first step of a day: its name under the axis
        const cx = L + i * slot + 2 * slot;
        if (cx < W - R - 8) { const t = svgEl("text", { class: "ax", x: cx, y: Hh - 6, "text-anchor": "middle" }); t.textContent = d.toLocaleDateString(undefined, { weekday: "short" }); svg.append(t); }
        if (i) svg.append(svgEl("line", { class: "g day", x1: L + i * slot, x2: L + i * slot, y1: T, y2: T + ph }));
      }
      let acc = 0;
      for (const [k] of ACT_SERIES) {
        if (!b[k]) continue;
        const y0 = y(acc), y1 = y(acc + b[k]);
        svg.append(svgEl("rect", { class: `bar ${k}`, x, y: y1, width: bw, height: Math.max(1, y0 - y1 - (acc ? 1 : 0)), rx: Math.min(1.5, bw / 2) }));
        acc += b[k];
      }
      const hit = svgEl("rect", { class: "hit", x: L + i * slot, y: T, width: slot, height: ph });
      const tt = svgEl("title", {});
      const until = new Date(b.t + 6 * 3600e3);
      tt.textContent = `${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}–${until.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}: ` +
        ACT_SERIES.map(([k, , w]) => plural(b[k], w)).join(", ") + (b.seats_live ? `; ${plural(b.seats_live, "seat")} live` : "");
      hit.append(tt); svg.append(hit);
    });
    if (!all) { const t = svgEl("text", { class: "empty", x: L + pw / 2, y: T + ph / 2, "text-anchor": "middle" }); t.textContent = "No activity yet"; svg.append(t); }
    return h("div", { class: "ge-act-wrap" }, svg);
  }

  // ---- tasks waiting for the participant (approve the task, release the answer) ----
  const partNeed = (p, sid) => ((p && p.inbox) || []).filter((t) => !sid || t.sid === sid);
  function partChips(p) {
    const need = partNeed(p);
    if (!need.length) { S.dom.chips.replaceChildren(); return; }
    const first = (p.seats || []).find((x) => x.sid === need[0].sid);
    S.dom.chips.replaceChildren(h("span", { class: "ge-chip warn", title: "Tasks from the pool waiting for you: click to see them",
      onclick: () => { if (first) partSelectSeat(first); } }, h("b", {}, need.length), need.length === 1 ? " needs you" : " need you"));
  }
  function partTasks(p, x) {
    const list = partNeed(p, x.sid);
    if (!list.length) return null;
    const act = (t, op, label, cls, btns) => {
      const b = h("button", { class: `ge-btn sm ${cls}`, type: "button" }, label);
      b.onclick = async () => {
        for (const y of btns) y.disabled = true;
        try {
          await api("POST", `/api/pools/inbox/${encodeURIComponent(t.id)}/${op}`);
          toast({ accept: "Accepted: typed into the chat when it is idle", reject: "Rejected", send_reply: "Answer sent", drop_reply: "Answer withheld" }[op], "ok");
          S.partSig = null; await loadParticipant();
        } catch (e) { toast("Error: " + e.message, "err"); for (const y of btns) y.disabled = false; }
      };
      btns.push(b); return b;
    };
    const cards = list.map((t) => {
      const btns = [], review = t.state === "reply_review";
      const rep = (t.reply && t.reply.text) || "";
      const held = (t.reply && t.reply.held_files) || [];
      return h("div", { class: "ge-ptask" },
        h("div", { class: "ge-mf" }, h("span", { class: "ge-state s-pending_approval" }, review ? "answer to review" : "to approve"),
          t.from_label ? h("span", {}, "from " + t.from_label) : null, h("span", { title: t.created_at || "" }, ago(t.created_at))),
        h("div", { class: "ge-ptask-text" }, t.text || ""),
        (t.files || []).length ? h("div", { class: "ge-note" }, "Files: " + t.files.map((f) => f.name || "file").join(", ")) : null,
        review && rep ? h("div", { class: "ge-ptask-reply" }, h("b", {}, "Answer: "), rep) : null,
        review && held.length ? h("div", { class: "ge-note" }, "Held files: " + held.map((f) => f.name || "file").join(", ")) : null,
        h("div", { class: "ge-acts" }, ...(review
          ? [act(t, "send_reply", "Send answer", "ok", btns), act(t, "drop_reply", "Withhold", "danger", btns)]
          : [act(t, "accept", "Accept", "ok", btns), act(t, "reject", "Reject", "danger", btns)])));
    });
    return h("div", { class: "ge-sec" }, h("h4", {}, `Waiting for you (${list.length})`), ...cards);
  }

  // ---- my seat in the sidebar: what it does, how it is doing, pause / test / leave ----
  function partSeatInspector(p, x, node) {
    const compute = x.kind === "compute", st = x.stats || {}, ended = ["left", "removed", "rejected"].includes(x.state);
    const role = (node && node.description) || x.description || x.role || "";
    const stateL = x.paused ? "paused" : PART_ST[x.state] || x.state;
    const dl = h("dl", { class: "ge-part-dl" });
    const row = (k, v) => { if (v != null && v !== "") dl.append(h("dt", {}, k), h("dd", {}, v)); };
    row("State", stateL + (x.detail ? ` — ${x.detail}` : ""));
    if (compute) {
      const ep = x.endpoint || {};
      if (ep.url) { let host = ep.url; try { host = new URL(ep.url).host; } catch (e) {} row("Endpoint", h("span", { class: "mono" }, host)); }
      if ((ep.models || []).length) row("Models", modelIds(ep.models).join(", "));
      row("Requests", String(+st.requests || 0));
      if (+st.tps) row("Speed", `${Math.round(+st.tps * 10) / 10} tok/s`);
      if (st.tokens_today != null) row("Tokens today", String(st.tokens_today));
    } else {
      row("Tasks", String(+st.tasks || 0));
      row("Answered", String(+st.answered || 0));
      if (x.queue) row("Waiting", String(x.queue));
    }
    if (x.budget_left != null && x.budget_left !== "") row("Budget left", String(x.budget_left));
    let lim = "";
    try { if (window.OrkPools && window.OrkPools.limitsSummary) lim = window.OrkPools.limitsSummary(x.limits || {}, x.kind) || ""; } catch (e) {}
    if (lim) row("Limits", lim);
    const acts = h("div", { class: "ge-acts" });
    if (x.slug && !compute) {
      if (!(S.pane && S.pane.slug === x.slug)) acts.append(h("button", { class: "ge-btn sm", type: "button", title: "Show its chat and files below the map", onclick: () => focusSeat(x.slug), html: `${I.split}<span>Show below</span>` }));
      acts.append(h("button", { class: "ge-btn sm", type: "button", onclick: () => openChat(x.slug), html: `${I.ext}<span>Open chat</span>` }));
    }
    if (!ended && x.state !== "pending") {
      const pb = h("button", { class: "ge-btn sm", type: "button", html: `${x.paused ? I.play : I.pause}<span>${x.paused ? "Resume" : "Pause"}</span>`,
        title: x.paused ? "Take tasks again" : "Stop taking tasks for now (the seat stays yours)" });
      pb.onclick = async () => {
        pb.disabled = true;
        try { await api("PUT", `/api/pools/seats/${encodeURIComponent(x.sid)}`, { paused: !x.paused }); toast(x.paused ? "Seat resumed" : "Seat paused", "ok"); S.partSig = null; await loadParticipant(); }
        catch (e) { toast("Error: " + e.message, "err"); pb.disabled = false; }
      };
      acts.append(pb);
      if (compute) {
        const tb = h("button", { class: "ge-btn sm", type: "button", title: "Measure tokens/s now", html: `${I.probe}<span>Test</span>` });
        tb.onclick = async () => {
          tb.disabled = true;
          try { await api("POST", `/api/pools/seats/${encodeURIComponent(x.sid)}/probe`); toast("Test started: the result shows here in a moment", "ok"); setTimeout(() => { S.partSig = null; loadParticipant(); }, 4000); }
          catch (e) { toast("Error: " + e.message, "err"); }
          tb.disabled = false;
        };
        acts.append(tb);
        if (window.OrkPools && window.OrkPools.computeSeatDialog) acts.append(h("button", { class: "ge-btn sm", type: "button", onclick: () => window.OrkPools.computeSeatDialog(x.jid || p.jid, x.sid) }, "Details…"));
      }
    }
    const leave = !ended && (x.jid || p.jid) ? h("button", { class: "ge-btn sm danger", type: "button", title: "Leave the pool: your seats in it are released",
      html: `${I.door}<span>Leave pool…</span>`, onclick: () => partLeave(p, x.jid || p.jid) }) : null;
    const others = (p.seats || []).filter((y) => y.sid !== x.sid && (y.jid || p.jid) === (x.jid || p.jid) && PART_ACTIVE.has(y.state)).length;
    const release = leave && x.sid && others ? h("button", { class: "ge-btn sm", type: "button", title: "Release only this seat: your other seats in the pool stay",
      onclick: () => partReleaseSeat(p, x) }, "Release this seat") : null;
    return [
      h("div", { class: "ge-ins-head" }, h("span", { class: `gp-ins-icon ${compute ? "compute" : "agent"}`, html: compute ? I.cpu : I.bot }),
        h("div", {}, h("div", { class: "t" }, x.node_name || (node && node.name) || "Seat"), h("div", { class: "s" }, `Your ${compute ? "compute" : "worker"} seat · ${stateL}`))),
      partTasks(p, x),
      h("div", { class: "ge-sec" }, h("h4", {}, "Role"), role ? h("p", { class: "ge-part-desc" }, role) : h("div", { class: "ge-note" }, "The owner gave no role description.")),
      h("div", { class: "ge-sec" }, h("h4", {}, "This seat"), dl),
      acts.childNodes.length ? h("div", { class: "ge-sec" }, acts) : null,
      leave ? h("div", { class: "ge-sec" }, h("div", { class: "ge-acts" }, release, leave)) : null,
    ];
  }
  async function partLeave(p, jid) {
    const n = (p.seats || []).filter((x) => (x.jid || p.jid) === jid && PART_ACTIVE.has(x.state)).length;
    let ok = false;
    try { ok = await confirmDialog(`Leave the pool "${p.pool_name || "pool"}"?`,
      (n > 1 ? `All ${n} of your seats in this pool are released` : "Your seat is released") + ` and ${(p.owner && p.owner.name) || "the owner"} is told. ` +
      "Seat projects and their files stay here: delete the workspace from the home page if you no longer need them.", "Leave pool"); } catch (e) {}
    if (!ok) return;
    try { await api("POST", `/api/pools/${encodeURIComponent(jid)}/leave`); toast(`You left "${p.pool_name || "the pool"}"`, "ok"); S.partSig = null; loadParticipant(); }
    catch (e) { toast("Error: " + e.message, "err"); }
  }
  // ---- any other card ----
  function partNodeInspector(p, n) {
    const kind = n.kind === "pool" ? ((n.pool_kind || n.seat_kind) === "compute" ? "compute" : "agent") : n.kind === "hidden" ? "hidden" : "project";
    const seats = +n.seats || 0, filled = typeof n.filled === "number" ? n.filled : n.filled ? 1 : 0;
    const what = kind === "compute" ? "Compute seat" : kind === "agent" ? "Worker seat" : kind === "hidden" ? "Not shared" : (n.role === "master" ? "The owner's master project" : "The owner's project");
    const stL = kind === "agent" || kind === "compute" ? (n.open ? "open" : seats && filled >= seats ? "filled" : "closed") : (n.state || "");
    const icon = kind === "compute" ? I.cpu : kind === "agent" ? I.bot : kind === "hidden" ? I.off : n.role === "master" ? I.crownS : I.worker;
    const canApply = (kind === "agent" || kind === "compute") && n.open && p.active && p.jid;
    return [
      h("div", { class: "ge-ins-head" }, h("span", { class: `gp-ins-icon ${kind === "compute" ? "compute" : kind === "agent" ? "agent" : "proj"}`, html: icon }),
        h("div", {}, h("div", { class: "t" }, n.name || "Node"), h("div", { class: "s" }, [what, seats ? `${filled}/${seats} filled` : "", stL].filter(Boolean).join(" · ")))),
      kind === "hidden" ? h("div", { class: "ge-note" }, "The owner does not share these nodes with participants.")
        : h("div", { class: "ge-sec" }, h("h4", {}, kind === "project" ? "About" : "Role"),
          n.description ? h("p", { class: "ge-part-desc" }, n.description) : h("div", { class: "ge-note" }, kind === "project" ? "A project of the pool owner: it sends tasks to the seats it is linked to." : "No role description.")),
      canApply ? h("div", { class: "ge-sec" }, h("div", { class: "ge-note" }, "This seat is open: you can apply with the Ork you joined with, no new invite needed."),
        h("div", { class: "ge-acts" }, h("button", { class: "ge-btn sm primary", type: "button", onclick: () => applyForSeat(bareNid(n.id)), html: `${I.plus}<span>Apply for this seat</span>` }))) : null,
    ];
  }

  // ---- the first visit: welcome, the owner's message, a few numbers, your seat(s) ----
  function welcomeDialog(p) {
    const card = partCard(p), st = S.partStats || null, totals = (st && st.totals) || {};
    const mine = (p.seats || []).filter((x) => PART_ACTIVE.has(x.state));
    const stat = (v, l) => h("div", { class: "ge-wstat" }, h("b", {}, String(v)), h("span", {}, l));
    let marked = false;
    const mark = () => { if (marked || !p.jid) return; marked = true; api("POST", `/api/pools/${encodeURIComponent(p.jid)}/seen`, { welcome: true }).catch(() => {}); };
    const got = h("button", { class: "ge-btn primary", type: "button", onclick: () => closeDialog() }, "Got it");
    const box = dialog(`Welcome to ${card.name}`, [
      h("p", { class: "ge-wlead" }, `A pool of ${card.owner || "another Ork"}. Your seats work for it from this Ork; the map shows what the owner shares.`),
      motdBlock(card, p, { always: true }),
      h("div", { class: "ge-wstats" },
        card.seats.agent.total ? stat(`${card.seats.agent.filled}/${card.seats.agent.total}`, "worker seats filled") : null,
        card.seats.compute.total ? stat(`${card.seats.compute.filled}/${card.seats.compute.total}`, "compute seats filled") : null,
        card.participants != null ? stat(card.participants, card.participants === 1 ? "participant" : "participants") : null,
        st ? stat(+totals.tasks || 0, "tasks · 7 days") : null,
        st ? stat(+totals.reports || 0, "reports · 7 days") : null,
        st && +totals.compute_requests ? stat(+totals.compute_requests, "compute requests · 7 days") : null),
      h("div", { class: "ge-part-sub" }, mine.length === 1 ? "Your seat" : "Your seats"),
      mine.length ? h("ul", { class: "ge-wseats" }, mine.map((x) => h("li", {}, h("span", { class: `gp-ins-icon ${x.kind === "compute" ? "compute" : "agent"}`, html: x.kind === "compute" ? I.cpu : I.bot }),
        h("b", {}, x.node_name || "seat"), h("span", { class: "s" }, ` · ${x.kind === "compute" ? "compute" : "worker"} · ${x.paused ? "paused" : PART_ST[x.state] || x.state}`))))
        : h("div", { class: "ge-note" }, "No seat yet: your request waits for the owner."),
      h("div", { class: "ge-note" }, "Click one of your seats on the map to inspect it; with nothing selected the sidebar shows the pool and its activity."),
    ], [got], { cls: "ge-welcome", icon: I.pool, onClose: mark });
    setTimeout(() => { try { got.focus(); } catch (e) {} }, 0);
    return box;
  }

  // C1 in a participant workspace: focus = the local project of one of my seats
  function focusSeat(slug, fromMap) {
    const x = partSeat(slug);
    if (!x) { toast("That seat is not one of yours in this pool", "err"); syncHash(null); return; }
    const node = (Array.isArray(partSnap().nodes) ? partSnap().nodes : []).find((n) => n && bareNid(n.id) === String(x.nid));
    S.partSel = node ? String(node.id) : "pool:" + x.nid;
    if (S.partMap) S.partMap.select(S.partSel);
    S.dom.panel.classList.add("open");
    if (paneMem().c) paneSave({ c: false });
    openPane(slug, true);
    syncHash(slug);
    if (S.partData) renderParticipantPanel(S.partData);
    if (!fromMap && node) requestAnimationFrame(() => requestAnimationFrame(() => { if (S.partMap) S.partMap.reveal(String(node.id)); }));
  }

  window.OrkGraphMap = { mount: mountMap };
})();
