// Added by Ork to ttyd's terminal page (in <head>, before ttyd's own script): what the chat
// shows when its connection drops. ttyd's reconnect is turned off (-t disableReconnect=true);
// this shows "Disconnected", reconnects on any key, and (Settings → Other) counts down and
// retries by itself a limited number of times. A retry first checks that Ork answers, then
// reloads the page: the tmux session behind it keeps running, so nothing is lost.
// window.ORK_RECONNECT = {enabled, max, delay} is set by Ork just before this script.
(function () {
  "use strict";
  var cfg = window.ORK_RECONNECT || {};
  var enabled = cfg.enabled !== false;
  var max = Math.max(0, parseInt(cfg.max, 10) || 0) || 3;
  var delay = Math.max(1, Number(cfg.delay) || 10);
  var KEY = "ork-reconnect:" + location.pathname;    // attempts so far (survive the reload)

  function attempts() { try { return parseInt(sessionStorage.getItem(KEY), 10) || 0; } catch (e) { return 0; } }
  function setAttempts(n) { try { sessionStorage.setItem(KEY, String(n)); } catch (e) {} }

  var leaving = false;
  window.addEventListener("pagehide", function () { leaving = true; });
  window.addEventListener("beforeunload", function () { leaving = true; });

  var overlay = null, lines = null, timer = null, busy = false, shown = false;

  function build() {
    overlay = document.createElement("div");
    overlay.id = "ork-disconnected";
    overlay.style.cssText = "position:fixed;inset:0;z-index:10000;display:flex;align-items:center;" +
      "justify-content:center;background:rgba(15,17,21,.82);cursor:pointer;" +
      "font:14px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#e6e8ee;text-align:center";
    var box = document.createElement("div");
    box.style.cssText = "padding:18px 26px;border:1px solid #2a2f3a;border-radius:10px;background:#171a21;" +
      "box-shadow:0 8px 24px rgba(0,0,0,.4);max-width:90vw";
    lines = [0, 1, 2].map(function (i) {
      var d = document.createElement("div");
      if (i === 0) d.style.cssText = "font-weight:700;font-size:16px;color:#ef5b6b";
      else d.style.color = i === 1 ? "#8a92a3" : "#e6e8ee";
      box.appendChild(d);
      return d;
    });
    overlay.appendChild(box);
    overlay.addEventListener("click", function () { tryNow(false); });
    document.body.appendChild(overlay);
  }

  function show(title, hint, status) {
    if (!overlay) build();
    lines[0].textContent = title;
    lines[1].textContent = hint;
    lines[2].textContent = status || "";
    lines[2].style.display = status ? "" : "none";
    overlay.style.display = "flex";
    shown = true;
  }

  function hide() {
    clearInterval(timer); timer = null;
    if (overlay) overlay.style.display = "none";
    shown = false; busy = false;
  }

  function idle(extra) {      // no automatic retry left (or turned off): wait for a key
    clearInterval(timer); timer = null;
    show("Disconnected", "(press any key to reconnect now)", extra);
  }

  function countdown() {
    var n = attempts();
    if (!enabled) return idle("");
    if (n >= max) return idle("Automatic reconnection stopped after " + max + " attempt" + (max > 1 ? "s" : ""));
    var end = Date.now() + delay * 1000;
    clearInterval(timer);
    var tick = function () {
      var left = Math.max(0, (end - Date.now()) / 1000);
      show("Disconnected", "(press any key to reconnect now)",
        "Automatically reconnecting in " + left.toFixed(2) + " seconds (attempt " + (n + 1) + " of " + max + ")");
      if (left <= 0) { clearInterval(timer); timer = null; tryNow(true); }
    };
    tick();
    timer = setInterval(tick, 50);
  }

  function tryNow(auto) {
    if (busy) return;
    busy = true;
    clearInterval(timer); timer = null;
    setAttempts(auto ? attempts() + 1 : 0);        // a key press starts the count again
    show("Disconnected", "Reconnecting…", "");
    fetch(location.href, { cache: "no-store", credentials: "same-origin" }).then(function (r) {
      if (r.ok) { leaving = true; location.reload(); return; }
      busy = false;
      if (r.status === 401) return idle("Signed out of Ork: reload the page and sign in");
      countdown();
    }, function () { busy = false; countdown(); });
  }

  function onClose() {
    if (leaving) return;
    if (!shown) countdown();
  }

  function onOpen() { setAttempts(0); hide(); }

  // While the notice is up, any key reconnects (and does not reach the terminal).
  window.addEventListener("keydown", function (e) {
    if (!shown) return;
    if (["Shift", "Control", "Alt", "Meta", "CapsLock"].indexOf(e.key) >= 0) return;
    e.preventDefault(); e.stopImmediatePropagation();
    tryNow(false);
  }, true);

  // Watch the terminal's WebSocket (ttyd opens it with the "tty" protocol).
  var Native = window.WebSocket;
  if (!Native) return;
  function Watched(url, protocols) {
    var ws = protocols === undefined ? new Native(url) : new Native(url, protocols);
    if ([].concat(protocols || []).indexOf("tty") >= 0) {
      ws.addEventListener("open", onOpen);
      ws.addEventListener("close", onClose);
    }
    return ws;
  }
  Watched.prototype = Native.prototype;
  ["CONNECTING", "OPEN", "CLOSING", "CLOSED"].forEach(function (k) { Watched[k] = Native[k]; });
  window.WebSocket = Watched;
})();
