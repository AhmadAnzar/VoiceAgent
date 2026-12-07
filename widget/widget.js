// "Talk to us" widget for a clinic website. A classic script (not a module) so a site owner can embed it with one tag.
//
// Add one line to any page:
//   <script src="https://your-host/widget.js" data-bot-url="https://your-bot-host" defer></script>
//
// It adds a button; pressing it opens the voice assistant in a panel on the same page. The
// assistant itself runs on the bot server (data-bot-url); this file holds no keys and no data.

(function () {
"use strict";

/** The address of the bot's patient call page (/call/), from the address the site owner configured. */
function clientUrl(botUrl) {
  let url;
  try {
    url = new URL(botUrl || "http://localhost:7860");
  } catch (e) {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  return new URL("call/", url.href.endsWith("/") ? url.href : url.href + "/").href;
}

/** Whether the page may use a microphone. Browsers allow it only on https or localhost. */
function micAllowed(loc) {
  const host = loc.hostname;
  return loc.protocol === "https:" || host === "localhost" || host === "127.0.0.1" || host === "[::1]";
}

const STYLE = `
.cw-btn{position:fixed;right:20px;bottom:20px;z-index:2147483000;display:flex;align-items:center;gap:8px;
  padding:12px 18px;border:0;border-radius:999px;background:#2a6fdb;color:#fff;font:600 15px/1 system-ui,sans-serif;
  box-shadow:0 6px 20px rgba(0,0,0,.25);cursor:pointer}
.cw-btn:hover{background:#245fbb}.cw-btn:focus-visible{outline:3px solid #fff;outline-offset:2px;box-shadow:0 0 0 5px #2a6fdb}
.cw-panel{position:fixed;right:20px;bottom:76px;z-index:2147483000;width:min(380px,calc(100vw - 24px));
  height:min(560px,calc(100vh - 100px));display:flex;flex-direction:column;background:#fff;color:#111;
  border-radius:14px;overflow:hidden;box-shadow:0 12px 40px rgba(0,0,0,.35);font:14px/1.4 system-ui,sans-serif}
.cw-panel[hidden]{display:none}
.cw-head{display:flex;align-items:center;justify-content:space-between;padding:10px 14px;background:#f3f5f9;border-bottom:1px solid #dde2ea}
.cw-title{font-weight:600}.cw-close{border:0;background:none;font-size:22px;line-height:1;cursor:pointer;padding:2px 8px;color:#444}
.cw-close:focus-visible{outline:2px solid #2a6fdb}
.cw-frame{flex:1;border:0;width:100%}.cw-note{padding:16px;color:#7a1f1f}
`;

function mount(script) {
  const url = clientUrl(script.dataset.botUrl);
  const label = script.dataset.label || "Talk to us";
  const style = document.createElement("style");
  style.textContent = STYLE;
  document.head.append(style);

  const button = document.createElement("button");
  button.type = "button";
  button.className = "cw-btn";
  button.setAttribute("aria-expanded", "false");
  button.textContent = "\u{1F399}  " + label;

  const panel = document.createElement("div");
  panel.className = "cw-panel";
  panel.hidden = true;
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", label);

  const head = document.createElement("div");
  head.className = "cw-head";
  const title = document.createElement("span");
  title.className = "cw-title";
  title.textContent = label;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "cw-close";
  close.setAttribute("aria-label", "Close");
  close.textContent = "×";
  head.append(title, close);
  panel.append(head);

  let frame = null;
  function body() {
    if (frame || panel.querySelector(".cw-note")) return;
    if (!url || !micAllowed(location)) {
      const note = document.createElement("p");
      note.className = "cw-note";
      note.textContent = !url
        ? "The assistant is not set up correctly on this page."
        : "Voice calls need a secure (https) page. Please use the secure address of this site.";
      panel.append(note);
      return;
    }
    frame = document.createElement("iframe");
    frame.className = "cw-frame";
    frame.src = url;
    frame.title = label;
    frame.allow = "microphone; autoplay";
    panel.append(frame);
  }

  function setOpen(open) {
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    if (open) body();
    // Closing removes the frame, which ends the call and releases the microphone.
    if (!open && frame) { frame.remove(); frame = null; }
    (open ? close : button).focus();
  }

  button.addEventListener("click", () => setOpen(panel.hidden));
  close.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
  document.body.append(panel, button);
}

const current = typeof document !== "undefined" ? document.currentScript : null; // the <script> tag that loaded this file
if (current && !document.querySelector(".cw-btn")) {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => mount(current));
  else mount(current);
}

if (typeof module !== "undefined" && module.exports) module.exports = { clientUrl, micAllowed }; // for the tests
})();
