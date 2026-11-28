// Constants, and the little bit of browser storage the page uses.
// Storage can throw (private windows), so every access is wrapped; the page works without it.

export const DEFAULT_URL = "http://localhost:5678/webhook/dashboard-data";
export const TZ = "Asia/Kolkata";
export const REFRESH_MS = 30000;
export const FETCH_TIMEOUT_MS = 15000;

// One entry per outcome. `slot` is the fixed categorical colour (entity colour, never rank).
export const OUTCOMES = {
  booked:       { label: "Booked an appointment", short: "Booked",       color: "var(--s1)" },
  faq:          { label: "Answered a question",   short: "Question",     color: "var(--s2)" },
  availability: { label: "Checked availability",  short: "Availability", color: "var(--s3)" },
  callback:     { label: "Requested a callback",  short: "Callback",     color: "var(--s4)" },
  cancelled:    { label: "Cancelled a booking",   short: "Cancelled",    color: "var(--s5)" },
  other:        { label: "Other",                 short: "Other",        color: "var(--s6)" },
  dropped:      { label: "Hung up early",         short: "Dropped",      color: "var(--muted)" },
  emergency:    { label: "Emergency flagged",     short: "Emergency",    color: "var(--crit)" }
};

// ---- storage may throw in private windows; the page must work without it ----
export function load(k) { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } }
export function save(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } }
export function drop(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } }
