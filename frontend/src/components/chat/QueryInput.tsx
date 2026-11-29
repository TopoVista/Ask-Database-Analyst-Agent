"use client";

import { useState, useRef } from "react";
import { ArrowUp, Loader2 } from "lucide-react";

export function QueryInput({
  onSubmit,
  disabled,
  placeholder,
}: {
  onSubmit: (value: string) => void | Promise<void>;
  disabled?: boolean;
  placeholder?: string;
}) {
  const [value, setValue] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const canSubmit = !!value.trim() && !disabled && !submitting;

  const submit = async () => {
    if (!canSubmit) return;
    const trimmed = value.trim();
    setValue("");
    // Reset textarea height
    if (textareaRef.current) textareaRef.current.style.height = "auto";
    setSubmitting(true);
    try {
      await onSubmit(trimmed);
    } finally {
      setSubmitting(false);
    }
  };

  const autoResize = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  return (
    <div className={`input-focus-ring relative rounded-2xl border transition-all duration-200 ${
      disabled
        ? "border-white/6 bg-[rgba(10,14,26,0.7)]"
        : "border-white/10 bg-[rgba(10,15,28,0.94)] hover:border-white/14"
    } backdrop-blur-xl shadow-card`}>

      {/* Textarea */}
      <textarea
        ref={textareaRef}
        value={value}
        onChange={(e) => { setValue(e.target.value); autoResize(); }}
        onKeyDown={async (e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            await submit();
          }
        }}
        placeholder={placeholder ?? "Ask a business question…"}
        disabled={disabled}
        rows={1}
        className="w-full resize-none bg-transparent px-5 py-4 pr-14 text-[15px] leading-6 text-fg outline-none placeholder:text-muted-fg/55 disabled:cursor-not-allowed disabled:opacity-50"
        style={{ minHeight: "52px", maxHeight: "160px" }}
      />

      {/* Submit button */}
      <button
        onClick={submit}
        disabled={!canSubmit}
        className={`absolute bottom-3 right-3 flex h-9 w-9 items-center justify-center rounded-xl border transition-all duration-200 ${
          canSubmit
            ? "border-accent/50 bg-accent text-accent-fg shadow-glow-accent hover:brightness-110 hover:scale-105 active:scale-95"
            : "border-white/8 bg-white/5 text-muted-fg/40"
        }`}
      >
        {submitting
          ? <Loader2 className="h-4 w-4 animate-spin" />
          : <ArrowUp className="h-4 w-4" />}
      </button>

      {/* Footer row */}
      <div className="flex items-center justify-between border-t border-white/6 px-5 py-2">
        <p className="text-[11px] text-muted-fg/60">
          {disabled
            ? "Connect a database to unlock analysis"
            : "Enter to send · Shift+Enter for new line"}
        </p>
        <div className="flex items-center gap-1.5">
          <span className="h-1 w-1 rounded-full bg-success shadow-glow-green animate-pulse-glow" />
          <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg/60">Traceable</span>
        </div>
      </div>
    </div>
  );
}
