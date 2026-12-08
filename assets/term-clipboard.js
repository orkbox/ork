// Added by Ork to ttyd's terminal page: copy to the browser clipboard.
// tmux (mouse mode) copies a mouse selection with an OSC 52 escape sequence; ttyd's page does
// not handle it, so the text never reached the clipboard. This registers the handler.
(function () {
  function decode(b64) {
    const bin = atob(b64);
    return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
  }

  function fallbackCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    if (window.term) window.term.focus();
    return ok;
  }

  function toast(msg) {
    let el = document.getElementById("ork-copy-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "ork-copy-toast";
      el.style.cssText = "position:fixed;right:12px;bottom:12px;z-index:9999;padding:6px 10px;" +
        "border-radius:6px;background:#1f232c;color:#e6e8ee;border:1px solid #58d68d;" +
        "font:12px sans-serif;opacity:0;transition:opacity .2s;pointer-events:none";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.style.opacity = "1";
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.style.opacity = "0"; }, 1500);
  }

  function copy(text) {
    const done = () => toast(`Copied ${text.length} characters`);
    const fail = () => (fallbackCopy(text) ? done() : toast("Copy blocked by the browser: use Shift+drag"));
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, fail);
    } else {
      fail();
    }
  }

  function hook() {
    const t = window.term;
    if (!t || !t.parser) { setTimeout(hook, 200); return; }
    // OSC 52 ; <selection> ; <base64 text>   ("?" asks to read the clipboard: not supported)
    t.parser.registerOscHandler(52, (data) => {
      const i = data.indexOf(";");
      const payload = i >= 0 ? data.slice(i + 1) : data;
      if (payload && payload !== "?") {
        try { copy(decode(payload)); } catch (e) { /* malformed sequence: ignore */ }
      }
      return true;
    });
    document.documentElement.dataset.orkClipboard = "on";
  }

  hook();
})();
