"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, Square } from "lucide-react";

type DictationState = "idle" | "checking" | "listening";
type RecognitionResult = { isFinal: boolean; 0?: { transcript?: string } };
type LocalRecognition = {
  processLocally: boolean;
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { resultIndex: number; results: ArrayLike<RecognitionResult> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  abort(): void;
};
type LocalRecognitionConstructor = {
  new (): LocalRecognition;
  available?: (options: { langs: string[]; processLocally: true }) => Promise<string>;
};
type Scheduler = {
  set: (action: () => void, ms: number) => ReturnType<typeof setTimeout>;
  clear: (id: ReturnType<typeof setTimeout>) => void;
};
const defaultScheduler: Scheduler = { set: (action, ms) => setTimeout(action, ms), clear: id => clearTimeout(id) };
const unavailable = "On-device English dictation is unavailable. Please type your question.";

/** A bounded local-only session. No audio upload, remote fallback, language pack install or submission. */
export function createLocalDictationSession(
  getRecognition: () => LocalRecognitionConstructor | undefined,
  report: (state: DictationState, note: string) => void,
  appendDraft: (transcript: string) => void,
  clock: Scheduler = defaultScheduler,
) {
  let generation = 0;
  let busy = false;
  let disposed = false;
  let active: LocalRecognition | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function finish(note: string, silent = false) {
    ++generation;
    busy = false;
    if (timer !== undefined) clock.clear(timer);
    timer = undefined;
    const recognition = active;
    active = null;
    if (recognition) {
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      try { recognition.abort(); } catch { /* Already stopped. */ }
    }
    if (!silent && !disposed) report("idle", note);
  }

  async function start() {
    if (busy || disposed) return;
    busy = true;
    const attempt = ++generation;
    const current = () => !disposed && busy && generation === attempt;
    report("checking", "Checking on-device English dictation support…");
    timer = clock.set(() => { if (current()) finish("Dictation timed out. Please type or try again."); }, 30_000);
    try {
      const Recognition = getRecognition();
      if (typeof Recognition?.available !== "function") { finish(unavailable); return; }
      const recognition = new Recognition();
      if (!("processLocally" in recognition)) { finish(unavailable); return; }
      recognition.processLocally = true;
      if (recognition.processLocally !== true) { finish(unavailable); return; }
      const availability = await Recognition.available({ langs: ["en-US"], processLocally: true });
      if (!current()) return;
      if (availability !== "available") { finish(unavailable); return; }
      recognition.lang = "en-US";
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.onresult = (event) => {
        if (!current()) return;
        const finalText: string[] = [];
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const result = event.results[i];
          if (result.isFinal && typeof result[0]?.transcript === "string") {
            const text = result[0].transcript.trim();
            if (text) finalText.push(text);
          }
        }
        if (!finalText.length) return;
        try {
          appendDraft(finalText.join(" "));
          finish("Dictation added to your draft. Review it before sending.");
        } catch {
          finish("Could not add dictation to your draft. Please type your question.");
        }
      };
      recognition.onerror = () => { if (current()) finish("Local dictation failed. Please type or try again."); };
      recognition.onend = () => { if (current()) finish("Dictation ended without final text. Please type or try again."); };
      active = recognition;
      // Recheck local-only mode immediately before capture.
      if (recognition.processLocally !== true) { finish(unavailable); return; }
      report("listening", "Listening on this device for up to 30 seconds. Select stop to cancel.");
      recognition.start();
    } catch {
      if (current()) finish("Local dictation could not start. Please type your question.");
    }
  }
  return {
    start,
    cancel() { if (busy) finish("Dictation cancelled. Your draft is unchanged."); },
    dispose() { disposed = true; finish("", true); },
  };
}

function browserRecognition(): LocalRecognitionConstructor | undefined {
  const browser = window as unknown as {
    SpeechRecognition?: LocalRecognitionConstructor;
    webkitSpeechRecognition?: LocalRecognitionConstructor;
  };
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
}

export function LocalDictation({ disabled, onTranscript }: { disabled?: boolean; onTranscript: (text: string) => void }) {
  const [state, setState] = useState<DictationState>("idle");
  const [note, setNote] = useState("");
  const callback = useRef(onTranscript);
  const disabledRef = useRef(disabled);
  callback.current = onTranscript;
  disabledRef.current = disabled;
  const sessionRef = useRef<ReturnType<typeof createLocalDictationSession> | null>(null);
  useEffect(() => {
    const session = createLocalDictationSession(browserRecognition, (next, message) => {
      setState(next); setNote(message);
    }, (text) => { if (!disabledRef.current) callback.current(text); });
    sessionRef.current = session;
    return () => { session.dispose(); sessionRef.current = null; };
  }, []);
  useEffect(() => { if (disabled) sessionRef.current?.cancel(); }, [disabled]);
  const busy = state !== "idle";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" disabled={disabled} aria-label={busy ? "Stop local dictation" : "Dictate on this device"} aria-pressed={busy}
        title="On-device dictation only. Audio is not sent to a speech provider."
        onClick={() => { if (busy) sessionRef.current?.cancel(); else if (!disabled) void sessionRef.current?.start(); }}
        className="inline-flex min-h-8 items-center gap-1.5 rounded-[4px] border border-border bg-panel-secondary px-2 text-[12px] text-fg-secondary hover:border-border-strong hover:text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50">
        {busy ? <Square aria-hidden="true" className="h-3.5 w-3.5" /> : <Mic aria-hidden="true" className="h-3.5 w-3.5" />}
        {busy ? "Stop" : "Dictate"}
      </button>
      <span role="status" className="text-[11px] text-muted-fg">{note}</span>
    </div>
  );
}
