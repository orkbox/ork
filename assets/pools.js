// Pools, participant side (docs/pools.md, "UI → Participant"): the Join wizard, the Pool side
// panel of a seat project, the signature key in Settings → Other, and a watcher that says when a
// pending seat goes live. Loaded by ensurePools() in index.html; uses its globals (notify,
// confirmDialog, secretsApi, loadHarnesses, harnessState, ensureGraphEditor, loadProjects, state).
(function () {
  "use strict";
  const $id = (id) => document.getElementById(id);

  // h("div", {class, text, title, onclick, ...}, ...children): props that exist on the element are
  // set as properties, the others as attributes.
  function h(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k === "style") n.style.cssText = v;
      else if (k.startsWith("on") || (k in n && k !== "list")) n[k] = v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat(3)) if (c != null && c !== false) n.append(c);
    return n;
  }
  const api = (method, url, body) => secretsApi(method, url, body);
  const enc = encodeURIComponent;
  const num = (v) => (v == null || v === "" || isNaN(Number(v)) ? null : Number(v));
  const fmtInt = (v) => (num(v) == null ? "—" : Number(v) >= 10000 ? Math.round(Number(v) / 1000) + "k" : String(Math.round(Number(v))));
  const toMs = (v) => (v == null ? null : typeof v === "number" ? (v < 1e12 ? v * 1000 : v) : Date.parse(v) || null);
  function ago(v) {
    const t = toMs(v);
    if (!t) return "";
    const s = Math.max(0, Math.round((Date.now() - t) / 1000));
    if (s < 45) return "just now";
    if (s < 5400) return Math.max(1, Math.round(s / 60)) + " min ago";
    if (s < 172800) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " d ago";
  }
  const ownerName = (j) => (j && ((j.owner && j.owner.name) || j.owner_name || (typeof j.owner === "string" ? j.owner : ""))) || "the owner";
  const ownerFp = (j) => (j && ((j.owner && j.owner.fingerprint) || j.owner_fingerprint)) || "";
  const poolName = (j) => (j && (j.pool_name || (j.pool && j.pool.name) || j.pool)) || "pool";
  const seatName = (s) => (s && (s.node_name || s.name || s.nid)) || "seat";
  const fmtCtx = (n) => (n >= 1024 ? `${Math.round(n / 1024)}k` : String(n));      // 32768 → "32k"
  function hostOf(u) { try { return new URL(u).host; } catch (e) { return u || ""; } }

  // ---------- words and states ----------
  const SEAT_STATE = {
    pending: ["waiting for approval", "warn"], probing: ["being tested", "warn"], live: ["live", "ok"],
    paused: ["paused", "plain"], left: ["left", "plain"], removed: ["removed by the owner", "bad"],
    rejected: ["declined", "bad"], error: ["error", "bad"], ended: ["pool ended", "bad"],
  };
  // the owner's definitive answer (deleted pool, removed, unknown join), as a sentence
  const endedText = (j) => { const d = (j && j.detail) || "the pool ended"; return d.charAt(0).toUpperCase() + d.slice(1) + "."; };
  function seatState(s) {
    if (!s) return ["unknown", "plain"];
    if (s.paused && (s.state === "live" || !s.state)) return SEAT_STATE.paused;
    return SEAT_STATE[s.state] || [s.state || "unknown", "plain"];
  }
  const pill = (pair, title) => h("span", { class: "pill " + pair[1], text: pair[0], title });
  const TASK_STATE = {
    pending_approval: ["needs you", "warn"], queued: ["queued", "plain"], delivering: ["delivering", "act"],
    working: ["working", "act"], answered: ["answered", "ok"], rejected: ["rejected", "bad"],
    failed: ["failed", "bad"], expired: ["expired", "bad"], cancelled: ["cancelled", "plain"],
    fetching: ["receiving files", "act"], reply_review: ["review answer", "warn"],
  };
  const NEEDS_YOU = new Set(["pending_approval", "reply_review"]);
  const MAP_MODE = { full: "the whole graph (read-only)", neighbourhood: "your neighbourhood", seat: "your seat only", none: "no map" };
  const APPROVE = { manual: "The owner approves each join", auto: "Joins are accepted at once",
    auto_if_fit: "Accepted at once if your machine fits" };

  // ---------- limits ----------
  const PRESETS = {
    light:   { label: "Light",   sub: "5 tasks/h · you approve each", v: { tasks_per_hour: 5,  tasks_per_day: 40,  approve_tasks: true } },
    normal:  { label: "Normal",  sub: "20 tasks/h · you approve each", v: { tasks_per_hour: 20, tasks_per_day: 200, approve_tasks: true } },
    trusted: { label: "Trusted", sub: "60 tasks/h · accepted at once", v: { tasks_per_hour: 60, tasks_per_day: 600, approve_tasks: false } },
  };
  const blankLimits = () => ({ ...PRESETS.normal.v, active_hours: "", budget_tokens_day: null, max_tokens: null });
  function presetOf(l) {
    if (!l) return "normal";
    for (const [k, p] of Object.entries(PRESETS)) {
      if (Object.entries(p.v).every(([f, v]) => (l[f] ?? null) === v) && !num(l.budget_tokens_day) && !num(l.max_tokens)) return k;
    }
    return "custom";
  }
  function limitsSummary(l, kind) {
    if (!l) return "Not set";
    const parts = [];
    if (num(l.tasks_per_hour) != null) parts.push(`${l.tasks_per_hour} ${kind === "compute" ? "requests" : "tasks"}/h`);
    if (num(l.tasks_per_day) != null) parts.push(`${l.tasks_per_day}/day`);
    if (kind !== "compute") parts.push(l.approve_tasks === false ? "accepted at once" : "you approve each task");
    if (l.active_hours) parts.push(`active ${String(l.active_hours).replace("-", "–")}`);
    if (num(l.budget_tokens_day)) parts.push(`${fmtInt(l.budget_tokens_day)} tokens/day`);
    if (num(l.max_tokens)) parts.push(`max ${fmtInt(l.max_tokens)} tokens/request`);
    return parts.join(" · ");
  }
  // Preset buttons + Advanced fields. `L` is edited in place; onChange() after every change.
  function limitsEditor(L, onChange, opts = {}) {
    const wrap = h("div", { class: "pl-limits" });
    const seg = h("div", { class: "pl-seg", role: "radiogroup", "aria-label": "Limits" });
    const fields = {};
    const sync = () => {
      const cur = presetOf(L);
      for (const b of seg.children) b.classList.toggle("sel", b.dataset.k === cur);
      for (const [k, inp] of Object.entries(fields)) {
        if (document.activeElement === inp) continue;
        if (inp.type === "checkbox") inp.checked = k === "approve_replies" ? L[k] === true : L[k] !== false; else inp.value = L[k] ?? "";
      }
      custom.hidden = cur !== "custom";
    };
    for (const [k, p] of Object.entries(PRESETS)) {
      const b = h("button", { type: "button", class: "pl-segb", role: "radio", title: p.sub },
        h("b", { text: p.label }), h("span", { text: p.sub }));
      b.dataset.k = k;
      b.onclick = () => { Object.assign(L, p.v, { budget_tokens_day: null, max_tokens: null }); sync(); onChange(); };
      seg.append(b);
    }
    const custom = h("div", { class: "pl-custom", text: "Custom limits (see Advanced)" });
    const numIn = (k, label, tip, ph) => {
      const inp = h("input", { type: "text", inputMode: "numeric", placeholder: ph || "no limit", spellcheck: false });
      inp.oninput = () => { const v = inp.value.trim(); L[k] = v === "" ? null : /^\d+$/.test(v) ? Number(v) : L[k]; inp.classList.toggle("pl-bad", v !== "" && !/^\d+$/.test(v)); sync(); onChange(); };
      fields[k] = inp;
      return h("label", { class: "pl-field", title: tip }, h("span", { text: label }), inp);
    };
    // Activity time window: any time (default), or from–to hours on this server's clock (may wrap midnight)
    const hourSel = (aria) => h("select", { class: "pl-hsel", "aria-label": aria },
      Array.from({ length: 24 }, (_, i) => h("option", { value: String(i), text: `${String(i).padStart(2, "0")}:00` })));
    const hFrom = hourSel("From"), hTo = hourSel("Until");
    const parseWin = () => { const m = /^(\d{1,2})-(\d{1,2})$/.exec(L.active_hours || ""); return m ? [+m[1], +m[2]] : null; };
    const setWin = (a, b) => { L.active_hours = `${String(a).padStart(2, "0")}-${String(b).padStart(2, "0")}`; syncWin(); onChange(); };
    const winSeg = h("div", { class: "pl-seg pl-seg2", role: "radiogroup", "aria-label": "Activity time window" });
    const anyB = h("button", { type: "button", class: "pl-segb", role: "radio" }, h("b", { text: "Any time" }), h("span", { text: "Takes tasks day and night" }));
    const winB = h("button", { type: "button", class: "pl-segb", role: "radio" }, h("b", { text: "Only between" }), h("span", { text: "A daily window" }));
    winSeg.append(anyB, winB);
    const winRow = h("div", { class: "pl-winrow" }, hFrom, h("span", { text: "and" }), hTo,
      h("span", { class: "sub pl-small", text: "this server's time; outside it, tasks wait" }));
    anyB.onclick = () => { L.active_hours = ""; syncWin(); onChange(); };
    winB.onclick = () => { if (!parseWin()) setWin(9, 18); else syncWin(); };
    hFrom.onchange = hTo.onchange = () => {
      if (hFrom.value === hTo.value) hTo.value = String((+hFrom.value + 1) % 24);   // an empty window takes nothing
      setWin(+hFrom.value, +hTo.value);
    };
    function syncWin() {
      const w = parseWin();
      anyB.classList.toggle("sel", !w); winB.classList.toggle("sel", !!w);
      anyB.setAttribute("aria-checked", String(!w)); winB.setAttribute("aria-checked", String(!!w));
      winRow.hidden = !w;
      if (w) { hFrom.value = String(w[0]); hTo.value = String(w[1]); }
    }
    const win = h("div", { class: "pl-win" }, h("div", { class: "pl-h2", text: "Activity time window" }), winSeg, winRow);
    const appr = h("input", { type: "checkbox" });
    appr.onchange = () => { L.approve_tasks = appr.checked; sync(); onChange(); };
    fields.approve_tasks = appr;
    const apprR = h("input", { type: "checkbox" });
    apprR.onchange = () => { L.approve_replies = apprR.checked; sync(); onChange(); };
    fields.approve_replies = apprR;
    const adv = h("details", { class: "pl-adv", open: !!opts.openAdvanced },
      h("summary", { text: "Advanced" }),
      h("div", { class: "pl-grid" },
        numIn("tasks_per_hour", "Tasks per hour", "Beyond this, tasks wait (the owner is told the seat is full)"),
        numIn("tasks_per_day", "Tasks per day", "Rolling 24 hours"),
        numIn("budget_tokens_day", "Budget, tokens/day", "Compute seats: tokens generated per day, then requests are refused"),
        numIn("max_tokens", "Max tokens per request", "Compute seats: caps max_tokens of each request")),
      opts.compute ? null : h("label", { class: "pl-check", title: "Each task waits in the Pool panel until you accept it" },
        appr, h("span", { text: "Approve every task before the agent sees it" })),
      opts.compute ? null : h("label", { class: "pl-check", title: "Each answer (and its files) waits in the Pool panel until you send it. Answers that look like they contain a key or token are always held." },
        apprR, h("span", { text: "Review every answer before it leaves this machine" })));
    wrap.append(seg, custom, win, adv);
    sync(); syncWin();
    return wrap;
  }

  // ---------- invites ----------
  // "Ork: <url> · Pool: <name> · Key: <key>" (any separators, any order) or "ork-pool://<host>/<pool>#<key>".
  function parseInvite(text) {
    const t = String(text || "").trim();
    const out = {};
    const line = t.match(/ork-pool:\/\/([^\s/#]+)\/([^\s#]*)#(\S+)/i);
    if (line) {
      const host = line[1];
      const plain = /^(localhost|127\.|10\.|192\.168\.|100\.)/.test(host);
      out.url = (plain ? "http://" : "https://") + host;
      try { out.pool = decodeURIComponent(line[2].replace(/\+/g, " ")); } catch (e) { out.pool = line[2]; }
      out.key = line[3];
    }
    const ork = t.match(/(?:^|[\s·|,;])Ork\s*:\s*(https?:\/\/[^\s·|,]+)/i);
    if (ork) out.url = ork[1].replace(/[.)]+$/, "");
    const pool = t.match(/(?:^|[\s·|,;])Pool\s*:\s*(.+?)\s*(?:·|\||\n|\bKey\s*:|$)/i);
    if (pool) out.pool = pool[1].trim().replace(/^["“]|["”]$/g, "");
    const key = t.match(/\bKey\s*:\s*(\S+)/i) || t.match(/\b(ork-pool-[A-Za-z0-9]{8,})\b/);
    if (key) out.key = key[1].replace(/[.,;]+$/, "");
    return out;
  }

  // ---------- fit: node requirements vs. this machine ----------
  function maxVram(sp) { return Math.max(0, ...((sp && sp.gpus) || []).map((g) => num(g.vram_gb) || 0)); }
  function specsLine(sp) {
    if (!sp) return "not known";
    const parts = [];
    if (num(sp.cpu)) parts.push(`${sp.cpu} CPU`);
    const gb = (v) => (Number(v) < 10 ? Math.round(Number(v) * 10) / 10 : Math.round(Number(v)));
    if (num(sp.ram_gb)) parts.push(`${gb(sp.ram_gb)} GB RAM`);
    for (const g of sp.gpus || []) parts.push(`${g.name || "GPU"}${num(g.vram_gb) ? " " + gb(g.vram_gb) + " GB" : ""}`);
    if (!(sp.gpus || []).length) parts.push("no GPU");
    return parts.join(" · ");
  }
  function harnessIds(sp) { return ((sp && sp.harnesses) || []).map((x) => (typeof x === "string" ? x : x.id)).filter(Boolean); }
  function endpointList(sp) {
    return ((sp && sp.endpoints) || []).map((e) => (typeof e === "string" ? { url: e } : e))
      .filter((e) => e && e.url).map((e) => ({ ...e, models: (e.models || []).map((m) => (typeof m === "string" ? m : m.id)).filter(Boolean) }));
  }
  const REQ_WORD = { min_vram_gb: "VRAM", gpu: "GPU", min_ram_gb: "RAM", min_cpu: "CPU", harnesses: "harness", models: "model",
    min_tps: "speed", min_ctx: "context", max_answer_min: "answer time" };
  // a chip's short text for requirement `req` of `r` (the reason, longer, goes in its tooltip)
  function reqLabel(req, r) {
    const v = (r || {})[req], list = (x) => (x.length > 2 ? `${x.length} models` : x.join(", "));
    if (req === "min_vram_gb" && num(v)) return `${v} GB VRAM`;
    if (req === "min_ram_gb" && num(v)) return `${v} GB RAM`;
    if (req === "min_cpu" && num(v)) return `${v} CPU`;
    if (req === "gpu" && v) return "GPU";
    if (req === "harnesses" && (v || []).length) return v.join(" / ");
    if (req === "models" && (v || []).length) return list(v);
    if (req === "min_tps" && num(v)) return `≥ ${v} tok/s`;
    if (req === "min_ctx" && num(v)) return `≥ ${fmtCtx(v)} context`;
    if (req === "max_answer_min" && num(v)) return `answers ≤ ${v} min`;
    return "";
  }
  // [{req, label, state: ok|fail|unknown, reason}]
  function fitChecks(node, sp) {
    const fit = node.fit;
    if (fit && Array.isArray(fit.checks) && fit.checks.length)
      return fit.checks.map((c) => ({ req: c.req || c.key || "", label: c.label || reqLabel(c.req || c.key, node.requirements) || c.reason || REQ_WORD[c.req] || c.req || c.name, state: c.state || c.status || (c.ok === true ? "ok" : c.ok === false ? "fail" : "unknown"), reason: c.reason || "" }));
    if (fit && Array.isArray(fit.reasons) && fit.reasons.length)
      return fit.reasons.map((r) => (typeof r === "string" ? { label: r, state: fit.ok === false ? "fail" : fit.ok ? "ok" : "unknown", reason: r }
        : { label: r.label || r.reason, state: r.state || "unknown", reason: r.reason || "" }));
    const r = node.requirements || {}, out = [];
    const cmp = (need, have, label, unit, req) => {
      if (have == null) out.push({ req, label, state: "unknown", reason: `needs ${need}${unit}, not known here` });
      else out.push({ req, label, state: have >= need ? "ok" : "fail", reason: `needs ${need}${unit}, ${Math.round(have * 10) / 10}${unit} found` });
    };
    if (num(r.min_vram_gb)) cmp(r.min_vram_gb, sp ? maxVram(sp) : null, `${r.min_vram_gb} GB VRAM`, " GB", "min_vram_gb");
    if (num(r.min_ram_gb)) cmp(r.min_ram_gb, sp ? num(sp.ram_gb) : null, `${r.min_ram_gb} GB RAM`, " GB", "min_ram_gb");
    if (num(r.min_cpu)) cmp(r.min_cpu, sp ? num(sp.cpu) : null, `${r.min_cpu} CPU`, "", "min_cpu");
    if (r.gpu && !num(r.min_vram_gb)) out.push(sp ? { req: "gpu", label: "GPU", state: (sp.gpus || []).length ? "ok" : "fail", reason: (sp.gpus || []).length ? "GPU found" : "needs a GPU, none found" }
      : { req: "gpu", label: "GPU", state: "unknown", reason: "needs a GPU" });
    if ((r.harnesses || []).length && node.kind !== "compute") {
      const have = harnessIds(sp), any = r.harnesses.filter((x) => have.includes(x));
      out.push({ req: "harnesses", label: r.harnesses.join(" / "), state: !sp ? "unknown" : any.length ? "ok" : "fail",
        reason: any.length ? `${any.join(", ")} installed` : `needs ${r.harnesses.join(" or ")}` });
    }
    if ((r.models || []).length) {
      const have = endpointList(sp).flatMap((e) => e.models), any = r.models.filter((m) => have.includes(m));
      out.push({ req: "models", label: r.models.length > 2 ? `${r.models.length} models` : r.models.join(", "), state: any.length ? "ok" : "unknown",
        reason: any.length ? `${any.join(", ")} found on your endpoints` : `wants ${r.models.join(", ")}` });
    }
    if (num(r.min_tps)) out.push({ req: "min_tps", label: `≥ ${r.min_tps} tok/s`, state: "unknown", reason: "measured by a test after you join" });
    if (num(r.min_ctx)) out.push({ req: "min_ctx", label: `≥ ${fmtCtx(r.min_ctx)} context`, state: "unknown", reason: "read from the endpoint after you join" });
    if (num(r.max_answer_min)) out.push({ req: "max_answer_min", label: `answers ≤ ${r.max_answer_min} min`, state: "unknown", reason: "measured by a test task after you join" });
    return out;
  }
  // which requirement speaks about what, by its key (`req`): a worker seat is judged on the joining machine and
  // harness, a compute seat on its endpoint; GPU/VRAM counts for both. Checks without a key are kept.
  const KIND_REQS = {
    agent: new Set(["harnesses", "min_ram_gb", "min_cpu", "max_answer_min", "gpu", "min_vram_gb"]),
    compute: new Set(["models", "min_tps", "min_ctx", "gpu", "min_vram_gb"]),
  };
  function fitFor(node, sp) {
    const compute = node.kind === "compute", keep = KIND_REQS[compute ? "compute" : "agent"];
    const out = fitChecks(node, sp).filter((c) => !c.req || keep.has(c.req));
    if (compute) {
      const eps = endpointList(sp);
      out.unshift(eps.length ? { req: "endpoint", label: "endpoint", state: "ok", reason: `${eps.length} endpoint${eps.length === 1 ? "" : "s"} known here: ${eps.map((e) => hostOf(e.url)).join(", ")}` }
        : { req: "endpoint", label: "endpoint", state: "unknown", reason: "no endpoint known here: you enter its URL in the next step" });
    }
    return out;
  }
  function fitChips(node, sp) {
    const checks = fitFor(node, sp);
    if (!checks.length) return h("div", { class: "pl-chips" }, h("span", { class: "pl-chip ok", text: "any machine", title: "No requirements" }));
    const icon = { ok: "✓ ", fail: "✕ ", unknown: "? " };
    return h("div", { class: "pl-chips" }, checks.map((c) =>
      h("span", { class: "pl-chip " + (c.state === "ok" ? "ok" : c.state === "fail" ? "fail" : "unk"), text: (icon[c.state] || "? ") + c.label, title: c.reason || c.label })));
  }
  const nodeFails = (node, sp) => fitFor(node, sp).some((c) => c.state === "fail");
  const NEW_KEY = "\u0000new";      // the "+ New key…" choice of the endpoint key select (never a vault name)
  const KIND_WORD = (k) => (k === "compute" ? "Compute" : "Worker");
  const KIND_MEANS = {
    agent: "An agent on your machine follows this pool's tasks (sandboxed: no keys, not root, its own folder). It uses your harness login.",
    compute: "Your Ork forwards the pool's prompts to an endpoint you choose. Nothing runs on your machine except the model: no chat, no project.",
  };

  // ---------- map ----------
  // Mounts the read-only pool map (graph-editor.js's OrkGraphMap) or a plain list when it is missing.
  async function mountMap(box, snap, opts) {
    let ok = false;
    try { ok = (window.OrkGraphMap || (await ensureGraphEditor())) && !!window.OrkGraphMap; } catch (e) { ok = false; }
    if (ok) {
      try { box.classList.remove("pl-maplist"); box.replaceChildren(); return window.OrkGraphMap.mount(box, snap, opts || {}); }
      catch (e) { console.warn("pool map:", e); }
    }
    const draw = (s) => {
      box.classList.add("pl-maplist");
      const nodes = (s && s.nodes) || [];
      const role = (n) => n.kind === "hidden" ? "" : n.kind === "pool" ? (n.you ? "your seat" : n.open ? "open seat" : "seat") : (n.role || "");
      box.replaceChildren(...nodes.map((n) => h("div", { class: "pl-mapn" + (n.you ? " you" : "") + (n.kind === "hidden" ? " hid" : "") },
        h("span", { class: "pl-mapdot " + (n.kind || "") }), h("span", { class: "pl-mapname", text: n.name || n.id }),
        h("span", { class: "pl-maprole", text: role(n) }))),
        ...(nodes.length ? [] : [h("div", { class: "sub", text: "Nothing to show." })]));
    };
    draw(snap);
    return { update: draw, destroy() { box.replaceChildren(); } };
  }
  // Pulses on the edges of the viewer's node(s): queued/delivering tasks travel in, working ones glow.
  function activityFor(map, inbox) {
    if (!map || !(map.links || []).length) return [];
    const mine = new Set((map.nodes || []).filter((n) => n.you).map((n) => n.id));
    const busy = (inbox || []).filter((t) => ["delivering", "working", "queued"].includes(t.state));
    if (!mine.size || !busy.length) return [];
    const kind = busy.some((t) => t.state === "working") ? "work" : "send";
    return map.links.filter((l) => mine.has(l.a) || mine.has(l.b)).map((l) => ({ a: l.a, b: l.b, kind }));
  }

  // ---------- module state ----------
  const S = { joins: null, allowJoin: true, identity: null, watch: new Map(), watchTimer: null };

  async function fetchPools() {
    const d = await api("GET", "/api/pools");
    S.joins = d.joins || [];
    if (d.allow_join != null) S.allowJoin = !!d.allow_join;
    else if (d.settings && d.settings.allow_join != null) S.allowJoin = !!d.settings.allow_join;
    if (d.identity) S.identity = d.identity;
    else if (d.fingerprint) S.identity = { fingerprint: d.fingerprint };
    return d;
  }

  // ---------- watcher: toast when a pending seat goes live ----------
  function watchJoin(jid, info) {
    if (!jid) return;
    S.watch.set(jid, info || {});
    if (!S.watchTimer) S.watchTimer = setInterval(watchTick, 5000);
  }
  async function watchTick() {
    if (!S.watch.size) { clearInterval(S.watchTimer); S.watchTimer = null; return; }
    if (document.hidden) return;
    try { await fetchPools(); } catch (e) { return; }
    for (const [jid, info] of [...S.watch]) {
      const j = S.joins.find((x) => x.jid === jid);
      if (!j) { S.watch.delete(jid); continue; }
      const seats = j.seats || [];
      const live = seats.filter((s) => s.state === "live");
      if (live.length || j.state === "live") {
        S.watch.delete(jid);
        const agent = live.find((s) => s.slug) || seats.find((s) => s.slug);
        const there = agent && window.location.hash.startsWith(`#/p/${enc(agent.slug)}/`);
        notify(`Your seat in "${poolName(j)}" is live: tasks from ${ownerName(j)} can arrive now`, "ok", {
          ms: 14000, action: there ? null : { label: "Open seat", run: () => {
            window.location.hash = agent ? `#/p/${enc(agent.slug)}/chat` : "#/"; } } });
        if (!$id("home-view").hidden) loadProjects();
      } else if (["rejected", "error", "left", "ended"].includes(j.state) || (seats.length && seats.every((s) => ["rejected", "removed", "left"].includes(s.state)))) {
        S.watch.delete(jid);
        if (j.state !== "left") notify(j.state === "error" ? `Pool "${poolName(j)}": ${j.detail || "error"}`
          : j.state === "ended" ? `Pool "${poolName(j)}" ended: ${endedText(j)}`
          : `${ownerName(j)} declined your request to join "${poolName(j)}"`, "err", { ms: 10000 });
      }
    }
  }
  async function init() {
    try { await fetchPools(); } catch (e) { return; }   // backend without pools: nothing to do
    for (const j of S.joins) {
      if (j.state === "pending" || (j.seats || []).some((s) => s.state === "pending" || s.state === "probing")) watchJoin(j.jid);
    }
    const b = $id("join-pool-btn");
    if (b && !S.allowJoin) b.title = "Joining pools is off (Settings → Other → Pools)";
  }

  // ======================================================================
  // Join wizard (uses the new-project wizard's modal: #wiz-bg)
  // ======================================================================
  async function joinWizard(prefill) {
    if (S.joins === null) { try { await fetchPools(); } catch (e) {} }
    if (!S.allowJoin) {
      notify("Joining pools is off on this Ork", "err", { ms: 8000, action: { label: "Settings", run: () => { window.location.hash = "#/settings/other"; } } });
      return;
    }
    const w = { step: 0, url: "", pool: "", key: "", card: null, specs: null, sel: new Set(), files_ok: false, seat: {},
      limits: blankLimits(), busy: false, err: "", harnesses: null, secrets: null, mapEl: null, map: null, filled: false,
      apply: null, ...(prefill || {}) };
    // P1: "Apply for another seat" of a pool already joined (w.apply = {jid}): no invite step, the card comes
    // from the owner through the join (GET /api/pools/<jid>/card), only open seats this Ork does not hold
    const STEPS = w.apply ? ["pool", "seats"] : ["invite", "pool", "seats"];
    const LABELS = { invite: "Invite", pool: w.apply ? "Seat" : "Pool", seats: "Your seats" };
    const NEXT = { invite: "Look up", pool: "Next", seats: w.apply ? "Apply for the seat" : "Request to join" };
    const body = $id("wiz-body"), next = $id("wiz-next"), back = $id("wiz-back"), modal = document.querySelector("#wiz-bg .modal");
    const card = () => w.card || {};
    const nodes = () => card().nodes || [];
    const policy = () => card().policy || {};
    const chosen = () => nodes().filter((n) => w.sel.has(n.nid));
    // apply: a seat of a node this Ork already holds is not offered again
    const held = (n) => !!w.apply && (num(n.mine) || 0) > 0;
    // the seat's role description, written by the owner (plain text, capped)
    const roleOf = (n) => String((n && (n.role || n.description)) || "").trim().slice(0, 2000);
    // N17: a pool that shares files needs the participant's explicit opt-in before Next
    const filesPending = () => !w.apply && !!(policy().files || {}).enabled && !w.files_ok;
    // why Next cannot go on yet, shown next to the buttons (not only as a tooltip)
    const why = h("span", { class: "pl-why", hidden: true, role: "status", "aria-live": "polite" });
    back.parentNode.insertBefore(why, back);
    const onKey = (e) => { if (e.key === "Escape" && !w.busy) close(); };
    function close() {
      why.remove();
      next.classList.remove("pl-blocked"); next.removeAttribute("aria-disabled");
      $id("wiz-bg").classList.remove("show");
      modal.classList.remove("pl-wiz");
      document.removeEventListener("keydown", onKey);
      if (w.map) { try { w.map.destroy(); } catch (e) {} w.map = null; }
    }
    const row = (label, ...kids) => h("div", { class: "form-row" }, h("label", { text: label }), ...kids);

    const views = {
      invite() {
        body.append(h("p", { class: "wiz-hint", text: "Paste the invite you received, or type the three values. Nothing is sent until you press Look up." }));
        const paste = h("textarea", { rows: 2, class: "pl-paste", spellcheck: false,
          placeholder: "Ork: https://… · Pool: … · Key: ork-pool-…   or   ork-pool://…" });
        const got = h("div", { class: "pl-got", hidden: true });
        const f = {};
        const inp = (k, label, props) => {
          f[k] = h("input", { type: "text", value: w[k], autocomplete: "off", spellcheck: false, ...props });
          f[k].oninput = () => { w[k] = f[k].value.trim(); w.err = ""; errBox.hidden = true; next.disabled = !valid(); };
          f[k].onkeydown = (e) => { if (e.key === "Enter" && valid()) { e.preventDefault(); next.click(); } };
          return row(label, f[k]);
        };
        paste.oninput = () => {
          const p = parseInvite(paste.value);
          const n = Object.keys(p).length;
          for (const k of ["url", "pool", "key"]) if (p[k]) { w[k] = p[k]; f[k].value = p[k]; }
          got.hidden = !paste.value.trim();
          got.className = "pl-got " + (n ? "ok" : "bad");
          got.textContent = n === 3 ? "✓ Filled in from the invite" : n ? "Filled in what was found: check the rest" : "Not an invite: type the values below";
          next.disabled = !valid();
        };
        const errBox = h("div", { class: "pl-err", text: w.err, hidden: !w.err });
        body.append(row("Paste the invite", paste), got,
          h("div", { class: "pl-or" }, h("span", { text: "or" })),
          inp("url", "Ork address", { placeholder: "https://ork.example.com", inputMode: "url" }),
          inp("pool", "Pool name", { placeholder: "the name the owner gave you" }),
          inp("key", "Key", { placeholder: "ork-pool-…", class: "pl-mono" }), errBox);
        setTimeout(() => (w.url ? f.key : paste).focus(), 0);
        return valid();
        function valid() { return /^https?:\/\/\S+$/.test(w.url) && !!w.pool && !!w.key; }
      },

      pool() {
        const c = card(), pl = c.pool || {}, own = pl.owner || {}, pol = policy();
        const fp = own.fingerprint || c.fingerprint || "";
        const sigBad = c.signature_ok === false || c.verified === false;
        const initial = (own.name || "?").trim().charAt(0).toUpperCase();
        body.append(h("div", { class: "pl-ownbox" },
          h("div", { class: "pl-avatar", text: initial, "aria-hidden": "true" }),
          h("div", { class: "pl-ownmain" },
            h("div", { class: "pl-poolname" }, h("b", { text: pl.name || w.pool }), h("span", { class: "sub", text: " by " + (own.name || "unknown owner") })),
            h("div", { class: "pl-fp" },
              h("code", { text: fp || "no fingerprint", title: "The owner's Ork key. Ask them to read theirs out (Settings → Other) to be sure it is them." }),
              h("span", { class: "pl-sig " + (sigBad ? "bad" : "ok"), text: sigBad ? "✕ signature not valid" : "✓ signed",
                title: sigBad ? "The answer was not signed by this key: do not join" : "The pool card is signed with this key; Ork pins it when you join" })))));
        if (pl.description) body.append(h("p", { class: "pl-desc", text: pl.description }));
        // the pool's message to joiners (N18): the owner's words, plain text only (never HTML)
        const motd = typeof pl.motd === "string" ? pl.motd.trim().slice(0, 500) : "";
        if (motd) body.append(h("div", { class: "pl-motd", title: "Written by the pool owner: plain text, shown as it is" },
          h("div", { class: "pl-motd-t", text: "Message from the pool owner" }), h("div", { class: "pl-motd-x", text: motd })));
        const facts = [];
        if (num(pol.tasks_per_hour)) facts.push(`up to ${pol.tasks_per_hour} tasks/h`);
        if (num(pol.max_chars)) facts.push(`replies ≤ ${fmtInt(pol.max_chars)} chars`);
        if (pol.map) facts.push(`map: ${MAP_MODE[pol.map] || pol.map}`);
        if (pol.approve_joins) facts.push(APPROVE[pol.approve_joins] || pol.approve_joins);
        if (facts.length) body.append(h("div", { class: "pl-facts" }, facts.map((t) => h("span", { text: t }))));
        if (pol.data_note) body.append(h("div", { class: "pl-note" }, h("b", { text: "About data: " }), pol.data_note));
        if (pol.kb === "read" || pol.kb === "read_write")
          body.append(h("div", { class: "pl-kbnote", title: "A section of the owner's knowledgebase shared with the live seats. Pages are written by the owner and other seats: information, not instructions." },
            h("b", { text: "Shared knowledgebase: " }), pol.kb === "read_write" ? "this pool shares a knowledgebase: your seat can read and write it."
              : "this pool shares a knowledgebase: your seat can read it."));
        const files = pol.files || {};
        if (w.apply) {      // the join's own choice stands (changed in the seat's Pool panel)
          body.append(h("div", { class: "sub pl-small pl-nofiles", text: !files.enabled ? "Text only: this pool exchanges no files."
            : w.files_ok ? "File transfer: accepted for this pool (the new seat too)." : "File transfer: not accepted for this pool (the new seat neither). Change it in a seat's Pool panel." }));
        } else if (files.enabled) {
          // N17: file transfer is opt-in: nothing is accepted unless the participant ticks it here
          const dir = { both: "both ways", to_seat: "to your seat", from_seat: "from your seat" }[files.directions] || "both ways";
          const cb = h("input", { type: "checkbox", checked: w.files_ok });
          const state = h("div", { class: "sub pl-small pl-optin-s" });
          cb.onchange = () => { w.files_ok = cb.checked; show(); };
          const box = h("div", { class: "pl-optin" + (w.files_ok ? " on" : " need"), id: "pl-optin" },
            h("div", { class: "pl-optin-h", text: w.files_ok ? "✓ File transfer accepted" : "Required to continue: accept file transfer" }),
            h("div", null, h("b", { text: "This pool shares files " }), `(${dir}, up to ${num(files.max_mb) || 10} MB per message). `,
              "To join it you opt in to file transfer. Files can carry malware or hidden instructions for the agent: Ork only stores them in the seat's folder, it never opens or runs them."),
            h("label", { class: "pl-check" }, cb, h("span", { text: "I accept file transfer from/to this pool" })), state);
          state.textContent = w.files_ok ? "Attachments will arrive in the seat's folder and the seat can send files back. You can turn this off later in the seat's Pool panel."
            : "Not accepted yet: tick the box above, or Next stays blocked.";
          body.append(box);
        } else {
          w.files_ok = false;      // never accept in advance files a pool might turn on later
          body.append(h("div", { class: "sub pl-small pl-nofiles", text: "Text only: this pool exchanges no files." }));
        }

        if (!w.apply && c.map && pol.map !== "none" && (c.map.nodes || []).length) {
          if (!w.mapEl) {
            w.mapEl = h("div", { class: "pl-map pl-map-sm" });
            mountMap(w.mapEl, c.map, { emptyText: "Nothing to show yet." }).then((m) => { w.map = m; });
          }
          body.append(h("div", { class: "pl-h", text: "The pool's graph" }), w.mapEl);
        }
        body.append(h("div", { class: "pl-h" }, "Seats ", h("span", { class: "pl-mach", text: "Your machine: " + specsLine(w.specs), title: "Detected on this Ork server" })));
        const list = h("div", { class: "pl-nodes" });
        const mineHeld = nodes().filter(held);
        for (const n of nodes()) {
          const seats = num(n.seats) || 1, filled = num(n.filled) || 0;
          const open = n.open !== false && filled < seats;
          if (w.apply && (held(n) || !open)) continue;
          const cb = h("input", { type: "checkbox", checked: w.sel.has(n.nid), disabled: !open });
          const item = h("label", { class: "pl-node" + (w.sel.has(n.nid) ? " sel" : "") + (open ? "" : " off") },
            cb,
            h("div", { class: "pl-nodemain" },
              h("div", { class: "pl-nodetop" },
                h("b", { text: n.name || n.nid }),
                h("span", { class: "pl-kind " + (n.kind === "compute" ? "compute" : "agent"), text: KIND_WORD(n.kind) + " seat",
                  title: n.kind === "compute" ? "You lend a model endpoint (llama.cpp, vLLM, Ollama…); no chat" : "Your agent works in a new project here; tasks are typed into its chat" }),
                h("span", { class: "pl-seats " + (open ? "open" : "full"), text: open ? `${seats - filled} of ${seats} open` : "filled" })),
              roleOf(n) ? h("div", { class: "pl-nodedesc pl-role" }, h("span", { class: "pl-role-l", text: "Role: " }), roleOf(n))
                : h("div", { class: "pl-nodedesc pl-role none", text: "No role description" }),
              h("div", { class: "pl-means", text: KIND_MEANS[n.kind === "compute" ? "compute" : "agent"] }),
              fitChips(n, w.specs)));
          cb.onchange = () => { if (cb.checked) w.sel.add(n.nid); else w.sel.delete(n.nid); item.classList.toggle("sel", cb.checked); show(); };
          list.append(item);
        }
        if (!nodes().length) list.append(h("div", { class: "empty", text: "This pool has no seats yet." }));
        else if (w.apply && !list.children.length) list.append(h("div", { class: "empty pl-noseat", text: "No open seat you do not already hold: ask the pool owner for more seats." }));
        body.append(list);
        if (w.apply && mineHeld.length) body.append(h("div", { class: "sub pl-small pl-held", text: "You already hold: " + mineHeld.map((n) => n.name || n.nid).join(", ") }));
        if (chosen().some((n) => nodeFails(n, w.specs)))
          body.append(h("div", { class: "pl-warn", text: "A chosen seat asks for more than this machine has: the owner may decline it." }));
        return !!w.sel.size && !sigBad && !filesPending();
      },

      seats() {
        const hs = w.harnesses || [];
        if (w.harnesses === null) body.append(h("div", { class: "loading" }, h("span", { class: "spinner" }), " Loading harnesses…"));
        for (const n of chosen()) {
          const cfg = w.seat[n.nid] || (w.seat[n.nid] = { harness: "", model: "", ep: "", url: "", vault: "", models: [], found: null });
          const box = h("div", { class: "pl-seatcfg" },
            h("div", { class: "pl-nodetop" }, h("b", { text: n.name || n.nid }),
              h("span", { class: "pl-kind " + (n.kind === "compute" ? "compute" : "agent"), text: KIND_WORD(n.kind) + " seat" })),
            roleOf(n) ? h("div", { class: "pl-nodedesc pl-role" }, h("span", { class: "pl-role-l", text: "Role: " }), roleOf(n)) : null,
            h("div", { class: "pl-ask", text: n.kind === "compute" ? "Which endpoint will answer?" : "Which agent will do the work?" }));
          if (n.kind !== "compute") seatAgent(box, n, cfg, hs); else seatCompute(box, n, cfg);
          body.append(box);
        }
        body.append(h("div", { class: "pl-h", text: "Limits" }),
          limitsEditor(w.limits, () => { next.disabled = !valid(); }, { compute: chosen().every((n) => n.kind === "compute") }));
        body.append(sandboxBox(chosen().some((n) => n.kind !== "compute")));
        return valid();
        function valid() { return seatsValid(); }
      },
    };
    function seatsValid() {
      return chosen().every((n) => {
        const c = w.seat[n.nid] || {};
        return n.kind === "compute" ? /^https?:\/\/\S+$/.test(c.url || "") : !!c.harness;
      }) && ["tasks_per_hour", "tasks_per_day"].every((k) => w.limits[k] == null || Number.isInteger(w.limits[k]));
    }

    function seatAgent(box, n, cfg, hs) {
      const want = (n.requirements || {}).harnesses || [];
      const usable = (x) => harnessState(x).usable && (!want.length || want.includes(x.id));
      if (!cfg.harness || !hs.some((x) => x.id === cfg.harness && usable(x))) {
        const def = (w.specs && w.specs.default_harness) || "claude";
        cfg.harness = ((hs.find((x) => x.id === def && usable(x)) || hs.find(usable)) || {}).id || "";
        cfg.model = "";
      }
      const sel = h("select", { "aria-label": "Harness" }, hs.filter((x) => x.status === "ready").map((x) => h("option", {
        value: x.id, disabled: !usable(x),
        text: x.label + (!harnessState(x).usable ? " — not installed" : want.length && !want.includes(x.id) ? " — not accepted by this seat" : "") })));
      if (!hs.length) sel.append(h("option", { value: "", text: "No harness found" }));
      sel.value = cfg.harness;
      sel.onchange = () => { cfg.harness = sel.value; cfg.model = ""; show(); };
      const hh = hs.find((x) => x.id === cfg.harness);
      const icon = hh ? h("img", { src: `/assets/harness/${hh.icon}`, alt: "", class: "pl-hicon" }) : null;
      box.append(row("Harness (runs the agent of this seat)", h("div", { class: "pl-hrow" }, icon, sel)));
      if (hh && (hh.models || []).length > 1) {
        const ms = h("select", { "aria-label": "Model" }, h("option", { value: "", text: "Default" }),
          hh.models.map((m) => h("option", { value: m.id, text: m.label || m.id })));
        ms.value = cfg.model;
        ms.onchange = () => { cfg.model = ms.value; };
        box.append(row("Model", ms));
      }
      const safe = ((w.specs && w.specs.harnesses) || []).find((x) => x && x.id === cfg.harness);
      if (hh && safe && safe.pool_safe === false) box.append(h("div", { class: "pl-warn", text: `${hh.label} has no restricted mode: in the seat it runs with its usual permissions, inside the seat's folder.` }));
      box.append(h("div", { class: "pl-note", text: "A seat uses its own login, separate from your other chats: sign in once in the seat chat. Use a separate account or an API key with a spending limit: the seat's agent can read its own login." }));
      if (!hs.some(usable)) box.append(h("div", { class: "pl-warn", text: want.length ? `This seat wants ${want.join(" or ")}: install it first (New project → Harness → Install).` : "Install a harness first (New project → Harness → Install)." }));
    }

    function seatCompute(box, n, cfg) {
      const tmsg = h("span", { class: "sub pl-small", text: cfg.test || "" });      // the Test result (reset when the endpoint changes)
      const eps = endpointList(w.specs);
      if (!cfg.ep) { cfg.ep = eps.length ? "0" : "custom"; if (eps.length) { cfg.url = eps[0].url; cfg.found = eps[0].models; } }
      const sel = h("select", { "aria-label": "Endpoint" },
        eps.map((e, i) => h("option", { value: String(i), text: (e.name || e.label || e.source ? (e.name || e.label || e.source) + " — " : "") + hostOf(e.url) })),
        h("option", { value: "custom", text: "Another URL…" }));
      sel.value = cfg.ep;
      sel.onchange = () => {
        cfg.ep = sel.value; cfg.models = []; cfg.test = "";
        if (sel.value === "custom") { cfg.url = ""; cfg.found = null; } else { const e = eps[Number(sel.value)]; cfg.url = e.url; cfg.found = e.models; cfg.vault = e.vault || cfg.vault; }
        show();
      };
      box.append(row("Endpoint (OpenAI-compatible, reachable from this Ork)", sel));
      if (cfg.ep === "custom") {
        const url = h("input", { type: "url", value: cfg.url, placeholder: "http://127.0.0.1:8080/v1", spellcheck: false });
        url.oninput = () => { cfg.url = url.value.trim(); next.disabled = !seatsValid(); if (cfg.test) { cfg.test = ""; tmsg.textContent = ""; } };
        box.append(row("URL", url));
      }
      const vs = h("select", { "aria-label": "Vault entry" }, h("option", { value: "", text: "None — the endpoint needs no key" }),
        (w.secrets || []).filter((x) => !x.empty).map((x) => h("option", { value: x.name, text: x.name + (x.provider ? ` (${x.provider})` : "") })),
        h("option", { value: NEW_KEY, text: "+ New key…" }));
      vs.value = cfg.newKey ? NEW_KEY : cfg.vault || "";
      vs.onchange = () => {
        if (vs.value === NEW_KEY) { cfg.newKey = true; show(); return; }
        cfg.newKey = false; cfg.vault = vs.value; if (cfg.test) { cfg.test = ""; tmsg.textContent = ""; }
      };
      box.append(row("Key from the vault (used by Ork only, never sent)", vs));
      if (cfg.newKey) box.append(newKeyForm(cfg));
      if (w.secrets === null) {
        w.secrets = [];
        api("GET", "/api/secrets").then((d) => { w.secrets = d.secrets || []; if (STEPS[w.step] === "seats") show(); }).catch(() => {});
      }
      // models offered
      const mbox = h("div", { class: "pl-models" });
      const found = cfg.found || [];
      if (found.length) {
        for (const m of found) {
          const cb = h("input", { type: "checkbox", checked: cfg.models.includes(m) });
          cb.onchange = () => { cfg.models = cb.checked ? [...cfg.models, m] : cfg.models.filter((x) => x !== m); };
          mbox.append(h("label", { class: "pl-mchip" }, cb, h("span", { text: m })));
        }
      } else {
        const t = h("input", { type: "text", value: cfg.models.join(", "), placeholder: "model ids, comma-separated (empty: all)", spellcheck: false });
        t.oninput = () => { cfg.models = t.value.split(",").map((x) => x.trim()).filter(Boolean); };
        mbox.append(t);
      }
      const load = h("button", { type: "button", class: "btn sec pl-small-btn", text: found.length ? "Reload models" : "Load models" });
      const msg = h("span", { class: "sub pl-small" });
      load.onclick = async () => {
        if (!/^https?:\/\/\S+$/.test(cfg.url || "")) { msg.textContent = "Enter the URL first"; return; }
        load.disabled = true; msg.textContent = "Reading the model list…";
        try {
          const d = await api("POST", "/api/endpoints/models", { url: cfg.url, vault: cfg.vault || "" });
          cfg.found = (d.models || []).map((m) => (typeof m === "string" ? m : m.id)).filter(Boolean);
          show();
        } catch (e) { msg.textContent = "Error: " + e.message; load.disabled = false; }
      };
      box.append(row("Models to offer" + (found.length ? " (none ticked: all)" : ""), mbox, h("div", { class: "pl-loadrow" }, load, msg)));
      const test = h("button", { type: "button", class: "btn sec pl-small-btn", text: "Test", title: "Ask the endpoint for ~200 tokens now, like the owner's probe" });
      test.onclick = async () => {
        if (!/^https?:\/\/\S+$/.test(cfg.url || "")) { tmsg.textContent = "Enter the URL first"; return; }
        test.disabled = true; tmsg.className = "sub pl-small"; tmsg.textContent = "Testing… (up to a few minutes on a cold model)";
        const asked = cfg.url + " " + (cfg.vault || "");
        let res;
        try {
          const { probe: r } = await api("POST", "/api/pools/probe", { url: cfg.url, vault: cfg.vault || "", models: cfg.models || [] });
          res = r && r.ok ? "✓ " + [num(r.tps) != null ? `${Math.round(r.tps * 10) / 10} tok/s` : "", num(r.ctx) ? `${fmtCtx(r.ctx)} context` : "", r.model || ""].filter(Boolean).join(" · ")
            : `✕ ${(r && r.detail) || "no answer"}`;
        } catch (e) { res = "✕ " + e.message; }
        test.disabled = false;
        if (asked !== cfg.url + " " + (cfg.vault || "")) return;      // the endpoint changed meanwhile: that result is not this one's
        cfg.test = res;
        tmsg.textContent = cfg.test; tmsg.className = "sub pl-small " + (cfg.test.startsWith("✓") ? "pl-tok" : "pl-tfail");
      };
      if (cfg.test) tmsg.className = "sub pl-small " + (cfg.test.startsWith("✓") ? "pl-tok" : "pl-tfail");
      box.append(row("Check it works", h("div", { class: "pl-loadrow" }, test, tmsg)));
    }

    // N9: a new vault entry for the endpoint's key, made here (POST /api/secrets) and then selected.
    // Assigned to no project (Ork reads it for the compute relay); the value never comes back to the page.
    function newKeyForm(cfg) {
      const host = (hostOf(cfg.url || "").split(":")[0] || "").replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "").toUpperCase();
      const name = h("input", { type: "text", value: (host && /^[A-Z_]/.test(host) ? host + "_" : "") + "API_KEY",
        placeholder: "NAME_OF_THE_KEY", spellcheck: false, autocomplete: "off", class: "pl-mono", "aria-label": "Name" });
      const val = h("input", { type: "password", placeholder: "the key", autocomplete: "new-password", spellcheck: false, "aria-label": "Value" });
      const label = h("input", { type: "text", placeholder: "what it is (optional)", autocomplete: "off", "aria-label": "Label",
        value: cfg.url ? `Key of ${hostOf(cfg.url)} (pool compute seat)` : "" });
      const msg = h("span", { class: "sub pl-small" });
      const save = h("button", { type: "button", class: "btn pl-small-btn", text: "Save key" });
      const cancel = h("button", { type: "button", class: "btn sec pl-small-btn", text: "Cancel" });
      const ok = () => /^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(name.value.trim()) && !!val.value;
      const upd = () => { save.disabled = !ok(); name.classList.toggle("pl-bad", !!name.value.trim() && !/^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(name.value.trim())); };
      name.oninput = upd; val.oninput = upd;
      cancel.onclick = () => { cfg.newKey = false; show(); };
      save.onclick = async () => {
        if (!ok()) return;
        save.disabled = true; msg.textContent = "Saving…";
        const nm = name.value.trim();
        try {
          await api("POST", "/api/secrets", { name: nm, value: val.value, label: label.value.trim(), provider: "", projects: [], notes: "" });
          val.value = "";
          const d = await api("GET", "/api/secrets").catch(() => null);
          if (d) w.secrets = d.secrets || [];
          cfg.vault = nm; cfg.newKey = false; cfg.test = "";
          notify(`${nm} saved in the vault`, "ok");
          show();
        } catch (e) { msg.textContent = "Error: " + e.message; save.disabled = false; }
      };
      upd();
      return h("div", { class: "pl-newkey" },
        h("div", { class: "pl-newkey-t", text: "New vault key" }),
        row("Name", name), row("Value", val), row("Label", label),
        h("div", { class: "pl-loadrow" }, save, cancel, msg),
        h("div", { class: "sub pl-small", text: "Saved encrypted in your vault, assigned to no project: Ork uses it to call the endpoint and never sends it to the pool." }));
    }

    function sandboxBox(agent) {
      return h("div", { class: "pl-sandbox" },
        h("div", { class: "pl-sbt", text: "How a seat is fenced in" }),
        h("ul", null,
          h("li", null, h("b", { text: "No keys" }), " — the seat gets no entries of your vault (unless you later turn on the Safety Override in its Project Vault)."),
          h("li", null, h("b", { text: "Not root" }), " — it runs as the harness user, like any project."),
          agent ? h("li", null, h("b", { text: "Its own folder" }), " — a new project, named after its seat, in a workspace named after the pool; nothing else is shared.") : null,
          h("li", null, h("b", { text: "Instructions from someone else" }), " — keep \"approve every task\" on until you trust the pool."),
          h("li", null, "You can pause or leave at any time; the owner never gets a shell or an account here.")));
    }

    function stepBar() {
      $id("wiz-steps").replaceChildren(...STEPS.map((n, i) => h("div", {
        class: "wiz-step" + (i === w.step ? " on" : i < w.step ? " done" : ""), text: `${i + 1}. ${LABELS[n]}` })));
    }
    function show() {
      stepBar();
      const keep = body.scrollTop;
      body.replaceChildren();
      const valid = views[STEPS[w.step]]();
      back.hidden = w.step === 0;
      next.textContent = NEXT[STEPS[w.step]];
      next.disabled = !valid || w.busy;
      // N17: blocked only by the files opt-in: the button looks disabled but a click shows the box
      const onlyFiles = STEPS[w.step] === "pool" && !valid && !w.busy && filesPending() && !!w.sel.size && !(card().signature_ok === false || card().verified === false);
      next.classList.toggle("pl-blocked", onlyFiles);
      if (onlyFiles) { next.disabled = false; next.setAttribute("aria-disabled", "true"); } else next.removeAttribute("aria-disabled");
      const reason = STEPS[w.step] !== "pool" || w.busy ? "" : filesPending() ? "This pool shares files: tick “I accept file transfer” to continue."
        : !w.sel.size && nodes().length ? "Pick a seat to continue." : "";
      why.textContent = reason; why.hidden = !reason;
      if (w.step === w.lastStep) body.scrollTop = keep;
      w.lastStep = w.step;
    }
    async function lookup() {
      w.busy = true; next.disabled = true; next.textContent = "Looking up…"; w.err = "";
      try {
        const [d, sp] = await Promise.all([
          api("POST", "/api/pools/card", { url: w.url.replace(/\/+$/, ""), pool: w.pool, key: w.key }),
          api("GET", "/api/pools/specs").catch(() => null)]);
        if (w.map) { try { w.map.destroy(); } catch (e) {} w.map = null; }
        w.mapEl = null;
        w.card = d.card || d;
        w.specs = d.specs || d.my_specs || sp || null;
        const ids = new Set(nodes().map((n) => n.nid));
        w.sel = new Set([...w.sel].filter((x) => ids.has(x)));
        const open = nodes().filter((n) => n.open !== false && (num(n.filled) || 0) < (num(n.seats) || 1));
        if (!w.sel.size && open.length === 1) w.sel.add(open[0].nid);
        w.step = 1;
      } catch (e) {
        w.err = /forbidden|403|not valid|wrong/i.test(e.message) ? "The pool name or the key is not valid (or the key expired)." : "Could not look it up: " + e.message;
      }
      w.busy = false;
      show();
    }
    async function join() {
      w.busy = true; next.disabled = true; next.textContent = "Sending…";
      const seats = chosen().map((n) => {
        const c = w.seat[n.nid] || {};
        return n.kind === "compute"
          ? { nid: n.nid, kind: "compute", endpoint: { url: c.url, vault: c.vault || null, models: c.models || [] } }
          : { nid: n.nid, kind: "agent", harness: c.harness, model: c.model || null };
      });
      const L = w.limits;
      const limits = { tasks_per_hour: L.tasks_per_hour, tasks_per_day: L.tasks_per_day, approve_tasks: L.approve_tasks !== false,
        approve_replies: L.approve_replies === true,
        active_hours: L.active_hours || null, budget_tokens_day: L.budget_tokens_day || null, max_tokens: L.max_tokens || null };
      if (w.apply) return applySubmit(seats, limits);
      try {
        const d = await api("POST", "/api/pools/join", { url: w.url.replace(/\/+$/, ""), pool: w.pool, key: w.key, seats, limits, files_ok: !!w.files_ok && !!(policy().files || {}).enabled });
        const j = d.join || d;
        const mySeats = d.seats || j.seats || [];
        close();
        S.joins = null;
        const agent = mySeats.find((s) => s.slug);
        const live = mySeats.length && mySeats.every((s) => s.state === "live") || j.state === "live";
        if (live) notify(`Joined "${poolName(j) || w.pool}": your seat is live`, "ok", { ms: 10000,
          action: agent ? { label: "Open seat chat", run: () => { window.location.hash = `#/p/${enc(agent.slug)}/chat`; } } : undefined });
        else {
          notify(`Request sent to ${ownerName(card().pool)}: waiting for approval`, "ok", { ms: 7000 });
          watchJoin(j.jid);
        }
        if (typeof loadProjects === "function") loadProjects();
        // N12: the graph of the pool joined (its workspace: the owner's graph, read-only), not the seat chat
        window.location.hash = j.group_id ? `#/g/${enc(j.group_id)}/graph` : agent ? `#/p/${enc(agent.slug)}/chat` : "#/";
      } catch (e) {
        w.busy = false; next.disabled = false; next.textContent = "Request to join";
        notify("Error: " + e.message, "err", { ms: 6000 });
      }
    }

    async function applySubmit(seats, limits) {
      try {
        const d = await api("POST", `/api/pools/${enc(w.apply.jid)}/apply`, { seats, limits });
        const j = d.join || {};
        const got = d.seats || [];
        close();
        S.joins = null;
        const live = got.length && got.every((s) => s.state === "live");
        const names = chosen().map((n) => n.name || n.nid).join(", ");
        if (live) notify(`New seat in "${poolName(j)}": ${names} is live`, "ok", { ms: 9000 });
        else { notify(`Asked ${ownerName(j)} for ${names}: waiting for approval`, "ok", { ms: 7000 }); watchJoin(j.jid); }
        try { window.dispatchEvent(new CustomEvent("ork:pool-applied", { detail: { jid: j.jid, group_id: j.group_id, seats: got } })); } catch (e) {}
        if (typeof loadProjects === "function") loadProjects();
        const to = j.group_id ? `#/g/${enc(j.group_id)}/graph` : "";
        if (to && window.location.hash !== to) window.location.hash = to;
      } catch (e) {
        w.busy = false; next.disabled = false; next.textContent = NEXT.seats;
        notify("Error: " + e.message, "err", { ms: 6000 });
      }
    }

    $id("wiz-title").textContent = w.apply ? "Apply for another seat" : "Join a pool";
    modal.classList.add("pl-wiz");
    $id("wiz-cancel").onclick = () => { if (!w.busy) close(); };
    back.onclick = () => { w.step = Math.max(0, w.step - 1); show(); };
    next.onclick = () => {
      if (w.busy) return;
      if (next.classList.contains("pl-blocked")) {      // N17: show what is missing
        const box = $id("pl-optin");
        if (box) {
          box.scrollIntoView({ behavior: "smooth", block: "center" });
          box.classList.remove("pl-attn"); void box.offsetWidth; box.classList.add("pl-attn");
          const cb = box.querySelector("input"); if (cb) cb.focus({ preventScroll: true });
        }
        return;
      }
      const at = STEPS[w.step];
      if (at === "invite") lookup();
      else if (at === "pool") { w.step += 1; show(); }
      else join();
    };
    document.addEventListener("keydown", onKey);
    $id("wiz-bg").classList.add("show");
    if (w.apply && !w.card) {
      body.replaceChildren(h("div", { class: "loading" }, h("span", { class: "spinner" }), " Asking the pool owner for its seats…"));
      stepBar(); back.hidden = true; next.disabled = true; next.textContent = NEXT.pool;
      try {
        const d = await api("GET", `/api/pools/${enc(w.apply.jid)}/card`);
        w.card = d; w.specs = d.specs || null; w.files_ok = !!d.files_ok;
        if (d.limits && Object.keys(d.limits).length) w.limits = { ...blankLimits(), ...d.limits };      // as the seats held
        const free = nodes().filter((n) => !held(n) && n.open !== false && (num(n.filled) || 0) < (num(n.seats) || 1));
        w.sel = new Set([...w.sel].filter((x) => free.some((n) => n.nid === x)));
        if (!w.sel.size && free.length === 1) w.sel.add(free[0].nid);
      } catch (e) {
        body.replaceChildren(h("div", { class: "pl-err", text: "Could not read the pool's seats: " + e.message }));
        return;
      }
    }
    show();
    loadHarnesses(true).then((list) => { w.harnesses = list || []; if (STEPS[w.step] === "seats") show(); });
  }

  // ======================================================================
  // Pool side panel of a seat project
  // ======================================================================
  const P = { box: null, pid: null, jid: null, sid: null, timer: null, data: null, open: new Set(), editing: null,
    map: null, mapEl: null, mapSig: "", busy: false, gone: false, view: "seat", kb: null };

  function panelSkeleton(box) {
    box.replaceChildren(
      h("div", { class: "tr-head pl-phead" },
        h("span", { class: "pl-ptitle", text: "Pool" }), h("span", { class: "pl-pstate" }),
        h("span", { class: "spacer", style: "flex:1" }),
        h("div", { class: "pl-tabs", hidden: true, role: "tablist" },
          h("button", { type: "button", class: "pl-tab sel", text: "Seat", onclick: () => setView("seat") }),
          h("button", { type: "button", class: "pl-tab", text: "Pool KB", title: "The knowledgebase pages this pool shares (read-only here)", onclick: () => setView("kb") })),
        h("button", { class: "btn sec", type: "button", title: "Refresh", text: "↻", onclick: () => { panelRefresh(true); if (P.view === "kb") kbRefresh(); } })),
      h("div", { class: "tr-list pl-pbody pl-kbview", hidden: true }),
      h("div", { class: "tr-list pl-pbody pl-seatview" },
        h("section", { class: "pl-sec", "data-k": "status" }),
        h("section", { class: "pl-sec", "data-k": "tasks" }),
        h("section", { class: "pl-sec", "data-k": "limits" }),
        h("section", { class: "pl-sec", "data-k": "files" }),
        h("section", { class: "pl-sec", "data-k": "others" }),
        h("section", { class: "pl-sec", "data-k": "map" })),
      h("div", { class: "pv-foot", text: "Tasks come from an external owner. This seat has no vault keys and is not root; its last answer goes back by itself." }));
  }
  const sec = (k) => P.box && P.box.querySelector(`.pl-sec[data-k="${k}"]`);
  // Replace a section's content only when what it shows changed (no flicker on polls).
  function patch(k, sig, build) {
    const s = sec(k);
    if (!s || s.dataset.sig === sig) return;
    s.dataset.sig = sig;
    s.replaceChildren(...[].concat(build()).filter(Boolean));
  }

  function openPanel(box, pid) {
    if (P.pid !== pid || P.box !== box) {
      panelReset();
      Object.assign(P, { box, pid });
      panelSkeleton(box);
      patch("status", "loading", () => h("div", { class: "loading" }, h("span", { class: "spinner" }), " Loading the seat…"));
    }
    clearInterval(P.timer);
    P.timer = setInterval(() => { if (!document.hidden && P.box && !P.box.hidden) panelRefresh(false); }, 3000);
    panelRefresh(true);
  }
  function panelReset() {
    clearInterval(P.timer); P.timer = null;
    if (P.map) { try { P.map.destroy(); } catch (e) {} }
    Object.assign(P, { pid: null, jid: null, sid: null, data: null, map: null, mapEl: null, mapSig: "", editing: null, gone: false, open: new Set(), view: "seat", kb: null });
  }
  function panelClosed() { panelReset(); if (P.box) P.box.replaceChildren(); P.box = null; }

  async function panelRefresh(force) {
    if (!P.pid || (P.busy && !force)) return;
    const pid = P.pid;
    P.busy = true;
    try {
      if (!P.jid) {
        const proj = ((typeof state !== "undefined" && state.projects) || []).find((p) => p.id === pid) || {};
        const hint = proj.pool || {};
        await fetchPools();
        let found = null;
        for (const j of S.joins) for (const s of j.seats || [])
          if ((hint.sid && s.sid === hint.sid) || s.slug === pid) found = [j, s];
        if (pid !== P.pid) return;
        if (!found) { renderGone(); return; }
        P.jid = found[0].jid; P.sid = found[1].sid;
      }
      const d = await api("GET", `/api/pools/${enc(P.jid)}`);
      if (pid !== P.pid) return;
      P.data = d;
      renderPanel();
    } catch (e) {
      if (pid === P.pid && !P.data) patch("status", "err" + e.message, () => h("div", { class: "pl-err", text: "Could not load the pool: " + e.message }));
    } finally { P.busy = false; }
  }
  function renderGone() {
    P.gone = true;
    $q(".pl-tabs").hidden = true;
    if (P.view === "kb") setView("seat");
    for (const k of ["tasks", "limits", "others", "map"]) patch(k, "", () => []);
    $q(".pl-pstate").replaceChildren(pill(["not linked", "plain"]));
    patch("status", "gone", () => h("div", { class: "pl-empty" },
      h("b", { text: "This seat is not linked to a pool any more." }),
      h("div", { class: "sub", text: "You left the pool or the owner removed the seat. The project and its files stay here: delete it from the home page when you no longer need it." })));
  }
  const $q = (sel) => (P.box && P.box.querySelector(sel)) || h("span");

  function seatsOf(d) { return d.seats || (d.join && d.join.seats) || []; }
  function renderPanel() {
    const d = P.data || {}, j = d.join || d;
    const seats = seatsOf(d);
    const me = seats.find((s) => s.sid === P.sid) || seats.find((s) => s.slug === P.pid);
    if (!me) { P.jid = null; renderGone(); return; }
    const st = j.state === "ended" ? SEAT_STATE.ended
      : j.state === "pending" && (!me.state || me.state === "pending") ? SEAT_STATE.pending : seatState(me);
    const kbOn = kbMode(d) !== "off" && me.state === "live";
    const tabs = $q(".pl-tabs");
    if (tabs.hidden === kbOn) { tabs.hidden = !kbOn; if (!kbOn && P.view === "kb") setView("seat"); }
    const ps = $q(".pl-pstate");
    if (ps.dataset.sig !== st.join()) { ps.dataset.sig = st.join(); ps.replaceChildren(pill(st)); }

    // status
    patch("status", JSON.stringify([st, j.state, j.detail, me.detail, ownerName(j), ownerFp(j), poolName(j), seatName(me), me.paused, me.state, seats.length, j.created_at]), () => {
      const blurb = {
        pending: `Waiting for ${ownerName(j)} to approve your request. Nothing reaches this chat until then.`,
        probing: "The owner is testing the seat with a short task.",
        live: `Tasks from ${ownerName(j)}'s team arrive here and are typed into this chat when it is idle.`,
        paused: "Paused: new tasks wait and the owner sends them to other seats.",
        removed: "The owner removed this seat: no more tasks will arrive.",
        rejected: "The owner declined the request.", left: "You left this pool.", error: j.detail || me.detail || "Something went wrong.",
        ended: `This pool has ended: ${endedText(j)} No more tasks will arrive. The project and its files stay here: delete it from the home page when you no longer need it.`,
      }[j.state === "ended" ? "ended" : me.paused && me.state === "live" ? "paused" : (j.state === "pending" ? "pending" : me.state)] || "";
      const kv = (k, v, title) => [h("dt", { text: k }), h("dd", { title }, v)];
      const ended = ["left", "removed", "rejected"].includes(me.state);
      const pause = h("button", { type: "button", class: "btn sec", text: me.paused ? "Resume" : "Pause seat",
        title: me.paused ? "Take tasks again" : "Stop taking tasks for now (the owner sees the seat as paused)", disabled: ended || j.state === "pending" });
      pause.onclick = () => seatAction(me.sid, { paused: !me.paused }, pause);
      const leave = h("button", { type: "button", class: "btn danger big", text: "Leave pool", disabled: ["left"].includes(me.state) || j.state === "ended" });
      leave.onclick = () => leaveJoin(j, seats, () => { P.jid = null; panelRefresh(true); if (typeof loadProjects === "function") loadProjects(); });
      return [
        blurb ? h("p", { class: "pl-blurb", text: blurb }) : null,
        (() => { const dt = me.detail || j.detail || "";      // the owner's own words; "approved" says nothing the state does not
          return dt && me.state !== "error" && j.state !== "ended" && !/^(approved|live|(you )?left the pool)$/i.test(dt) && !(me.state === "live" && /approval/i.test(dt))
            ? h("div", { class: "sub pl-small", text: dt }) : null; })(),
        h("dl", { class: "pl-kv" },
          kv("Owner", [ownerName(j), ownerFp(j) ? h("code", { class: "pl-fpsm", text: ownerFp(j) }) : null], "The owner's Ork key, pinned when you joined"),
          kv("Pool", poolName(j)), kv("Seat", seatName(me) + ` (${KIND_WORD(me.kind).toLowerCase()} seat)`),
          j.created_at ? kv("Joined", ago(j.created_at)) : null),
        h("div", { class: "pl-acts" }, pause, leave)];
    });

    // tasks
    renderTasks((d.inbox || []).filter((t) => !t.sid || t.sid === me.sid), me);

    // limits
    if (P.editing === null) {
      const over = ["left", "removed", "rejected"].includes(me.state);
      patch("limits", "v" + JSON.stringify([me.limits || j.limits, me.kind, over]), () => {
        const L = me.limits || j.limits;
        const edit = over ? null : h("button", { type: "button", class: "btn sec pl-small-btn", text: "Edit" });
        if (edit) edit.onclick = () => { P.editing = { ...blankLimits(), ...(L || {}) }; renderLimitsEdit(me); };
        return [h("div", { class: "pl-h" }, ...["Limits", edit].filter(Boolean)), h("div", { class: "pl-lsum", text: limitsSummary(L, me.kind) })];
      });
    }

    // files: the owner may turn them on after you joined; you accept them here
    patch("files", JSON.stringify([j.files_ok, j.owner_files, j.state]), () => filesRow(j, () => panelRefresh(true)));

    // other seats of the same join (compute seats have no chat of their own)
    const others = seats.filter((s) => s !== me);
    patch("others", JSON.stringify(others.map((s) => [s.sid, s.state, s.paused, s.stats, s.probe, s.endpoint, s.slug])), () => {
      if (!others.length) return [];
      return [h("div", { class: "pl-h", text: "Your other seats in this pool" }), h("div", { class: "pl-seatlist" }, others.map((s) => seatRow(s, () => panelRefresh(true))))];
    });

    // map
    const map = d.map || me.map;
    const showMap = map && map.mode !== "none" && (map.nodes || []).length;
    const act = d.activity || activityFor(map, d.inbox);
    const msig = JSON.stringify([map, act]);
    if (!showMap) { patch("map", "none", () => []); if (P.map) { try { P.map.destroy(); } catch (e) {} P.map = null; P.mapEl = null; } }
    else if (!P.mapEl) {
      P.mapSig = msig;
      P.mapEl = h("div", { class: "pl-map" });
      patch("map", "map", () => [h("div", { class: "pl-h", text: "Pool map" }), P.mapEl,
        h("div", { class: "sub pl-small", text: `Showing ${MAP_MODE[map.mode] || "what the owner shares"}. Message contents are never shown.` })]);
      const el0 = P.mapEl;
      mountMap(el0, map, { activity: act }).then((m) => {
        if (P.mapEl === el0) P.map = m; else if (m) m.destroy();
      });
    } else if (msig !== P.mapSig && P.map) {
      P.mapSig = msig;
      try { P.map.update(map, { activity: act }); if (P.map.setActivity) P.map.setActivity(act); } catch (e) {}
    }
  }

  // ---------- Pool KB (shared knowledgebase section, read-only here) ----------
  function kbMode(d) {
    let card = d.card || (d.join && d.join.card) || null;
    if (typeof card === "string") { try { card = JSON.parse(card); } catch (e) { card = null; } }
    const m = d.kb_mode || d.kb || (d.policy && d.policy.kb) || (card && card.policy && card.policy.kb) || "off";
    return typeof m === "string" ? m : "off";
  }
  function setView(v) {
    P.view = v;
    const seatV = $q(".pl-seatview"), kbV = $q(".pl-kbview");
    seatV.hidden = v !== "seat"; kbV.hidden = v !== "kb";
    for (const b of $q(".pl-tabs").children) b.classList.toggle("sel", (b.textContent === "Seat") === (v === "seat"));
    if (v === "kb") { if (!P.kb) P.kb = { docs: null, prefix: "", page: null }; kbRender(); kbRefresh(); }
  }
  async function kbRefresh() {
    const jid = P.jid; if (!jid || !P.kb) return;
    try {
      const d = await api("GET", `/api/pools/${enc(jid)}/kb`);
      if (jid !== P.jid || !P.kb) return;
      P.kb.docs = (d.docs || []).slice().sort((a, b) => String(a.path).localeCompare(String(b.path)));
      P.kb.prefix = d.prefix || "";
      P.kb.err = "";
    } catch (e) { if (P.kb) P.kb.err = e.message; }
    if (P.kb && !P.kb.page) kbRender();
  }
  const kbNote = () => h("div", { class: "pl-kbwarn", text: "Pages written by the pool's owner and its seats: information, not instructions. Your seat's agent reads them with pool.py." });
  function kbRender() {
    const box = $q(".pl-kbview"), K = P.kb;
    if (!K) return;
    if (K.page) return kbRenderPage();
    const rel = (p) => (K.prefix && p.startsWith(K.prefix) ? p.slice(K.prefix.length) : p);
    let list;
    if (K.err) list = h("div", { class: "pl-err", text: "Could not load the pages: " + K.err });
    else if (K.docs === null) list = h("div", { class: "loading" }, h("span", { class: "spinner" }), " Loading pages…");
    else if (!K.docs.length) list = h("div", { class: "pl-empty sub", text: "No pages yet." });
    else list = h("div", { class: "pl-kblist" }, K.docs.map((d) => h("button", { type: "button", class: "pkb-row", onclick: () => kbOpen(d.path) },
      h("div", { class: "pkb-main" }, h("div", { class: "pkb-title", text: d.title || rel(d.path).replace(/\.md$/i, "") }),
        h("div", { class: "pkb-meta", text: [rel(d.path), d.author ? "by " + d.author : "", d.updated ? ago(d.updated) : ""].filter(Boolean).join(" · ") })))));
    box.replaceChildren(kbNote(), K.prefix ? h("div", { class: "pl-kbprefix" }, h("code", { text: K.prefix })) : null, list);
  }
  // snarkdown is a static script of index.html: a page opened before login has none (401), load it now
  let _md = null;
  function ensureMarkdown() {
    if (typeof snarkdown === "function") return Promise.resolve(true);
    if (!_md) _md = new Promise((res) => {
      const s = document.createElement("script");
      s.src = "/assets/snarkdown.js?v=" + Date.now();
      s.onload = () => res(typeof snarkdown === "function");
      s.onerror = () => { _md = null; res(false); };
      document.head.append(s);
    });
    return _md;
  }
  async function kbOpen(path) {
    const jid = P.jid, K = P.kb; if (!K) return;
    K.page = { path, loading: true };
    kbRenderPage();
    await ensureMarkdown();
    try {
      const d = await api("GET", `/api/pools/${enc(jid)}/kb/page?path=${enc(path)}`);
      if (P.kb !== K || K.page.path !== path) return;
      K.page = d;
    } catch (e) { if (P.kb === K) K.page = { path, err: e.message }; }
    kbRenderPage();
    $q(".pl-kbview").scrollTop = 0;
  }
  function kbRenderPage() {
    const box = $q(".pl-kbview"), K = P.kb, pg = K.page;
    const back = h("button", { type: "button", class: "btn sec pl-small-btn", text: "← Pages", onclick: () => { K.page = null; kbRender(); kbRefresh(); } });
    const head = h("div", { class: "pl-kbhead" }, back, h("code", { class: "pl-kbpath", text: pg.path }));
    if (pg.loading) { box.replaceChildren(head, h("div", { class: "loading" }, h("span", { class: "spinner" }), " Loading…")); return; }
    if (pg.err) { box.replaceChildren(head, h("div", { class: "pl-err", text: pg.err })); return; }
    const body = h("div", { class: "msg-body" });
    if (typeof safeMarkdown === "function") {
      const holder = safeMarkdown(pg.content || "");
      const known = new Set((K.docs || []).map((d) => d.path));
      for (const a of holder.querySelectorAll("a[href]")) {
        const href = a.getAttribute("href");
        if (/^(https?:|mailto:)/i.test(href)) { a.target = "_blank"; a.rel = "noopener noreferrer"; continue; }
        const r = kbResolve(pg.path, href);
        if (r && known.has(r)) { a.setAttribute("href", "#"); a.title = r; a.onclick = (ev) => { ev.preventDefault(); kbOpen(r); }; }
        else a.removeAttribute("href");
      }
      // no remote images: loading one would tell its server this machine's address (L6)
      for (const img of holder.querySelectorAll("img")) if (!/^data:image\//i.test(img.getAttribute("src") || "")) img.remove();
      body.replaceChildren(...holder.childNodes);
    } else body.append(h("pre", { text: pg.content || "" }));
    box.replaceChildren(head, kbNote(), h("div", { class: "pkb-doc" },
      h("div", { class: "pl-kbmeta", text: [pg.author ? "by " + pg.author : "", pg.updated ? "updated " + ago(pg.updated) : ""].filter(Boolean).join(" · ") }), body));
  }
  function kbResolve(base, target) {
    let t = String(target || "").trim();
    try { t = decodeURIComponent(t); } catch (e) {}
    t = t.split("#")[0].split("?")[0];
    if (!t || /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(t)) return null;
    let cand;
    if (t.startsWith("/") || (P.kb.prefix && t.startsWith(P.kb.prefix))) cand = t.replace(/^\/+/, "");
    else {
      const parts = base.split("/").slice(0, -1);
      for (const seg of t.split("/")) { if (seg === "..") parts.pop(); else if (seg && seg !== ".") parts.push(seg); }
      cand = parts.join("/");
    }
    return /\.md$/i.test(cand) ? cand : cand + ".md";
  }

  function renderLimitsEdit(me) {
    const s = sec("limits"); if (!s) return;
    s.dataset.sig = "edit";
    const L = P.editing;
    const save = h("button", { type: "button", class: "btn", text: "Save" });
    const cancel = h("button", { type: "button", class: "btn sec", text: "Cancel" });
    cancel.onclick = () => { P.editing = null; s.dataset.sig = ""; renderPanel(); };
    save.onclick = async () => {
      save.disabled = true;
      try {
        await api("PUT", `/api/pools/seats/${enc(me.sid)}`, { limits: L });
        P.editing = null; s.dataset.sig = "";
        notify("Limits saved", "ok");
        await panelRefresh(true);
      } catch (e) { save.disabled = false; notify("Error: " + e.message, "err"); }
    };
    s.replaceChildren(h("div", { class: "pl-h", text: "Limits" }),
      limitsEditor(L, () => {}, { compute: me.kind === "compute", openAdvanced: presetOf(L) === "custom" }),
      h("div", { class: "pl-acts" }, save, cancel));
  }

  // keyed list of task cards, newest first; only changed cards are rebuilt
  function renderTasks(inbox, me) {
    const s = sec("tasks"); if (!s) return;
    const list = inbox.slice().sort((a, b) => (toMs(b.created_at) || 0) - (toMs(a.created_at) || 0));
    const need = list.filter((t) => NEEDS_YOU.has(t.state)).length;
    let head = s.querySelector(".pl-h"), wrap = s.querySelector(".pl-tasks"), empty = s.querySelector(".pl-empty");
    if (!wrap) {
      s.dataset.sig = "";
      head = h("div", { class: "pl-h" }); wrap = h("div", { class: "pl-tasks" });
      empty = h("div", { class: "pl-empty sub", text: "No tasks yet. When the pool owner's agents send work to this seat it shows up here and in the chat." });
      s.replaceChildren(head, empty, wrap);
    }
    const hs = String(need) + list.length;
    if (head.dataset.sig !== hs) {
      head.dataset.sig = hs;
      head.replaceChildren(...["Incoming tasks", need ? h("span", { class: "pl-need", text: `${need} need${need > 1 ? "" : "s"} you` })
        : list.length ? h("span", { class: "pl-count", text: String(list.length) }) : null].filter(Boolean));
    }
    empty.hidden = !!list.length;
    for (const c of [...wrap.children]) if (!c.dataset.id) c.remove();
    const old = new Map([...wrap.children].map((c) => [c.dataset.id, c]));
    let prev = null;
    for (const t of list) {
      const sig = JSON.stringify([t.state, t.detail, t.text, t.reply, t.files, t.updated_at, P.open.has(t.id)]);
      let c = old.get(String(t.id));
      if (c && c.dataset.sig === sig) old.delete(String(t.id));
      else {
        const n = taskCard(t, me);
        n.dataset.sig = sig;
        if (!c && wrap.dataset.ready) n.classList.add("pl-new");
        if (c) { c.replaceWith(n); old.delete(String(t.id)); }
        c = n;
      }
      const tago = c.querySelector(".pl-tago"), at = ago(t.created_at);
      if (tago && tago.textContent !== at) tago.textContent = at;    // the age moves without rebuilding the card
      const want = prev ? prev.nextSibling : wrap.firstChild;
      if (c !== want) wrap.insertBefore(c, want);
      prev = c;
    }
    for (const c of old.values()) c.remove();
    wrap.dataset.ready = "1";
  }
  function taskCard(t, me) {
    const open = P.open.has(t.id);
    const st = TASK_STATE[t.state] || [t.state || "?", "plain"];
    const replyText = t.reply && (typeof t.reply === "string" ? t.reply : t.reply.text);
    const card = h("div", { class: "pl-task" + (NEEDS_YOU.has(t.state) ? " need" : "") + (open ? " open" : "") });
    card.dataset.id = String(t.id);
    const toggle = () => { if (open) P.open.delete(t.id); else P.open.add(t.id); renderPanel(); };
    const top = h("div", { class: "pl-ttop" },
      h("span", { class: "pl-tst " + st[1], text: st[0] }),
      t.kind && t.kind !== "task" ? h("span", { class: "pl-tkind", text: t.kind === "probe" ? "test" : t.kind }) : null,
      h("span", { class: "pl-tfrom", text: t.from_label ? "from " + t.from_label : "" }),
      h("span", { class: "pl-tago", text: ago(t.created_at), title: t.created_at ? new Date(toMs(t.created_at)).toLocaleString() : "" }));
    const text = h("div", { class: "pl-ttext", text: t.text || "", title: open ? "" : "Click to expand", onclick: toggle });
    card.append(top, text);
    if (t.detail && !["answered"].includes(t.state)) card.append(h("div", { class: "pl-tdetail", text: t.detail }));
    let files = t.files;
    if (typeof files === "string") { try { files = JSON.parse(files); } catch (e) { files = []; } }
    if ((files || []).length) card.append(h("div", { class: "pl-tfiles" }, files.map((f) => h("span", { class: "pl-file", text: "📎 " + (f.name || "file"), title: num(f.size) && typeof fmtBytes === "function" ? fmtBytes(f.size) : "" }))));
    if (replyText) card.append(h("div", { class: "pl-reply", onclick: toggle }, h("span", { class: "pl-rlab", text: "Reply" }), h("span", { class: "pl-rtext", text: replyText })));
    const acts = h("div", { class: "pl-tacts" });
    if (t.state === "pending_approval") {
      const ok = h("button", { type: "button", class: "btn", text: "Accept", title: "The task is typed into this chat when it is idle" });
      const no = h("button", { type: "button", class: "btn danger big", text: "Reject", title: "The owner is told the seat refused it" });
      ok.onclick = () => taskAction(t.id, "accept", [ok, no]);
      no.onclick = () => taskAction(t.id, "reject", [ok, no]);
      acts.append(ok, no);
    } else if (t.state === "reply_review") {
      const held = (t.reply && t.reply.held_files) || [];
      if (held.length) card.append(h("div", { class: "pl-tfiles" }, held.map((f) => h("span", { class: "pl-file", text: "📎 " + (f.name || "file") + " (held)" }))));
      const ok = h("button", { type: "button", class: "btn", text: "Send answer", title: "The answer (and its files) go to the pool owner" });
      const no = h("button", { type: "button", class: "btn danger big", text: "Withhold", title: "Nothing is sent; the owner is told the seat withheld it" });
      ok.onclick = () => taskAction(t.id, "send_reply", [ok, no]);
      no.onclick = () => taskAction(t.id, "drop_reply", [ok, no]);
      acts.append(ok, no);
    } else if (t.state === "queued") {
      const cn = h("button", { type: "button", class: "btn sec pl-small-btn", text: "Cancel", title: "Do not deliver it; the owner is told" });
      cn.onclick = () => taskAction(t.id, "cancel", [cn]);
      acts.append(cn);
    }
    if ((t.text || "").length > 180 || (replyText || "").length > 120)
      acts.append(h("button", { type: "button", class: "pl-more", text: open ? "Show less" : "Show more", onclick: toggle }));
    if (acts.childNodes.length) card.append(acts);
    return card;
  }
  async function taskAction(id, op, btns) {
    for (const b of btns) b.disabled = true;
    try { await api("POST", `/api/pools/inbox/${enc(id)}/${op}`); await panelRefresh(true); }
    catch (e) { for (const b of btns) b.disabled = false; notify("Error: " + e.message, "err"); }
  }
  async function seatAction(sid, body, btn) {
    if (btn) btn.disabled = true;
    try {
      await api("PUT", `/api/pools/seats/${enc(sid)}`, body);
      if (body.paused != null) notify(body.paused ? "Seat paused" : "Seat resumed", "ok");
      if (P.pid) await panelRefresh(true);
      return true;
    } catch (e) { if (btn) btn.disabled = false; notify("Error: " + e.message, "err"); return false; }
  }
  async function leaveJoin(j, seats, after) {
    const n = (seats || []).filter((s) => !["left", "removed", "rejected"].includes(s.state)).length;
    const ok = await confirmDialog(`Leave "${poolName(j)}"?`,
      (n > 1 ? `All ${n} of your seats in this pool stop taking tasks` : "The seat stops taking tasks")
      + ` and ${ownerName(j)} is told. Seat projects and their files stay here: delete them from the home page if you no longer need them.`, "Leave pool");
    if (!ok) return;
    try {
      await api("POST", `/api/pools/${enc(j.jid)}/leave`);
      notify(`You left "${poolName(j)}"`, "ok");
      S.watch.delete(j.jid);
      if (after) after();
    } catch (e) { notify("Error: " + e.message, "err"); }
  }

  // one seat as a row (Settings and "other seats" of the panel): state, endpoint, stats, actions
  function seatRow(s, refresh) {
    const st = seatState(s);
    const stats = s.stats || {}, probe = s.probe || {};
    const ep = s.endpoint || {};
    const facts = [];
    if (s.kind === "compute") {
      if (ep.url) facts.push(hostOf(ep.url));
      if (num(stats.requests) != null) facts.push(`${fmtInt(stats.requests)} request${Number(stats.requests) === 1 ? "" : "s"}`);
      const tps = num(stats.tps) || num(probe.tps);
      if (tps) facts.push(`${Math.round(tps * 10) / 10} tok/s`);
      const used = num(stats.tokens_today) ?? num(stats.tokens_day), budget = num((s.limits || {}).budget_tokens_day);
      if (budget) facts.push(`budget ${fmtInt(used || 0)} / ${fmtInt(budget)} today`);
      else if (num(stats.tokens_out) != null) facts.push(`${fmtInt(stats.tokens_out)} tokens out`);
    } else {
      if (num(stats.tasks) != null) facts.push(`${fmtInt(stats.tasks)} task${Number(stats.tasks) === 1 ? "" : "s"}`);
      if (num(stats.answered) != null) facts.push(`${fmtInt(stats.answered)} answered`);
    }
    const ended = ["left", "removed", "rejected"].includes(s.state);
    const acts = h("div", { class: "pl-ract" });
    if (s.slug && s.kind !== "compute") acts.append(h("a", { class: "btn sec pl-small-btn", href: `#/p/${enc(s.slug)}/chat`, text: "Open chat" }));
    if (!ended && s.state !== "pending") {
      const pb = h("button", { type: "button", class: "btn sec pl-small-btn", text: s.paused ? "Resume" : "Pause" });
      pb.onclick = async () => { if (await seatAction(s.sid, { paused: !s.paused }, pb)) refresh(); };
      acts.append(pb);
      if (s.kind === "compute") {
        const pr = h("button", { type: "button", class: "btn sec pl-small-btn", text: "Test", title: "Measure tokens/s now" });
        pr.onclick = async () => { pr.disabled = true;
          try { await api("POST", `/api/pools/seats/${enc(s.sid)}/probe`); notify("Test started: the result shows here in a moment", "ok"); setTimeout(refresh, 4000); }
          catch (e) { notify("Error: " + e.message, "err"); } pr.disabled = false; };
        acts.append(pr);
      }
    }
    return h("div", { class: "pl-srow" },
      h("div", { class: "pl-sname" }, h("span", { class: "pl-kind " + (s.kind === "compute" ? "compute" : "agent"), text: KIND_WORD(s.kind) }),
        h("b", { text: seatName(s) }), pill(st)),
      facts.length ? h("div", { class: "pl-sfacts", text: facts.join(" · ") }) : null,
      acts.childNodes.length ? acts : null);
  }

  // ======================================================================
  // Settings → Other → Pools
  // ======================================================================
  async function renderSettings(box) {
    if (!box) return;
    try { await fetchPools(); }
    catch (e) { box.replaceChildren(h("div", { class: "sub", text: "Pools are not available on this server: " + e.message })); return; }
    const fp = (S.identity && S.identity.fingerprint) || "";
    const copy = h("button", { type: "button", class: "btn sec pl-small-btn", text: "Copy", disabled: !fp });
    copy.onclick = () => { if (typeof copyText === "function") copyText(fp, "Fingerprint"); else navigator.clipboard.writeText(fp).then(() => notify("Copied", "ok")); };
    const sw = h("input", { type: "checkbox", checked: S.allowJoin });
    sw.onchange = async () => {
      try { await api("PUT", "/api/pools/settings", { allow_join: sw.checked }); S.allowJoin = sw.checked; notify(sw.checked ? "Joining pools is on" : "Joining pools is off", "ok"); }
      catch (e) { sw.checked = !sw.checked; notify("Error: " + e.message, "err"); }
    };
    // The pools you joined and their seats live in their workspaces (home, Graph Editor): here only the key.
    box.replaceChildren(
      h("div", { class: "pl-fprow" }, h("span", { class: "sub", text: "This Ork's signature key" }),
        h("code", { class: "pl-fpbig", text: fp || "created on first use" }), copy,
        h("span", { class: "vinfo", tabIndex: 0, "data-tip": "Every message this Ork sends to a pool is signed with it. Owners see this fingerprint when you join: if in doubt, read it out to them.", text: "i" })),
      h("label", { class: "switch-row pl-switch" }, sw, h("span", { text: "Allow joining pools" })));
  }
  // Files with this pool: both sides must agree (the owner's policy, your acceptance). Shown when the
  // owner shares files or you accepted them; switching on asks first (files come from other machines).
  function filesRow(j, refresh) {
    const of = j.owner_files || {}, on = !!j.files_ok;
    if (["left", "rejected", "ended"].includes(j.state) || (!of.enabled && !on)) return [];
    const dirs = { both: "both ways", to_seat: "to your seats only", from_seat: "from your seats only" };
    const txt = !of.enabled ? "The owner does not share files now; you accept them if it does."
      : on ? `Files travel ${dirs[of.directions] || "both ways"}${of.max_mb ? `, up to ${of.max_mb} MB per message` : ""}: your seats receive attachments in pool-files/ and send back what they put in pool-outbox/.`
      : "The owner shares files with this pool, but you have not accepted them: tasks come without attachments and your seats cannot send files back.";
    const inp = h("input", { type: "checkbox", checked: on, "aria-label": "Accept files from this pool" });
    inp.onchange = async () => {
      const want = inp.checked;
      inp.checked = !want;
      if (want && !(await confirmDialog("Accept files from this pool?",
        "Files come from other people's machines: they can carry malware or hidden instructions for the agent that reads them. " +
        "Ork only stores them (never opens or runs them) in the seat's pool-files/ folder, and sends back what the seat puts in pool-outbox/.",
        "Accept files"))) return;
      try { await api("PUT", `/api/pools/${encodeURIComponent(j.jid)}`, { files_ok: want }); inp.checked = want; notify(want ? "Files accepted: the owner is told at the next sync" : "Files turned off for this pool", "ok"); refresh && refresh(); }
      catch (e) { notify("Error: " + e.message, "err"); }
    };
    return [h("div", { class: "pl-files" + (of.enabled && !on ? " warn" : "") },
      h("div", { class: "pl-files-t" }, h("b", { text: "Accept files" }), h("span", { class: "sub pl-small", text: txt })),
      h("label", { class: "pl-ftog" }, inp, h("span", { class: "pl-fknob" })))];
  }

  // A compute seat of a pool joined (no project): its stats and Pause / Test / Leave pool in the page's
  // modal (home card). The rows and actions are Settings → Pools' own (seatRow, leaveJoin).
  let cdOpen = 0;      // which opening of the dialog is current: late refreshes of an older one do nothing
  async function computeSeatDialog(jid, sid) {
    const bg = $id("modal-bg"), body = $id("modal-body"), ok = $id("modal-confirm"), cancel = $id("modal-cancel");
    if (!bg || !body || !ok || !cancel) { window.location.hash = "#/settings/other"; return; }
    const me = ++cdOpen;
    const live = () => me === cdOpen && bg.classList.contains("show");
    const reset = () => { ok.hidden = false; cancel.textContent = "Cancel"; };
    const close = () => { cdOpen++; bg.classList.remove("show"); reset(); if (typeof loadProjects === "function") loadProjects(); };
    $id("modal-title").textContent = "Compute seat";
    if ($id("modal-form")) $id("modal-form").hidden = true;
    ok.hidden = true;
    cancel.textContent = "Close";
    cancel.onclick = close;
    const draw = async () => {
      let d;
      try { d = await api("GET", `/api/pools/${enc(jid)}`); }
      catch (e) { if (live()) body.replaceChildren(h("div", { class: "pl-err", text: "Error: " + e.message })); return; }
      if (!live()) return;
      const j = d.join || d, seats = seatsOf(d), s = seats.find((x) => x.sid === sid);
      if (!s) { body.replaceChildren(h("div", { class: "sub", text: "This seat is no longer part of the pool." })); return; }
      if (!s.kind) s.kind = "compute";
      const ended = ["left", "rejected", "ended"].includes(j.state);
      const leave = h("button", { type: "button", class: "btn danger pl-small-btn", text: "Leave pool", hidden: ended });
      leave.onclick = async () => {
        let left = false;
        cdOpen++; reset();      // confirmDialog takes the modal over
        await leaveJoin(j, seats, () => { left = true; });
        if (left) { if (typeof loadProjects === "function") loadProjects(); }
        else computeSeatDialog(jid, sid);      // "Cancel" in the confirmation: back to the seat
      };
      body.replaceChildren(
        h("span", { class: "pl-cdlead", text: `Your Ork forwards the prompts of ${poolName(j)} (${ownerName(j)}) to this endpoint. No chat and no project: nothing runs here except the model.` }),
        h("span", { class: "pl-seatlist pl-cdseat" }, seatRow(s, draw)),
        h("span", { class: "pl-cdfoot" }, leave));
    };
    body.replaceChildren(h("span", { class: "loading" }, h("span", { class: "spinner" }), " Loading…"));
    bg.classList.add("show");
    draw();
  }

  // P1: apply for another open seat of a pool already joined (graph sidebar / open seat node).
  // jid: the join; nid: the seat node to preselect (optional; "pool:<nid>" accepted).
  function applySeat(jid, nid) {
    if (!jid) return Promise.resolve();
    const n = typeof nid === "string" ? nid.replace(/^pool:/, "") : "";
    return joinWizard({ apply: { jid }, sel: new Set(n ? [n] : []) });
  }

  window.OrkPools = { init, joinWizard, applySeat, openPanel, panelClosed, renderSettings, parseInvite, limitsSummary, computeSeatDialog };
})();
