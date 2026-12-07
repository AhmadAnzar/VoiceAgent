// The live captions: a list of lines, each said by the caller ("you") or the assistant ("bot").
// Pure data, no DOM, so the merging rules can be tested.

export class Transcript {
  constructor() {
    this.entries = [];
    this._next = 1;
  }

  /** What the caller said so far. An unfinished line is replaced as more words arrive. */
  userText(text, final) {
    const t = String(text ?? "").trim();
    if (!t) return false;
    const last = this.entries[this.entries.length - 1];
    if (last && last.who === "you" && !last.final) {
      last.text = t;
      last.final = !!final;
      return true;
    }
    // The bot can report the same finished sentence twice, in two message types; show it once.
    if (final && last && last.who === "you" && last.final && last.text === t) return false;
    this.entries.push({ id: this._next++, who: "you", text: t, final: !!final, segmentId: null });
    return true;
  }

  /** A sentence the assistant is speaking. The same segment arriving again replaces its line. */
  botText(text, segmentId = null) {
    const t = String(text ?? "").trim();
    if (!t) return false;
    if (segmentId !== null) {
      const same = this.entries.find((e) => e.who === "bot" && e.segmentId === segmentId);
      if (same) {
        const changed = same.text !== t;
        same.text = t;
        return changed;
      }
    }
    this.entries.push({ id: this._next++, who: "bot", text: t, final: true, segmentId });
    return true;
  }

  /** Mark an unfinished caller line as finished, when they stop speaking without a final transcript. */
  settle() {
    const last = this.entries[this.entries.length - 1];
    if (last && last.who === "you" && !last.final) last.final = true;
  }

  clear() {
    this.entries = [];
  }
}
