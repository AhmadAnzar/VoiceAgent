// Small pure helpers for the call page. No DOM access here, so they can be tested with node --test.

/** Seconds as m:ss, for the call timer. Bad input shows 0:00. */
export function formatDuration(seconds) {
  const s = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** What to tell the caller when the bot's server refused the call. */
export function describeHttpError(status) {
  if (status === 401 || status === 403) {
    return { title: "This assistant is private", detail: "Open the link you were given, then try again." };
  }
  if (status === 429) {
    return { title: "The assistant is busy for today", detail: "It has reached today's call limit. Please try again tomorrow, or call the clinic." };
  }
  if (status >= 500) {
    return { title: "The assistant had a problem", detail: "Please try again in a moment." };
  }
  return { title: "The call could not start", detail: "Please try again, or call the clinic." };
}

/** What to tell the caller when the browser would not give us the microphone. */
export function describeMicError(err) {
  const name = err && err.name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return {
      title: "Microphone is blocked",
      detail: "Allow the microphone for this page in your browser's address bar, then press Start call again.",
    };
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return { title: "No microphone found", detail: "Plug in or enable a microphone, then try again." };
  }
  if (name === "NotReadableError") {
    return { title: "The microphone is in use", detail: "Close other apps that are using it, then try again." };
  }
  return { title: "The microphone did not start", detail: "Check your microphone and try again." };
}

/** Loudness from 0 to 1 for a block of 8-bit audio samples (128 is silence), for the orb. */
export function rmsLevel(samples) {
  if (!samples || !samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) {
    const v = (samples[i] - 128) / 128;
    sum += v * v;
  }
  // Speech is quiet next to full scale, so scale it up to use the orb's range.
  return Math.min(1, Math.sqrt(sum / samples.length) * 3.2);
}
