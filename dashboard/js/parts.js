// Pieces every card uses: an empty-state block, and isolation so one broken card cannot blank the page.
import { $, clear, el, icon } from "./util.js";

// ---- reusable bits ----
export function emptyState(iconName, title, hint) {
  var d = el("div", { "class": "empty" }, [icon(iconName), el("div", { text: title })]);
  if (hint) d.appendChild(el("div", { text: hint }));
  return d;
}
export function section(id, fn, data) {
  // A failure in one card must never blank the others.
  var host = $(id);
  try { fn(host, data); }
  catch (e) {
    clear(host);
    host.appendChild(emptyState("alert", "This section could not be shown", "The rest of the dashboard is unaffected."));
    if (window.console) console.error("dashboard section " + id + " failed", e);
  }
}
