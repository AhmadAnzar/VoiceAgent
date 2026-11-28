// Small pieces of interface chrome shared by the app and the actions: the status pill, the banner,
// toasts and dialog helpers.
import { $, clear, el, icon } from "./util.js";

export function setStatus(state, text) {
  var s = $("status"); s.setAttribute("data-state", state); $("status-txt").textContent = text;
}
export function banner(kind, message, actions) {
  var b = $("banner"); clear(b);
  if (!message) { b.hidden = true; return; }
  b.hidden = false;
  b.className = "banner" + (kind === "error" ? " error" : "");
  b.appendChild(icon(kind === "error" ? "alert" : "info"));
  b.appendChild(el("div", { "class": "grow", text: message }));
  (actions || []).forEach(function (a) {
    var btn = el("button", { "class": "btn" + (a.primary ? " primary" : ""), type: "button", text: a.label });
    btn.addEventListener("click", a.run); b.appendChild(btn);
  });
}

export function toast(message, ok) {
  var t = $("toast"); t.textContent = message; t.className = "on" + (ok === false ? " bad" : "");
  clearTimeout(toast.timer); toast.timer = setTimeout(function () { t.className = ""; }, 4200);
}

export function openDlg(id) { var d = $(id); if (typeof d.showModal === "function") { if (!d.open) d.showModal(); } else d.setAttribute("open", ""); }
export function closeDlg(id) { var d = $(id); if (typeof d.close === "function") d.close(); else d.removeAttribute("open"); }
export function showErr(id, message) { var e = $(id); e.textContent = message || ""; e.hidden = !message; }
export function busy(btn, on, label) { btn.disabled = on; if (label) btn.textContent = on ? "Please wait…" : label; }
