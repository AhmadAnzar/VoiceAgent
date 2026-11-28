// Pure helpers and safe DOM builders. Nothing here touches the DOM when imported, so the pure
// functions can be unit tested with Node. All API text goes into the page through textContent.
import { TZ } from "./config.js";

// ---- icons: static path data written here, never taken from the API ----
const ICONS = {
  phone: "M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z",
  cal: "M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 16l2 2 4-4",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  bell: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9M13.73 21a2 2 0 0 1-3.46 0",
  alert: "M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0zM12 9v4M12 17h.01",
  timer: "M10 2h4M12 14l3-3M12 22a8 8 0 1 0 0-16 8 8 0 0 0 0 16z",
  refresh: "M23 4v6h-6M1 20v-6h6M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15",
  sliders: "M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42",
  moon: "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z",
  monitor: "M20 3H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zM8 21h8M12 17v4",
  plus: "M12 5v14M5 12h14",
  info: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01",
  chev: "M6 9l6 6 6-6",
  help: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01",
  inbox: "M22 12h-6l-2 3h-4l-2-3H2M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"
};
const SVG_NS = "http://www.w3.org/2000/svg";
export function icon(name, cls) {
  var s = document.createElementNS(SVG_NS, "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("class", "ico" + (cls ? " " + cls : ""));
  s.setAttribute("aria-hidden", "true");
  var p = document.createElementNS(SVG_NS, "path");
  p.setAttribute("d", ICONS[name] || "");
  s.appendChild(p);
  return s;
}

// ---- safe DOM helpers: API text only ever goes in through textContent ----
export function $(id) { return document.getElementById(id); }
export function el(tag, props, kids) {
  var n = document.createElement(tag);
  var p = props || {};
  Object.keys(p).forEach(function (k) {
    if (k === "text") n.textContent = p[k];
    else if (k === "class") n.className = p[k];
    else n.setAttribute(k, p[k]);
  });
  (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
  return n;
}
export function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }
export function txt(v, fallback) { return typeof v === "string" && v.trim() ? v : (fallback == null ? "" : fallback); }
export function num(v) {
  if (v === null || v === undefined || v === "" || typeof v === "boolean") return null;
  var x = Number(v); return isFinite(x) ? x : null;
}
export function cnt(v) { var x = num(v); return x == null ? 0 : Math.max(0, x); }  // counts are never negative
export function arr(v) { return Array.isArray(v) ? v.filter(function (x) { return x && typeof x === "object"; }) : []; }

export const nf = new Intl.NumberFormat("en-IN");
export const fmtTime = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, hour: "numeric", minute: "2-digit", hour12: true });
export const fmtDayLong = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, weekday: "long", day: "numeric", month: "short" });
export const fmtStamp = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true });
export const fmtWeekday = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, weekday: "short" });
export const fmtDM = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, day: "numeric", month: "short" });

export function dateOf(v) { var d = new Date(v); return isNaN(d.getTime()) ? null : d; }
export function timeStr(v) { var d = dateOf(v); return d ? fmtTime.format(d).toUpperCase() : "–"; }
export function ago(v) {
  var d = dateOf(v); if (!d) return "";
  var s = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  return Math.round(s / 86400) + " d ago";
}
export function dur(s) { s = num(s); if (s == null) return ""; return s >= 60 ? Math.floor(s / 60) + " min " + (s % 60) + " s" : s + " s"; }
export function secs(ms) { ms = num(ms); return ms == null ? "–" : (ms / 1000).toFixed(1) + " s"; }
