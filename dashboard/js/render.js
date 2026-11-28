// Draws each card from a snapshot. Every field is treated as optional and untrusted.
import { renderDaily } from "./charts.js";
import { OUTCOMES } from "./config.js";
import { emptyState, section } from "./parts.js";
import { state } from "./state.js";
import { $, ago, arr, clear, cnt, dateOf, dur, el, fmtDM, fmtDayLong, fmtStamp, fmtWeekday, icon, nf, num, secs, timeStr, txt } from "./util.js";

// Action handlers are supplied by the app, so this module never imports the actions module.
const handlers = { askCancel() {}, askUnblock() {}, markCallbackDone() {}, openAnswer() {} };
export function setHandlers(h) { Object.assign(handlers, h); }

// ---- KPI tiles ----
export function renderKpis(host, d) {
  clear(host);
  var s = d.stats || {};
  var emerg = cnt(s.emergencies);
  var tiles = [
    { icon: "phone", label: "Calls", value: nf.format(cnt(s.calls)), sub: "answered by the assistant" },
    { icon: "cal", label: "Bookings", value: nf.format(cnt(s.bookings)), sub: nf.format(cnt(s.cancellations)) + " cancelled" },
    { icon: "clock", label: "Median reply time", value: secs(s.median_p50_ms), sub: num(s.p95_ms) == null ? "time to start answering" : "slow replies " + secs(s.p95_ms) },
    { icon: "timer", label: "Average call", value: num(s.avg_duration_s) == null ? "–" : dur(s.avg_duration_s), sub: "per conversation" },
    { icon: "bell", label: "Open callbacks", value: nf.format(cnt(s.open_callbacks)), sub: "waiting for the clinic" },
    { icon: "alert", label: "Emergencies", value: nf.format(emerg), sub: emerg ? "told to call 112" : "none flagged", alert: emerg > 0 }
  ];
  tiles.forEach(function (t) {
    var card = el("div", { "class": "card tile" + (t.alert ? " alert" : "") }, [
      el("div", { "class": "glyph" }, [icon(t.icon)]),
      el("div", {}, [el("div", { "class": "lbl", text: t.label }), el("div", { "class": "val", text: t.value }), el("div", { "class": "sub", text: t.sub })])
    ]);
    host.appendChild(card);
  });
}

// ---- outcomes: ranked horizontal bars ----
export function renderOutcomes(host, d) {
  clear(host);
  var o = (d.stats && d.stats.outcomes) || {};
  var rows = Object.keys(o).map(function (k) { return { key: k, n: cnt(o[k]) }; }).filter(function (r) { return r.n > 0; });
  var total = rows.reduce(function (s, r) { return s + r.n; }, 0);
  $("outcomes-total").textContent = total ? nf.format(total) + (total === 1 ? " call" : " calls") : "";
  if (!total) { host.appendChild(emptyState("phone", "No calls in the last 7 days", "Outcomes appear here after the first conversation.")); return; }
  rows.sort(function (a, b) { return b.n - a.n; });
  var wrap = el("div", { "class": "rank" });
  var top = rows[0].n;
  rows.forEach(function (r) {
    var meta = OUTCOMES[r.key] || OUTCOMES.other;
    var dot = el("span", { "class": "dot" }); dot.style.background = meta.color;
    var name = el("div", { "class": "rank-name" }, [dot, el("b", { text: meta.label })]);
    var bar = el("i"); bar.style.width = (r.n / top * 100) + "%"; bar.style.background = meta.color;
    var track = el("div", { "class": "track" }, [bar]);
    var pct = Math.round(r.n / total * 100);
    var val = el("div", { "class": "rank-val" }, [document.createTextNode(nf.format(r.n) + " "), el("small", { text: pct + "%" })]);
    var row = el("div", { "class": "rank-row" }, [name, track, val]);
    row.setAttribute("role", "listitem");
    wrap.appendChild(row);
  });
  wrap.setAttribute("role", "list");
  host.appendChild(wrap);
}

