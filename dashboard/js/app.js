// Starts the dashboard: theme, connection settings, the refresh loop and the event wiring.
import { initActions, askCancel, askUnblock, markCallbackDone, openAnswer } from "./actions.js";
import { DEFAULT_URL, FETCH_TIMEOUT_MS, REFRESH_MS, drop, load, save } from "./config.js";
import { demoData } from "./demo.js";
import { render, renderWaiting, setHandlers } from "./render.js";
import { state } from "./state.js";
import { hideTip } from "./tooltip.js";
import { banner, closeDlg, openDlg, setStatus } from "./ui.js";
import { $, icon, clear } from "./util.js";

// ---- theme: system -> light -> dark ----
var THEMES = ["system", "light", "dark"];
var THEME_ICON = { system: "monitor", light: "sun", dark: "moon" };
var THEME_NAME = { system: "match system", light: "light", dark: "dark" };
function applyTheme(t) {
  var root = document.documentElement;
  if (t === "light" || t === "dark") root.setAttribute("data-theme", t); else root.removeAttribute("data-theme");
  var b = $("theme"); clear(b); b.appendChild(icon(THEME_ICON[t]));
  var label = "Theme: " + THEME_NAME[t] + ". Click to change.";
  b.setAttribute("aria-label", label); b.title = label;
}
var theme = load("dash.theme"); if (THEMES.indexOf(theme) < 0) theme = "system";
applyTheme(theme);
$("theme").addEventListener("click", function () {
  theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  save("dash.theme", theme); applyTheme(theme);
});

// ---- header controls ----
$("logo").appendChild(icon("plus"));
$("refresh").appendChild(icon("refresh"));
$("settings").appendChild(icon("sliders"));

// ---- data loading ----
state.demo = /(^|[?&])demo(=1|=true|&|$)/.test(location.search);
var inFlight = false, timer = null;

function openSettings() {
  $("url").value = load("dash.url") || DEFAULT_URL;
  $("key").value = ""; $("key").type = "password"; $("showkey").textContent = "Show"; $("showkey").setAttribute("aria-pressed", "false");
  $("forget-row").hidden = !load("dash.key");
  var dlg = $("dlg");
  if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
}
function closeSettings() { var dlg = $("dlg"); if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open"); }

function startDemo() {
  state.demo = true; closeSettings();
  setStatus("demo", "Sample data");
  banner("info", "You are looking at sample data. Nothing here is real.", [{ label: "Connect to my clinic", primary: true, run: function () { state.demo = false; try { history.replaceState(null, "", location.pathname); } catch (e) { /* ignore */ } load("dash.key") ? fetchData() : openSettings(); } }]);
  render(demoData());
}

function fetchData() {
  if (state.demo) { startDemo(); return; }
  var url = load("dash.url"), key = load("dash.key");
  if (!url || !key) { setStatus("idle", "Not connected"); banner("info", "Connect the dashboard to your clinic to see live data.", [{ label: "Connect", primary: true, run: openSettings }, { label: "See sample data", run: startDemo }]); openSettings(); return; }
  if (inFlight) return;
  inFlight = true;
  $("main").classList.add("loading"); $("refresh").classList.add("spin");
  var ctrl = typeof AbortController === "function" ? new AbortController() : null;
  var to = setTimeout(function () { if (ctrl) ctrl.abort(); }, FETCH_TIMEOUT_MS);
  fetch(url, { headers: { "Authorization": "Bearer " + key }, signal: ctrl ? ctrl.signal : undefined })
    .then(function (r) {
      if (r.status === 401 || r.status === 403) { var e = new Error("auth"); e.kind = "auth"; throw e; }
      if (!r.ok) { var e2 = new Error("http " + r.status); e2.kind = "http"; throw e2; }
      return r.json();
    })
    .then(function (d) { banner("", ""); setStatus("live", "Live"); render(d); })
    .catch(function (e) {
      if (e && e.kind === "auth") {
        setStatus("error", "Key rejected");
        banner("error", "The access key was not accepted, so no data can be shown.", [{ label: "Update key", primary: true, run: openSettings }]);
      } else if (e && e.kind === "http") {
        setStatus("error", "Server error");
        banner("error", "The clinic server answered with an error (" + String(e.message).replace("http ", "") + ")." + (state.hasData ? " Showing the last data received." : ""), [{ label: "Try again", run: fetchData }]);
      } else {
        setStatus("error", "Offline");
        banner("error", "Can't reach the clinic server at " + url + ". Check that n8n is running." + (state.hasData ? " Showing the last data received." : ""), [{ label: "Try again", primary: true, run: fetchData }, { label: "Settings", run: openSettings }]);
      }
    })
    .then(function () { clearTimeout(to); inFlight = false; $("main").classList.remove("loading"); $("refresh").classList.remove("spin"); });
}

function schedule() {
  if (timer) clearInterval(timer);
  timer = setInterval(function () { if (!document.hidden && !state.demo) fetchData(); }, REFRESH_MS);
}

// ---- wiring ----
$("refresh").addEventListener("click", fetchData);
$("settings").addEventListener("click", openSettings);
$("cancel").addEventListener("click", closeSettings);
$("demo").addEventListener("click", startDemo);
$("showkey").addEventListener("click", function () {
  var k = $("key"), show = k.type === "password";
  k.type = show ? "text" : "password"; this.textContent = show ? "Hide" : "Show"; this.setAttribute("aria-pressed", String(show));
});
$("forget").addEventListener("click", function () { drop("dash.key"); closeSettings(); setStatus("idle", "Not connected"); banner("info", "The saved key was removed from this browser.", [{ label: "Connect", primary: true, run: openSettings }]); });
$("form").addEventListener("submit", function () {
  state.demo = false;
  save("dash.url", $("url").value.trim()); save("dash.key", $("key").value.trim());
  setTimeout(fetchData, 0);
});
Array.prototype.forEach.call(document.querySelectorAll("[data-close]"), function (b) { b.addEventListener("click", function () { closeDlg(b.getAttribute("data-close")); }); });
document.addEventListener("visibilitychange", function () { if (!document.hidden && !state.demo) fetchData(); });
window.addEventListener("scroll", hideTip, { passive: true });

setHandlers({ askCancel, askUnblock, markCallbackDone, openAnswer });
initActions({ openSettings, refresh: fetchData });
renderWaiting();
schedule();
fetchData();
