"use client";

import { useRef, useState, useCallback } from "react";
import {
  FileText, Upload, X, Sparkles, AlertCircle, Loader2, CheckCircle2,
} from "lucide-react";
import { cn } from "@/lib/utils";

interface Props {
  onUpload: (file: File) => void;
  isStreaming: boolean;
  disabled: boolean;
  onClose: () => void;
}

const MAX_MB = 10;
const MAX_BYTES = MAX_MB * 1024 * 1024;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function PdfUploadButton({ onUpload, isStreaming, disabled, onClose }: Props) {
  const inputRef   = useRef<HTMLInputElement>(null);
  const [dragging, setDragging]     = useState(false);
  const [selected, setSelected]     = useState<File | null>(null);
  const [error, setError]           = useState<string | null>(null);

  const validate = (file: File): string | null => {
    if (!file.name.toLowerCase().endsWith(".pdf")) return "Only PDF files are supported.";
    if (file.size > MAX_BYTES) return `File is too large (max ${MAX_MB} MB).`;
    if (file.size < 100) return "File appears to be empty.";
    return null;
  };

  const handleFile = useCallback((file: File) => {
    const err = validate(file);
    if (err) { setError(err); setSelected(null); return; }
    setError(null);
    setSelected(file);
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      const file = e.dataTransfer.files?.[0];
      if (file) handleFile(file);
    },
    [handleFile],
  );

  const handleAnalyse = () => {
    if (selected && !disabled && !isStreaming) onUpload(selected);
  };

  return (
    <div className="overflow-hidden rounded-2xl border border-white/10 bg-[rgba(10,14,26,0.97)] shadow-card backdrop-blur-xl">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-white/8 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-blue/25 bg-blue/10">
            <FileText className="h-4 w-4 text-blue" />
          </div>
          <div>
            <p className="text-sm font-semibold text-fg">Analyse a PDF</p>
            <p className="text-[11px] text-muted-fg">Upload a business document — MetricTrace will extract the key question and query your database</p>
          </div>
        </div>
        <button
          onClick={onClose}
          className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/8 bg-white/5 text-muted-fg transition hover:border-white/14 hover:text-fg"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="p-5 space-y-4">
        {/* Drop zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          onClick={() => !selected && inputRef.current?.click()}
          className={cn(
            "flex flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed p-8 transition-all cursor-pointer",
            dragging
              ? "border-blue/60 bg-blue/8"
              : selected
                ? "border-success/40 bg-success/5 cursor-default"
                : "border-white/12 bg-white/[0.02] hover:border-white/22 hover:bg-white/[0.04]",
          )}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf"
            className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f); e.target.value = ""; }}
          />

          {selected ? (
            /* File selected state */
            <>
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-success/30 bg-success/10">
                <CheckCircle2 className="h-6 w-6 text-success" />
              </div>
              <div className="text-center">
                <p className="text-sm font-semibold text-fg">{selected.name}</p>
                <p className="mt-0.5 text-xs text-muted-fg">{formatBytes(selected.size)}</p>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); setSelected(null); setError(null); }}
                className="text-[11px] text-muted-fg underline underline-offset-2 transition hover:text-fg"
              >
                Choose a different file
              </button>
            </>
          ) : (
            /* Empty state */
            <>
              <div className={cn(
                "flex h-12 w-12 items-center justify-center rounded-2xl border transition",
                dragging
                  ? "border-blue/40 bg-blue/15"
                  : "border-white/12 bg-white/5",
              )}>
                <Upload className={cn("h-5 w-5", dragging ? "text-blue" : "text-muted-fg")} />
              </div>
              <div className="text-center">
                <p className="text-sm font-semibold text-fg">
                  {dragging ? "Drop to upload" : "Drop a PDF here"}
                </p>
                <p className="mt-1 text-xs text-muted-fg">or click to browse — max {MAX_MB} MB</p>
              </div>
            </>
          )}
        </div>

        {/* Error */}
        {error && (
          <div className="flex items-center gap-2.5 rounded-xl border border-danger/20 bg-danger/8 px-4 py-3">
            <AlertCircle className="h-4 w-4 shrink-0 text-danger" />
            <p className="text-sm text-danger/90">{error}</p>
          </div>
        )}

        {/* What happens explainer */}
        {!selected && !error && (
          <div className="grid grid-cols-3 gap-2">
            {[
              { step: "1", text: "Text is extracted from every page of the PDF" },
              { step: "2", text: "An LLM identifies the core business question" },
              { step: "3", text: "The agent runs SQL against your database" },
            ].map(({ step, text }) => (
              <div key={step} className="rounded-xl border border-white/8 bg-white/[0.02] p-3 text-center">
                <span className="text-lg font-bold text-blue">{step}</span>
                <p className="mt-1.5 text-[11px] leading-4 text-muted-fg/70">{text}</p>
              </div>
            ))}
          </div>
        )}

        {/* Analyse button */}
        <button
          onClick={handleAnalyse}
          disabled={!selected || disabled || isStreaming}
          className={cn(
            "flex w-full items-center justify-center gap-2 rounded-2xl border px-5 py-3 text-sm font-medium transition-all",
            selected && !disabled && !isStreaming
              ? "border-accent/50 bg-accent text-accent-fg shadow-glow-accent hover:brightness-110 hover:-translate-y-0.5 active:translate-y-px"
              : "border-white/8 bg-white/5 text-muted-fg/40 cursor-not-allowed",
          )}
        >
          {isStreaming ? (
            <><Loader2 className="h-4 w-4 animate-spin" /> Analysing…</>
          ) : (
            <><Sparkles className="h-4 w-4" /> Analyse document</>
          )}
        </button>

        {disabled && !isStreaming && (
          <p className="text-center text-xs text-warning/80">
            Connect a database first before analysing a PDF.
          </p>
        )}
      </div>
    </div>
  );
}