// ---- appointments ----
function apptRow(a, opts) {
  var when = dateOf(a.starts_at);
  var past = opts.today && when && when.getTime() < Date.now() - 15 * 60000;
  var row = el("div", { "class": "appt" + (past ? " past" : "") + (opts.next ? " next" : "") });
  var t = el("div", { "class": "t", text: timeStr(a.starts_at) });
  var who = el("div", { "class": "who" }, [
    el("div", { text: txt(a.patient, "Unnamed patient") }),
    el("div", { "class": "sm", text: txt(a.phone, "no number") })
  ]);
  if (opts.next) who.firstChild.appendChild(el("span", { "class": "tag", text: "Up next" }));
  row.appendChild(t); row.appendChild(who); row.appendChild(el("div", { "class": "doc", text: txt(a.doctor) }));
  var act = el("div", { "class": "act" });
  if (a.id != null) {
    var cancelBtn = el("button", { "class": "btn sm danger", type: "button", text: "Cancel", "aria-label": "Cancel the appointment for " + txt(a.patient, "this patient") });
    cancelBtn.addEventListener("click", function () { handlers.askCancel(a); });
    act.appendChild(cancelBtn);
  }
  row.appendChild(act);
  return row;
}
export function renderToday(host, d) {
  clear(host);
  var rows = arr(d.today);
  $("today-count").textContent = rows.length ? nf.format(rows.length) + (rows.length === 1 ? " booked" : " booked") : "";
  if (!rows.length) { host.appendChild(emptyState("cal", "Nothing booked for today", "New bookings show up here as soon as they are made.")); return; }
  var nextIdx = -1;
  for (var i = 0; i < rows.length; i++) { var w = dateOf(rows[i].starts_at); if (w && w.getTime() >= Date.now() - 15 * 60000) { nextIdx = i; break; } }
  rows.forEach(function (a, idx) { host.appendChild(apptRow(a || {}, { today: true, next: idx === nextIdx })); });
}
export function renderUpcoming(host, d) {
  clear(host);
  var rows = arr(d.upcoming);
  if (!rows.length) { host.appendChild(emptyState("cal", "Nothing booked for the next week")); return; }
  var last = "";
  rows.forEach(function (a) {
    a = a || {};
    var w = dateOf(a.starts_at);
    var day = w ? fmtDayLong.format(w) : "Date unknown";
    if (day !== last) { host.appendChild(el("div", { "class": "dayhead", text: day })); last = day; }
    host.appendChild(apptRow(a, { today: false, next: false }));
  });
}

// ---- callbacks ----
export function renderCallbacks(host, d) {
  clear(host);
  var rows = arr(d.callbacks);
  $("cb-count").textContent = rows.length ? nf.format(rows.length) + " open" : "";
  if (!rows.length) { host.appendChild(emptyState("bell", "No open callback requests", "When the assistant can't help, the request lands here.")); return; }
  rows.forEach(function (c) {
    c = c || {};
    var body = el("div", { "class": "body" }, [
      el("div", { text: txt(c.name, "Unknown caller") + (txt(c.phone) ? " · " + c.phone : "") }),
      el("div", { "class": "why", text: txt(c.reason, "No reason given") })
    ]);
    var right = el("div", { "class": "act" }, [el("div", { "class": "when", text: ago(c.created_at) })]);
    if (c.id != null) {
      var doneBtn = el("button", { "class": "btn sm", type: "button", text: "Mark done", "aria-label": "Mark the callback for " + txt(c.name, "this caller") + " as done" });
      doneBtn.addEventListener("click", function () { handlers.markCallbackDone(c, doneBtn); });
      right.appendChild(doneBtn);
    }
    host.appendChild(el("div", { "class": "cb" }, [el("div", { "class": "glyph" }, [icon("bell")]), body, right]));
  });
}

// ---- unanswered questions ----
export function renderUnanswered(host, d) {
  clear(host);
  var rows = arr(d.unanswered);
  var total = num(d.stats && d.stats.open_unanswered);
  $("un-count").textContent = (total != null ? total : rows.length) ? nf.format(total != null ? total : rows.length) + " open" : "";
  if (!rows.length) { host.appendChild(emptyState("help", "Nothing is waiting", "When a caller asks something the documents don't cover, it is listed here.")); return; }
  host.appendChild(el("p", { "class": "note", text: "Add the answers to your documents and the assistant will be able to answer next time." }));
  rows.forEach(function (u) {
    var n = cnt(u.times_asked) || 1;
    var body = el("div", { "class": "body" }, [
      el("div", { "class": "q", text: txt(u.question, "Unknown question") }),
      el("div", { "class": "meta", text: "Last asked " + (ago(u.last_asked_at) || "recently") })
    ]);
    var right = el("div", { "class": "act" }, [el("div", { "class": "times", text: n + (n === 1 ? " time" : " times") })]);
    if (u.id != null) {
      var ansBtn = el("button", { "class": "btn sm", type: "button", text: "Answer", "aria-label": "Answer the question: " + txt(u.question, "this question") });
      ansBtn.addEventListener("click", function () { handlers.openAnswer(u); });
      right.appendChild(ansBtn);
    }
    host.appendChild(el("div", { "class": "uq" }, [el("div", { "class": "glyph" }, [icon("help")]), body, right]));
  });
}

