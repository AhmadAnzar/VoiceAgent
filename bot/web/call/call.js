// The patient call page: asks for the microphone, connects to the bot over WebRTC, shows what is
// happening (listening, speaking, thinking), live captions, and clear messages when something fails.
// It talks to the same bot endpoint as Pipecat's own client (POST /api/offer) and holds no keys.
import { clientReady, keepAlive, parseMessage } from "./rtvi.js";
import { Transcript } from "./transcript.js";
import { describeHttpError, describeMicError, formatDuration, rmsLevel } from "./util.js";

const $ = (id) => document.getElementById(id);
const ui = {
  stage: $("stage"), orb: $("orb"), status: $("status"), detail: $("detail"), timer: $("timer"),
  start: $("start"), mute: $("mute"), end: $("end"), logWrap: $("log-wrap"), log: $("log"),
  ask: $("ask"), remote: $("remote"),
};

// Relative to this page (/call/), so it works behind a proxy that mounts the bot under a prefix.
const OFFER_URL = new URL("../api/offer", window.location.href).href;
// Empty is enough on one machine or one network. Add STUN/TURN servers here for callers elsewhere.
const ICE_SERVERS = [];
const ICE_WAIT_MS = 2500;
const NO_ANSWER_MS = 25000;
const THINKING_MAX_MS = 15000;
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const TEXT = {
  idle: ["Ready when you are", "Press Start call and just talk, like a phone call."],
  mic: ["Allow your microphone", "Your browser will ask. We only listen during the call."],
  connecting: ["Connecting…", "Putting you through to the receptionist."],
  listening: ["Listening", "Go ahead. For example: “I'd like to book an appointment.”"],
  user: ["Hearing you", ""],
  thinking: ["One moment…", ""],
  speaking: ["Speaking", ""],
};

const transcript = new Transcript();
let call = null; // the call in progress, or null

// ---------- what the page shows ----------

function setMode(mode, status, detail) {
  const [defaultStatus, defaultDetail] = TEXT[mode] || ["", ""];
  ui.stage.dataset.mode = mode;
  ui.status.textContent = status ?? defaultStatus;
  const d = detail ?? defaultDetail;
  ui.detail.textContent = d;
  ui.detail.hidden = !d;
}

function controls({ start = false, mute = false, end = false, startLabel = "Start call", endLabel = "End call" }) {
  ui.start.hidden = !start;
  ui.start.textContent = startLabel;
  ui.mute.hidden = !mute;
  ui.end.hidden = !end;
  ui.end.textContent = endLabel;
}

function renderLog() {
  const lines = transcript.entries.map((e) => {
    const li = document.createElement("li");
    li.className = `line ${e.who === "you" ? "you" : "bot"}${e.final ? "" : " interim"}`;
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = e.who === "you" ? "You" : "Receptionist";
    li.append(who, e.text); // text nodes only: nothing a caller says is ever treated as HTML
    return li;
  });
  const box = ui.logWrap;
  const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  ui.log.replaceChildren(...lines);
  if (nearBottom) box.scrollTop = box.scrollHeight;
}

/** What the orb and the status line show while the call is live. */
function refreshLive(c) {
  if (c.closed || !c.live) return;
  const f = c.flags;
  const mode = f.botSpeaking ? "speaking" : f.userSpeaking ? "user" : f.thinking ? "thinking" : "listening";
  const detail = f.muted ? "You are muted, so the assistant cannot hear you." : undefined;
  setMode(mode, f.muted && mode === "listening" ? "Muted" : undefined, detail);
}

// ---------- the call ----------

async function startCall() {
  if (call) return;
  transcript.clear();
  renderLog();
  ui.logWrap.hidden = true;
  document.body.classList.remove("has-log");
  ui.timer.hidden = true;
  ui.ask.hidden = false;

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.RTCPeerConnection) {
    return showProblem(
      window.isSecureContext
        ? { title: "This browser cannot make calls", detail: "Try a recent version of Chrome, Edge, Safari or Firefox." }
        : { title: "Calls need a secure address", detail: "Open the https link the clinic gave you." },
    );
  }

  const c = {
    closed: false, live: false, pc: null, dc: null, mic: null, ctx: null, meters: {}, timers: [], raf: 0,
    startedAt: 0, level: 0,
    flags: { botSpeaking: false, userSpeaking: false, thinking: false, muted: false },
  };
  call = c;
  setMode("mic");
  controls({ end: true, endLabel: "Cancel" });
  ui.end.focus();

  try {
    c.mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (err) {
    return finish(c, { mode: "error", ...describeMicError(err) });
  }
  if (c.closed) return c.mic.getTracks().forEach((t) => t.stop()); // cancelled while the browser was asking

  setMode("connecting");
  try {
    await connect(c);
  } catch (err) {
    finish(c, { mode: "error", ...(err && err.info ? err.info : { title: "The call could not start", detail: "Please try again, or call the clinic." }) });
  }
}

