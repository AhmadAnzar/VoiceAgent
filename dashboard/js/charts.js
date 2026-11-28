// The calls-per-day column chart: hover and keyboard tooltips, and a table view.
import { niceTicks } from "./scale.js";
import { hideTip, showTip } from "./tooltip.js";
import { $, arr, clear, cnt, dateOf, el, fmtDM, fmtWeekday, nf, txt } from "./util.js";
import { emptyState } from "./parts.js";

export function renderDaily(host, d) {
  clear(host);
  var days = arr(d.daily).map(function (x) {
    return { day: txt(x && x.day), calls: cnt(x && x.calls), bookings: cnt(x && x.bookings) };
  }).filter(function (x) { return x.day; });
  var total = days.reduce(function (s, x) { return s + x.calls; }, 0);
  $("daily-total").textContent = nf.format(total) + (total === 1 ? " call" : " calls");
  if (!days.length) { host.appendChild(emptyState("inbox", "No data for this week yet")); return; }

  var max = Math.max.apply(null, days.map(function (x) { return x.calls; }).concat([1]));
  var t = niceTicks(max);

  var y = el("div", { "class": "yaxis", "aria-hidden": "true" });
  var plot = el("div", { "class": "plot" });
  t.ticks.forEach(function (v) {
    var pos = (v / t.top) * 100;
    var lab = el("span", { text: nf.format(v) }); lab.style.bottom = pos + "%"; y.appendChild(lab);
    if (v > 0) { var g = el("div", { "class": "gl" }); g.style.bottom = pos + "%"; plot.appendChild(g); }
  });

  var cols = el("div", { "class": "cols" });
  var x = el("div", { "class": "xaxis", "aria-hidden": "true" });
  var todayIso = txt(days[days.length - 1].day);
  days.forEach(function (it, i) {
    var date = dateOf(it.day + "T12:00:00+05:30");
    var weekday = date ? fmtWeekday.format(date) : it.day;
    var full = date ? fmtWeekday.format(date) + " " + fmtDM.format(date) : it.day;
    var isToday = it.day === todayIso;
    var phrase = nf.format(it.calls) + (it.calls === 1 ? " call" : " calls") + ", " + nf.format(it.bookings) + (it.bookings === 1 ? " booking" : " bookings");
    var col = el("button", { "class": "col", type: "button", "aria-label": full + ": " + phrase });
    var bar = el("div", { "class": "bar" }); bar.style.height = (it.calls / t.top * 100) + "%";
    col.appendChild(bar);
    // label only the tallest bar and today, never every bar
    if (it.calls > 0 && (it.calls === max || isToday)) {
      var cap = el("div", { "class": "cap", text: nf.format(it.calls) });
      cap.style.bottom = "calc(" + (it.calls / t.top * 100) + "% + 4px)"; col.appendChild(cap);
    }
    col.addEventListener("pointerenter", function () { showTip(col, nf.format(it.calls) + (it.calls === 1 ? " call" : " calls"), full + " · " + nf.format(it.bookings) + (it.bookings === 1 ? " booking" : " bookings"), "var(--accent)"); });
    col.addEventListener("pointerleave", hideTip);
    col.addEventListener("focus", function () { showTip(col, nf.format(it.calls) + (it.calls === 1 ? " call" : " calls"), full + " · " + nf.format(it.bookings) + (it.bookings === 1 ? " booking" : " bookings"), "var(--accent)"); });
    col.addEventListener("blur", hideTip);
    cols.appendChild(col);
    x.appendChild(el("span", { "class": isToday ? "today" : "", text: isToday ? "Today" : weekday }));
    void i;
  });
  plot.appendChild(cols);
  if (total === 0) plot.appendChild(el("div", { "class": "zero", text: "No calls yet this week" }));
  host.appendChild(el("div", { "class": "chart" }, [y, plot, x]));

  // table view: every value reachable without hovering
  var tbl = el("table", { "class": "plain" });
  tbl.appendChild(el("thead", {}, [el("tr", {}, [el("th", { text: "Day" }), el("th", { text: "Calls" }), el("th", { text: "Bookings" })])]));
  var tb = el("tbody");
  days.forEach(function (it) {
    var date = dateOf(it.day + "T12:00:00+05:30");
    tb.appendChild(el("tr", {}, [el("td", { text: date ? fmtWeekday.format(date) + " " + fmtDM.format(date) : it.day }), el("td", { text: nf.format(it.calls) }), el("td", { text: nf.format(it.bookings) })]));
  });
  tbl.appendChild(tb);
  host.appendChild(el("details", { "class": "table-view" }, [el("summary", { text: "View as table" }), tbl]));
}
