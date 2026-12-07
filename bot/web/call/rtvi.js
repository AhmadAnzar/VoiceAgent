// The messages the browser and the bot swap over the WebRTC data channel (Pipecat's RTVI protocol).
// Everything here is pure: parseMessage turns a raw message into a small event the page understands.

export const LABEL = "rtvi-ai";
// The protocol version we declare. Version 2 makes the bot send bot-output with a segment id and a
// "spoken" flag, which the captions rely on.
export const PROTOCOL_VERSION = "2.0.0";

/** The first message the page sends once the data channel opens: it tells the bot we are ready. */
export function clientReady(id = "client-ready") {
  return JSON.stringify({
    label: LABEL,
    type: "client-ready",
    id,
    data: { version: PROTOCOL_VERSION, about: { library: "voiceagent-call-page", library_version: "1" } },
  });
}

/** The keep-alive text the bot's transport expects at least every 3 seconds. */
export function keepAlive(now = Date.now()) {
  return `ping ${now}`;
}

const SPOKEN_STATES = new Set(["in-progress", "completed"]);

/**
 * A raw data-channel message as a small event, or null for anything the page does not use
 * (other labels, metrics, token-by-token text, malformed input).
 *
 * Events: bot-ready, bot-speaking {on}, user-speaking {on}, user-text {text, final},
 * bot-text {text, segmentId}, thinking, error {message}.
 */
export function parseMessage(raw) {
  let m;
  try {
    m = typeof raw === "string" ? JSON.parse(raw) : raw;
  } catch {
    return null;
  }
  if (!m || typeof m !== "object" || m.label !== LABEL) return null;
  const d = m.data && typeof m.data === "object" ? m.data : {};

  switch (m.type) {
    case "bot-ready":
      return { kind: "bot-ready" };
    case "bot-started-speaking":
      return { kind: "bot-speaking", on: true };
    case "bot-stopped-speaking":
      return { kind: "bot-speaking", on: false };
    case "user-started-speaking":
      return { kind: "user-speaking", on: true };
    case "user-stopped-speaking":
      return { kind: "user-speaking", on: false };
    case "llm-function-call-in-progress":
    case "llm-function-call-started":
      return { kind: "thinking" };
    case "user-transcription":
    case "user-input": {
      if (m.type === "user-input" && d.type && d.type !== "transcription") return null;
      const text = typeof d.text === "string" ? d.text.trim() : "";
      return text ? { kind: "user-text", text, final: d.final === true } : null;
    }
    case "bot-output": {
      // The bot sends each sentence twice: when it is generated, and again once it is being spoken.
      // Showing only the spoken one keeps the captions in step with the audio.
      const spoken = d.spoken === true || SPOKEN_STATES.has(d.spoken_status);
      const text = typeof d.text === "string" ? d.text.trim() : "";
      if (!spoken || !text) return null;
      return { kind: "bot-text", text, segmentId: Number.isFinite(d.segment_id) ? d.segment_id : null };
    }
    case "error":
      return { kind: "error", message: typeof d.message === "string" ? d.message : "The assistant reported an error." };
    default:
      return null;
  }
}