async function connect(c) {
  try {
    c.ctx = new AudioContext(); // created from the click, so the browser lets it run
    attachMeter(c, "mic", c.mic);
  } catch {
    c.ctx = null; // the orb just will not move with the voice
  }

  const pc = (c.pc = new RTCPeerConnection({ iceServers: ICE_SERVERS }));
  c.mic.getAudioTracks().forEach((t) => pc.addTrack(t, c.mic));

  pc.ontrack = (e) => {
    const stream = e.streams[0] || new MediaStream([e.track]);
    ui.remote.srcObject = stream;
    ui.remote.play().catch(() => {});
    attachMeter(c, "bot", stream);
  };
  pc.onconnectionstatechange = () => {
    if (c.closed) return;
    if (pc.connectionState === "failed") {
      finish(c, { mode: "error", title: "The connection dropped", detail: "Please call again." });
    } else if (pc.connectionState === "disconnected") {
      c.timers.push(setTimeout(() => {
        if (!c.closed && pc.connectionState !== "connected") {
          finish(c, { mode: "error", title: "The connection dropped", detail: "Please call again." });
        }
      }, 6000));
    }
  };

  const dc = (c.dc = pc.createDataChannel("chat", { ordered: true }));
  dc.onopen = () => {
    dc.send(clientReady());
    // The bot treats the browser as gone if it hears nothing for 3 seconds.
    c.timers.push(setInterval(() => { if (dc.readyState === "open") dc.send(keepAlive()); }, 1000));
  };
  dc.onmessage = (e) => onMessage(c, e.data);
  dc.onclose = () => {
    if (!c.closed) finish(c, { mode: "ended", title: "Call ended", detail: "" });
  };

  await pc.setLocalDescription(await pc.createOffer());
  await iceComplete(pc);
  if (c.closed) return;

  let res;
  try {
    res = await fetch(OFFER_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ sdp: pc.localDescription.sdp, type: pc.localDescription.type }),
    });
  } catch {
    throw { info: { title: "Cannot reach the assistant", detail: "Check your internet connection and try again." } };
  }
  if (!res.ok) throw { info: describeHttpError(res.status) };
  const answer = await res.json();
  if (c.closed) return;
  await pc.setRemoteDescription({ type: answer.type, sdp: answer.sdp });

  c.timers.push(setTimeout(() => {
    if (!c.closed && !c.live) {
      finish(c, { mode: "error", title: "The assistant did not answer", detail: "Please try again in a moment." });
    }
  }, NO_ANSWER_MS));
}

function iceComplete(pc) {
  return new Promise((resolve) => {
    if (pc.iceGatheringState === "complete") return resolve();
    const done = () => { pc.removeEventListener("icegatheringstatechange", check); clearTimeout(timer); resolve(); };
    const check = () => { if (pc.iceGatheringState === "complete") done(); };
    const timer = setTimeout(done, ICE_WAIT_MS);
    pc.addEventListener("icegatheringstatechange", check);
  });
}

function onMessage(c, raw) {
  if (c.closed) return;
  const ev = parseMessage(raw);
  if (!ev) return;
  const f = c.flags;
  switch (ev.kind) {
    case "bot-ready":
      return goLive(c);
    case "bot-speaking":
      f.botSpeaking = ev.on;
      if (ev.on) f.thinking = false;
      break;
    case "user-speaking":
      f.userSpeaking = ev.on;
      if (ev.on) f.thinking = false;
      else { transcript.settle(); startThinking(c); renderLog(); }
      break;
    case "thinking":
      startThinking(c);
      break;
    case "user-text":
      if (transcript.userText(ev.text, ev.final)) renderLog();
      return;
    case "bot-text":
      if (transcript.botText(ev.text, ev.segmentId)) renderLog();
      return;
    case "error":
      ui.detail.textContent = "Something went wrong on our side. You can keep talking, or end the call and try again.";
      ui.detail.hidden = false;
      return;
  }
  refreshLive(c);
}

