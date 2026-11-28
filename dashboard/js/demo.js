// Built-in sample data, relative to now and clearly synthetic. Shown with ?demo=1.
import { TZ } from "./config.js";

// ---- built-in sample data, relative to now, clearly synthetic ----
export function demoData() {
  var now = Date.now(), MIN = 60000, H = 3600000, D = 86400000;
  function iso(offsetMs) { return new Date(now + offsetMs).toISOString(); }
  function at(dayOffset, h, m) {
    var base = new Date(now + dayOffset * D);
    var parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(base);
    return new Date(parts + "T" + String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":00+05:30").toISOString();
  }
  function ymd(dayOffset) { return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(now + dayOffset * D)); }
  var calls = [
    { id: 10, started_at: iso(-25 * MIN), duration_s: 74, outcome: "booked", latency_ms_p50: 960, latency_ms_p95: 1210, summary: "Caller booked a general physician visit for tomorrow morning.", transcript: "Receptionist: Hello, this is Sunrise Family Clinic. The call may be recorded. How can I help?\nCaller: I want to see Dr. Rao tomorrow morning.\nReceptionist: One moment. I have 9:40, 10:00 or 10:20.\nCaller: 9:40 please, for Imran Sheikh.\nReceptionist: Booked Dr. Meera Rao tomorrow at 9:40 AM for Imran Sheikh." },
    { id: 9, started_at: iso(-3 * H), duration_s: 41, outcome: "faq", latency_ms_p50: 1010, latency_ms_p95: 1330, summary: "Caller asked the price of a root canal and was told 6,000 to 9,000 rupees.", transcript: "Receptionist: Hello, this is Sunrise Family Clinic. How can I help?\nCaller: Do you do root canals and how much is it?\nReceptionist: Yes, Dr. Shetty does root canals. It costs between six and nine thousand rupees, usually over two visits." },
    { id: 8, started_at: iso(-7 * H), duration_s: 58, outcome: "booked", latency_ms_p50: 930, latency_ms_p95: 1180, summary: "Caller booked a dental consultation for this afternoon.", transcript: "Caller: Is the dentist free this afternoon?\nReceptionist: I have 5:00 PM with Dr. Shetty.\nCaller: Book it for Sneha Kulkarni.\nReceptionist: Done, today at 5:00 PM." },
    { id: 7, started_at: iso(-1 * D - 2 * H), duration_s: 33, outcome: "cancelled", latency_ms_p50: 890, latency_ms_p95: 1100, summary: "Caller cancelled tomorrow's appointment.", transcript: "Caller: I need to cancel my appointment.\nReceptionist: Which number was it booked with?\nCaller: 9000000111.\nReceptionist: Your appointment is cancelled." },
    { id: 6, started_at: iso(-1 * D - 5 * H), duration_s: 29, outcome: "callback", latency_ms_p50: 1040, latency_ms_p95: 1290, summary: "Caller asked about test reports; a callback was requested.", transcript: "Caller: Can someone explain my blood test reports?\nReceptionist: I can't advise on that, but I can ask the clinic to call you back.\nCaller: Yes please." },
    { id: 5, started_at: iso(-2 * D - 1 * H), duration_s: 18, outcome: "emergency", latency_ms_p50: 780, latency_ms_p95: 910, summary: "Caller described chest pain and was told to call 112 immediately.", transcript: "Caller (emergency phrase, not sent to the assistant): My father has severe chest pain.\nReceptionist: This sounds like an emergency. Please call one one two right now, or go to the nearest emergency room." },
    { id: 4, started_at: iso(-2 * D - 6 * H), duration_s: 47, outcome: "faq", latency_ms_p50: 940, latency_ms_p95: 1240, summary: "Caller asked about opening hours and parking.", transcript: "Caller: What time do you open on Saturday and is there parking?\nReceptionist: Saturday we are open nine to one, and there is free two-wheeler parking." },
    { id: 3, started_at: iso(-3 * D - 3 * H), duration_s: 12, outcome: "dropped", latency_ms_p50: 1120, latency_ms_p95: 1120, summary: "Caller hung up before saying what they needed.", transcript: "Receptionist: Hello, this is Sunrise Family Clinic. How can I help?" },
    { id: 2, started_at: iso(-4 * D - 4 * H), duration_s: 66, outcome: "booked", latency_ms_p50: 990, latency_ms_p95: 1260, summary: "Caller booked Dr. Rao for next week.", transcript: "Caller: Dr. Rao on Monday morning please.\nReceptionist: I have 9:00 or 9:20.\nCaller: 9:00 for Arjun Pillai.\nReceptionist: Booked." },
    { id: 1, started_at: iso(-5 * D - 2 * H), duration_s: 38, outcome: "availability", latency_ms_p50: 900, latency_ms_p95: 1150, summary: "Caller checked Saturday availability but did not book.", transcript: "Caller: Is Dr. Shetty free on Saturday?\nReceptionist: Saturday morning has 10:00 and 10:30 open.\nCaller: I'll call back, thanks." }
  ];
  var outcomes = {}; calls.forEach(function (c) { outcomes[c.outcome] = (outcomes[c.outcome] || 0) + 1; });
  var daily = [];
  for (var i = -6; i <= 0; i++) {
    var key = ymd(i), n = calls.filter(function (c) { return ymd(Math.round((new Date(c.started_at).getTime() - now) / D)) === key; }).length;
    daily.push({ day: key, calls: n, bookings: Math.max(0, n - 1) });
  }
  var sample = [["Ananya Iyer", 1, 0, 9, 20], ["Rohan Gowda", 1, 0, 10, 0], ["Priya Nair", 2, 0, 11, 30], ["Karthik Reddy", 1, 0, 16, 40], ["Sneha Kulkarni", 2, 0, 17, 0], ["Imran Sheikh", 1, 1, 9, 40], ["Lakshmi Bhat", 2, 1, 10, 30], ["Vikram Hegde", 1, 2, 12, 20], ["Meena Joshi", 2, 3, 15, 0], ["Arjun Pillai", 1, 4, 9, 0]];
  var docs = { 1: "Dr. Meera Rao", 2: "Dr. Arjun Shetty" };
  var appts = sample.map(function (s, i) { return { id: 100 + i, patient: s[0], phone: "90000001" + String(i + 1).padStart(2, "0"), doctor: docs[s[1]], dayOffset: s[2], starts_at: at(s[2], s[3], s[4]), source: "demo" }; });
  return {
    clinic: "Sunrise Family Clinic", generated_at: iso(0),
    today: appts.filter(function (a) { return a.dayOffset === 0; }),
    upcoming: appts.filter(function (a) { return a.dayOffset > 0; }),
    callbacks: [
      { id: 2, name: "Suresh Kamath", phone: "9000000122", reason: "Asked about a procedure not listed in the documents", created_at: iso(-4 * H) },
      { id: 1, name: "Kavya Rao", phone: "9000000121", reason: "Wants to discuss test reports with the doctor", created_at: iso(-1 * D - 5 * H) }
    ],
    unanswered: [
      { id: 3, question: "Do you offer teeth whitening?", times_asked: 4, last_asked_at: iso(-2 * H) },
      { id: 2, question: "Is there a pharmacy inside the clinic?", times_asked: 2, last_asked_at: iso(-1 * D) },
      { id: 1, question: "Do you accept Ayushman Bharat cards?", times_asked: 1, last_asked_at: iso(-3 * D) }
    ],
    doctors: [
      { id: 1, name: "Dr. Meera Rao", specialty: "General Physician", slot_minutes: 20 },
      { id: 2, name: "Dr. Arjun Shetty", specialty: "Dentist", slot_minutes: 30 }
    ],
    blocks: [
      { id: 1, doctor_id: 2, doctor: "Dr. Arjun Shetty", reason: "Dental conference", starts_at: at(5, 10, 0), ends_at: at(6, 18, 0) },
      { id: 2, doctor_id: 1, doctor: "Dr. Meera Rao", reason: "Half-day leave", starts_at: at(3, 14, 0), ends_at: at(3, 19, 0) }
    ],
    calls: calls, daily: daily,
    stats: { days: 7, calls: calls.length, emergencies: 1, avg_duration_s: 42, median_p50_ms: 950, p95_ms: 1260, outcomes: outcomes, bookings: 11, cancellations: 1, open_callbacks: 2, open_unanswered: 3 }
  };
}
