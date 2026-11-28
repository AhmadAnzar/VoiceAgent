// What the owner can do from the dashboard: book, cancel, block time off, mark callbacks done and
// answer questions. Every action calls the clinic API, shows the outcome in a toast or inside the
// dialog, and keeps the dialog open on an error so nothing typed is lost.
import { getJson, post } from "./api.js";
import { TZ, load } from "./config.js";
import { state } from "./state.js";
import { busy, closeDlg, openDlg, showErr, toast } from "./ui.js";
import { $, arr, clear, el, timeStr, txt } from "./util.js";

// Supplied by the app (opening Settings, refreshing the data) to avoid a circular import.
const deps = { openSettings() {}, refresh() {} };

// ---- owner actions ----
function needLive() {
  if (state.demo) { toast("This is sample data, so actions are switched off.", false); return false; }
  if (!load("dash.url") || !load("dash.key")) { deps.openSettings(); return false; }
  return true;
}
function ymdIst(offsetDays) { return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(Date.now() + offsetDays * 86400000)); }
function toIst(localValue) { return localValue ? localValue + ":00+05:30" : ""; }
function fillDoctors(select) {
  clear(select);
  arr(state.lastData && state.lastData.doctors).forEach(function (d) { select.appendChild(el("option", { value: String(d.id), text: txt(d.name, "Doctor") + (txt(d.specialty) ? " (" + d.specialty + ")" : "") })); });
  return select.options.length > 0;
}
function doctorName(id) { var f = arr(state.lastData && state.lastData.doctors).filter(function (d) { return String(d.id) === String(id); })[0]; return f ? txt(f.name, "the doctor") : "the doctor"; }

// book
var slotToken = 0;
function loadSlots() {
  var sel = $("book-slot"), doc = $("book-doctor").value, date = $("book-date").value, token = ++slotToken;
  clear(sel);
  if (!doc || !date) { sel.appendChild(el("option", { value: "", text: "Choose a doctor and date" })); return; }
  sel.appendChild(el("option", { value: "", text: "Loading times…" })); sel.disabled = true;
  getJson("dashboard-slots", { doctor_id: doc, date: date }).then(function (list) {
    if (token !== slotToken) return;  // a newer choice was made while this loaded
    clear(sel); sel.disabled = false;
    var slots = arr(list);
    if (!slots.length) { sel.appendChild(el("option", { value: "", text: "No free times that day" })); return; }
    sel.appendChild(el("option", { value: "", text: "Choose a time (" + slots.length + " free)" }));
    slots.forEach(function (x) { sel.appendChild(el("option", { value: txt(x.starts_at), text: txt(x.label, x.starts_at) })); });
  }).catch(function (e) {
    if (token !== slotToken) return;
    clear(sel); sel.disabled = false; sel.appendChild(el("option", { value: "", text: "Could not load times" })); showErr("book-err", e.message);
  });
}
export function openBook() {
  if (!needLive()) return;
  if (!fillDoctors($("book-doctor"))) { toast("No doctors found. Refresh and try again.", false); return; }
  $("book-date").min = ymdIst(0); $("book-date").value = ymdIst(1);
  $("book-name").value = ""; $("book-phone").value = ""; showErr("book-err", "");
  openDlg("dlg-book"); loadSlots();
}
function submitBook(ev) {
  ev.preventDefault();
  var doc = $("book-doctor").value, slot = $("book-slot").value, name = $("book-name").value.trim(), phone = $("book-phone").value.replace(/[\s-]/g, "");
  if (!slot) return showErr("book-err", "Choose a time.");
  if (name.length < 2) return showErr("book-err", "Enter the patient's name.");
  if (!/^(\+?91|0)?[6-9]\d{9}$/.test(phone)) return showErr("book-err", "Enter a 10 digit mobile number.");
  showErr("book-err", ""); var btn = $("book-submit"); busy(btn, true, "Book appointment");
  post("dashboard-book", { doctor_id: Number(doc), starts_at: slot, patient_name: name, phone: phone })
    .then(function () { closeDlg("dlg-book"); toast("Booked " + name + " with " + doctorName(doc) + "."); deps.refresh(); })
    .catch(function (e) { showErr("book-err", e.message); if (/slot_unavailable/.test(e.message)) loadSlots(); })
    .then(function () { busy(btn, false, "Book appointment"); });
}