/** "One moment…" while we wait for a reply; it clears itself if no reply comes. */
function startThinking(c) {
  c.flags.thinking = true;
  clearTimeout(c.thinkTimer);
  c.thinkTimer = setTimeout(() => { c.flags.thinking = false; refreshLive(c); }, THINKING_MAX_MS);
  c.timers.push(c.thinkTimer);
}

function goLive(c) {
  if (c.live) return;
  c.live = true;
  c.startedAt = Date.now();
  if (c.ctx && c.ctx.state === "suspended") c.ctx.resume().catch(() => {});
  ui.timer.hidden = false;
  ui.timer.textContent = "0:00";
  c.timers.push(setInterval(() => { ui.timer.textContent = formatDuration((Date.now() - c.startedAt) / 1000); }, 1000));
  ui.logWrap.hidden = false;
  document.body.classList.add("has-log");
  ui.ask.hidden = true;
  ui.status.setAttribute("aria-live", "off"); // do not read every change out during a call
  controls({ mute: true, end: true });
  ui.mute.textContent = "Mute";
  ui.mute.setAttribute("aria-pressed", "false");
  ui.end.focus();
  refreshLive(c);
  if (!reduceMotion) c.raf = requestAnimationFrame(() => animate(c));
}

function finish(c, outcome) {
  if (c.closed) return;
  c.closed = true;
  const seconds = c.startedAt ? (Date.now() - c.startedAt) / 1000 : 0;
  c.timers.forEach((t) => { clearInterval(t); clearTimeout(t); });
  cancelAnimationFrame(c.raf);
  try { c.dc && c.dc.close(); } catch { /* already closed */ }
  try { c.pc && c.pc.close(); } catch { /* already closed */ }
  if (c.mic) c.mic.getTracks().forEach((t) => t.stop());
  try { c.ctx && c.ctx.close(); } catch { /* already closed */ }
  ui.remote.srcObject = null;
  ui.orb.style.setProperty("--level", "0");
  if (call === c) call = null;
  ui.status.setAttribute("aria-live", "polite");
  ui.timer.hidden = true;
  ui.ask.hidden = transcript.entries.length > 0;

  if (outcome.mode === "error") {
    setMode("error", outcome.title, outcome.detail);
    controls({ start: true, startLabel: "Try again" });
  } else {
    const detail = seconds >= 1 ? `The call lasted ${formatDuration(seconds)}. Thanks for calling.` : "";
    setMode("ended", outcome.title || "Call ended", detail);
    controls({ start: true, startLabel: "Call again" });
  }
  ui.start.focus();
}

function showProblem({ title, detail }) {
  setMode("error", title, detail);
  controls({ start: true, startLabel: "Try again" });
}

// ---------- the orb follows the voice ----------

function attachMeter(c, key, stream) {
  if (!c.ctx) return;
  try {
    const analyser = c.ctx.createAnalyser();
    analyser.fftSize = 512;
    c.ctx.createMediaStreamSource(stream).connect(analyser); // not connected onward: no echo
    c.meters[key] = { analyser, buf: new Uint8Array(analyser.fftSize) };
  } catch { /* the orb just will not move with this voice */ }
}

function levelOf(m) {
  if (!m) return 0;
  m.analyser.getByteTimeDomainData(m.buf);
  return rmsLevel(m.buf);
}

function animate(c) {
  if (c.closed) return;
  const f = c.flags;
  const target = f.botSpeaking ? levelOf(c.meters.bot) : f.muted ? 0 : levelOf(c.meters.mic);
  c.level += (target - c.level) * 0.35;
  ui.orb.style.setProperty("--level", c.level.toFixed(3));
  c.raf = requestAnimationFrame(() => animate(c));
}

// ---------- buttons ----------

ui.start.addEventListener("click", startCall);
ui.end.addEventListener("click", () => {
  if (call) finish(call, { mode: "ended", title: call.live ? "Call ended" : "Call cancelled", detail: "" });
});
ui.mute.addEventListener("click", () => {
  const c = call;
  if (!c || !c.live) return;
  c.flags.muted = !c.flags.muted;
  c.mic.getAudioTracks().forEach((t) => { t.enabled = !c.flags.muted; });
  ui.mute.textContent = c.flags.muted ? "Unmute" : "Mute";
  ui.mute.setAttribute("aria-pressed", String(c.flags.muted));
  refreshLive(c);
});
window.addEventListener("pagehide", () => { if (call) finish(call, { mode: "ended", title: "Call ended", detail: "" }); });

setMode("idle");
controls({ start: true });