// ---- calls: expandable, transcript shown as a conversation ----
function outcomeChip(outcome) {
  var meta = OUTCOMES[outcome] || OUTCOMES.other;
  var chip = el("span", { "class": "chip" + (outcome === "emergency" ? " crit" : "") });
  if (outcome === "emergency") chip.appendChild(icon("alert"));
  else { var dot = el("span", { "class": "dot" }); dot.style.background = meta.color; chip.appendChild(dot); }
  chip.appendChild(document.createTextNode(meta.short));
  return chip;
}
function conversation(transcript) {
  var box = el("div", { "class": "convo" });
  var text = txt(transcript);
  if (!text) { box.appendChild(el("div", { "class": "msg plain", text: "No transcript was recorded for this call." })); return box; }
  text.split("\n").forEach(function (line) {
    if (!line.trim()) return;
    var m = /^(Caller|Receptionist)([^:]*):\s*([\s\S]*)$/.exec(line);
    if (!m) { box.appendChild(el("div", { "class": "msg plain", text: line })); return; }
    var isBot = m[1] === "Receptionist";
    var who = isBot ? "Assistant" : (m[2].trim() ? "Caller (flagged)" : "Caller");
    box.appendChild(el("div", { "class": "msg " + (isBot ? "bot" : "caller") }, [el("small", { text: who }), document.createTextNode(m[3])]));
  });
  return box;
}
export function renderCalls(host, d) {
  clear(host);
  var rows = arr(d.calls);
  if (!rows.length) { host.appendChild(emptyState("phone", "No calls yet", "They appear here as soon as someone talks to the assistant.")); return; }
  rows.forEach(function (c) {
    c = c || {};
    var meta = [];
    if (num(c.duration_s) != null) meta.push(dur(c.duration_s));
    if (num(c.latency_ms_p50) != null) meta.push("replied in " + secs(c.latency_ms_p50));
    var when = el("div", { "class": "when", text: ago(c.started_at) }); when.title = dateOf(c.started_at) ? fmtStamp.format(dateOf(c.started_at)) : "";
    when.appendChild(icon("chev", "chev"));
    var summary = el("summary", {}, [
      el("div", { "class": "chipwrap" }, [outcomeChip(c.outcome)]),
      el("div", {}, [el("div", { "class": "sum", text: txt(c.summary, "No summary available.") }), el("div", { "class": "meta", text: meta.join(" · ") })]),
      when
    ]);
    host.appendChild(el("details", { "class": "call" }, [summary, conversation(c.transcript)]));
  });
}

// ---- blocked time ----
export function renderBlocks(host, d) {
  clear(host);
  var rows = arr(d.blocks);
  $("blk-count").textContent = rows.length ? nf.format(rows.length) + " active" : "";
  if (!rows.length) { host.appendChild(emptyState("cal", "No time is blocked", "Use Block time off for leave, holidays or meetings.")); return; }
  rows.forEach(function (b) {
    var from = dateOf(b.starts_at), to = dateOf(b.ends_at);
    var sameDay = from && to && fmtDM.format(from) === fmtDM.format(to);
    var when = from && to
      ? (sameDay ? fmtWeekday.format(from) + " " + fmtDM.format(from) + ", " + timeStr(b.starts_at) + " to " + timeStr(b.ends_at)
                 : fmtWeekday.format(from) + " " + fmtDM.format(from) + " " + timeStr(b.starts_at) + " to " + fmtWeekday.format(to) + " " + fmtDM.format(to) + " " + timeStr(b.ends_at))
      : "Time unknown";
    var left = el("div", {}, [
      el("div", { "class": "t", text: txt(b.doctor, "Doctor") + (txt(b.reason) ? " · " + b.reason : "") }),
      el("div", { "class": "s", text: when })
    ]);
    var row = el("div", { "class": "blk" }, [left]);
    if (b.id != null) {
      var rm = el("button", { "class": "btn sm", type: "button", text: "Remove", "aria-label": "Remove this blocked time" });
      rm.addEventListener("click", function () { handlers.askUnblock(b); });
      row.appendChild(rm);
    }
    host.appendChild(row);
  });
}

// ---- first paint: placeholders until data arrives, so no card is an empty shell ----
export function renderWaiting() {
  var k = $("kpis"); clear(k);
  ["Calls", "Bookings", "Median reply time", "Average call", "Open callbacks", "Emergencies"].forEach(function (l, i) {
    var g = ["phone", "cal", "clock", "timer", "bell", "alert"][i];
    k.appendChild(el("div", { "class": "card tile" }, [el("div", { "class": "glyph" }, [icon(g)]),
      el("div", {}, [el("div", { "class": "lbl", text: l }), el("div", { "class": "val", text: "–" }), el("div", { "class": "sub", text: "waiting for data" })])]));
  });
  ["daily", "outcomes", "today", "upcoming", "callbacks", "unanswered", "blocks", "calls"].forEach(function (id) {
    var h = $(id); clear(h); h.appendChild(emptyState("clock", "Waiting for data"));
  });
}

// ---- render everything, section by section ----
export function render(d) {
  state.hasData = true;
  d = d && typeof d === "object" ? d : {};
  state.lastData = d;
  $("clinic").textContent = txt(d.clinic, "Clinic dashboard");
  document.title = txt(d.clinic, "Clinic") + " · Dashboard";
  $("updated").textContent = "Updated " + timeStr(new Date().toISOString());
  section("kpis", renderKpis, d);
  section("daily", renderDaily, d);
  section("outcomes", renderOutcomes, d);
  section("today", renderToday, d);
  section("upcoming", renderUpcoming, d);
  section("callbacks", renderCallbacks, d);
  section("unanswered", renderUnanswered, d);
  section("blocks", renderBlocks, d);
  section("calls", renderCalls, d);
}