// block time off
export function openBlock() {
  if (!needLive()) return;
  if (!fillDoctors($("block-doctor"))) { toast("No doctors found. Refresh and try again.", false); return; }
  $("block-from").value = ymdIst(1) + "T09:00"; $("block-to").value = ymdIst(1) + "T17:00"; $("block-reason").value = ""; showErr("block-err", "");
  openDlg("dlg-block");
}
function submitBlock(ev) {
  ev.preventDefault();
  var from = $("block-from").value, to = $("block-to").value;
  if (!from || !to) return showErr("block-err", "Choose both a start and an end.");
  if (to <= from) return showErr("block-err", "The end must be after the start.");
  showErr("block-err", ""); var btn = $("block-submit"); busy(btn, true, "Block this time");
  post("dashboard-block", { doctor_id: Number($("block-doctor").value), from: toIst(from), to: toIst(to), reason: $("block-reason").value.trim() })
    .then(function () { closeDlg("dlg-block"); toast("That time is now blocked."); deps.refresh(); })
    .catch(function (e) { showErr("block-err", e.message); })
    .then(function () { busy(btn, false, "Block this time"); });
}

// confirmations (cancel an appointment, remove a block)
var confirmRun = null;
function askConfirm(title, text, goLabel, run) {
  $("confirm-title").textContent = title; $("confirm-text").textContent = text; $("confirm-go").textContent = goLabel; showErr("confirm-err", "");
  confirmRun = run; openDlg("dlg-confirm");
}
function submitConfirm(ev) {
  ev.preventDefault();
  if (!confirmRun) return;
  var btn = $("confirm-go"), label = btn.textContent; busy(btn, true, label);
  confirmRun().then(function () { closeDlg("dlg-confirm"); deps.refresh(); })
    .catch(function (e) { showErr("confirm-err", e.message); })
    .then(function () { busy(btn, false, label); });
}
export function askCancel(a) {
  if (!needLive()) return;
  askConfirm("Cancel this appointment?", txt(a.patient, "The patient") + " with " + txt(a.doctor, "the doctor") + " at " + timeStr(a.starts_at) + ". The time becomes free again. The patient is not notified automatically.", "Yes, cancel it",
    function () { return post("dashboard-cancel", { appointment_id: a.id }).then(function () { toast("Appointment cancelled."); }); });
}
export function askUnblock(b) {
  if (!needLive()) return;
  askConfirm("Remove this blocked time?", "The assistant will start offering these times again.", "Yes, remove it",
    function () { return post("dashboard-unblock", { id: b.id }).then(function () { toast("Blocked time removed."); }); });
}
export function markCallbackDone(c, btn) {
  if (!needLive()) return;
  busy(btn, true);
  post("dashboard-callback-done", { id: c.id }).then(function () { toast("Marked as done."); deps.refresh(); })
    .catch(function (e) { toast(e.message, false); busy(btn, false); });
}

// answer an unanswered question
var answering = null;
export function openAnswer(u) {
  if (!needLive()) return;
  answering = u; $("answer-question").textContent = "\u201C" + txt(u.question, "Question") + "\u201D";
  $("answer-text").value = ""; showErr("answer-err", ""); openDlg("dlg-answer");
}
function sendAnswer(body, doneMessage) {
  var btn = $("answer-submit"); busy(btn, true, "Save answer");
  post("dashboard-answer", body).then(function () { closeDlg("dlg-answer"); toast(doneMessage); deps.refresh(); })
    .catch(function (e) { showErr("answer-err", e.message); })
    .then(function () { busy(btn, false, "Save answer"); });
}
function submitAnswer(ev) {
  ev.preventDefault();
  var text = $("answer-text").value.trim();
  if (text.length < 5) return showErr("answer-err", "Write an answer of at least a few words.");
  showErr("answer-err", ""); sendAnswer({ id: answering.id, answer: text }, "Saved. The assistant can answer this from now on.");
}

export function initActions({ openSettings, refresh }) {
  deps.openSettings = openSettings;
  deps.refresh = refresh;
  $("act-book").addEventListener("click", openBook);
  $("act-block").addEventListener("click", openBlock);
  $("form-book").addEventListener("submit", submitBook);
  $("form-block").addEventListener("submit", submitBlock);
  $("form-confirm").addEventListener("submit", submitConfirm);
  $("form-answer").addEventListener("submit", submitAnswer);
  $("book-doctor").addEventListener("change", loadSlots);
  $("book-date").addEventListener("change", loadSlots);
  $("answer-dismiss").addEventListener("click", function () {
    if (answering) sendAnswer({ id: answering.id, dismiss: true }, "Question dismissed.");
  });
  Array.prototype.forEach.call(document.querySelectorAll("[data-close]"), function (b) {
    b.addEventListener("click", function () { closeDlg(b.getAttribute("data-close")); });
  });
}
