"use client";

import { useState, useRef } from "react";
import { ArrowUp, FileText, Loader2, Paperclip, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatFileBytes, validateAttachment } from "./PdfUploadButton";

export type InvestigationMode = "auto" | "guided" | "expert";

const MODE_LABELS: { id: InvestigationMode; label: string; hint: string }[] = [
  { id: "auto", label: "Auto", hint: "Selects capabilities automatically" },
  { id: "guided", label: "Guided", hint: "Proposes a plan for approval" },
  { id: "expert", label: "Expert", hint: "Choose exact tools and inputs" },
];

export function QueryInput({
  value: controlledValue,
  onChange: onControlledChange,
  onSubmit,
  disabled,
  hasConnection,
  attachments = [],
  onAddAttachments,
  onRemoveAttachment,
  mode = "auto",
  onModeChange,
  placeholder,
  onAttachClick,
  attachActive,
}: {
  value?: string;
  onChange?: (val: string) => void;
  onSubmit: (value: string, attachments: File[], mode: InvestigationMode) => void | Promise<void>;
  disabled?: boolean;
  hasConnection?: boolean;
  attachments?: File[];
  onAddAttachments?: (files: File[]) => void;
  onRemoveAttachment?: (index: number) => void;
  mode?: InvestigationMode;
  onModeChange?: (mode: InvestigationMode) => void;
  placeholder?: string;
  onAttachClick?: () => void;
  attachActive?: boolean;
}) {
  const [internalValue, setInternalValue] = useState("");
  const value = controlledValue !== undefined ? controlledValue : internalValue;
  const setValue = onControlledChange ?? setInternalValue;

  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const hasText = Boolean(value.trim());
  const hasFiles = attachments.length > 0;
  const hasInputs = Boolean(hasConnection || hasFiles);
  const canSubmit = !disabled && !submitting && hasInputs && (hasText || hasFiles);

  const operatingLabel = hasConnection
    ? hasFiles
      ? "Connected DB + Attachments"
      : "Connected DB"
    : hasFiles
      ? attachments.some((f) => /\.(csv|parquet|json)$/i.test(f.name))
        ? "Dataset-backed mode"
        : "Document-only mode"
      : "No DB connected (attach files for document-only)";

  const submit = async () => {
    if (!canSubmit) return;
    const trimmed = value.trim();
    const filesSnapshot = [...attachments];
    setValue("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
    setValidationError(null);
    setSubmitting(true);
    try {
      await onSubmit(trimmed, filesSnapshot, mode);
    } finally {
      setSubmitting(false);
    }
  };

  const autoResize = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!onAddAttachments || !e.dataTransfer.files?.length) return;
    const incoming = Array.from(e.dataTransfer.files);
    const valid: File[] = [];
    for (const file of incoming) {
      const err = validateAttachment(file);
      if (err) {
        setValidationError(`${file.name}: ${err}`);
        return;
      }
      valid.push(file);
    }
    setValidationError(null);
    onAddAttachments(valid);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={cn(
        "input-focus-ring relative rounded-2xl border transition-all duration-200 backdrop-blur-xl shadow-card",
        dragging
          ? "border-accent/60 bg-[rgba(22,26,42,0.96)]"
          : "border-white/10 bg-[rgba(10,15,28,0.94)] hover:border-white/16",
      )}
    >
      {/* Attached file chips */}
      {hasFiles && (
        <div className="flex flex-wrap items-center gap-2 border-b border-white/6 px-4 pt-3 pb-2.5">
          {attachments.map((file, index) => (
            <div
              key={`${file.name}-${file.size}-${index}`}
              className="inline-flex max-w-full items-center gap-2 rounded-xl border border-accent/25 bg-accent/8 px-2.5 py-1 text-xs"
            >
              <FileText className="h-3.5 w-3.5 shrink-0 text-accent" />
              <span className="max-w-[180px] truncate font-medium text-fg">{file.name}</span>
              <span className="text-[10px] uppercase text-muted-fg">
                {file.name.split(".").pop()} · {formatFileBytes(file.size)}
              </span>
              {onRemoveAttachment && (
                <button
                  type="button"
                  onClick={() => onRemoveAttachment(index)}
                  aria-label={`Remove ${file.name}`}
                  className="ml-0.5 flex h-4 w-4 items-center justify-center rounded-full text-muted-fg hover:bg-white/10 hover:text-fg"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {validationError && (
        <div role="alert" className="border-b border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">
          {validationError}
        </div>
      )}

      {/* Textarea + actions */}
      <div className="relative">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            autoResize();
          }}
          onKeyDown={async (e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              await submit();
            }
          }}
          placeholder={
            placeholder ??
            (hasFiles
              ? "Ask a specific question about the attached files (or press Enter for full analysis)…"
              : hasConnection
                ? "Describe a business problem, ask a question, or drop a PDF/CSV…"
                : "Attach a PDF or dataset to investigate without a database, or connect one in Connections…")
          }
          disabled={disabled}
          rows={1}
          aria-label="Investigation prompt"
          className="w-full resize-none bg-transparent px-4 py-3.5 pr-24 text-[14.5px] leading-6 text-fg outline-none placeholder:text-muted-fg/55 disabled:cursor-not-allowed disabled:opacity-50"
          style={{ minHeight: "50px", maxHeight: "144px" }}
        />

        <div className="absolute bottom-2.5 right-3 flex items-center gap-1.5">
          {onAttachClick && (
            <button
              type="button"
              onClick={onAttachClick}
              title="Attach files or documents"
              aria-label="Attach files or documents"
              className={cn(
                "flex h-9 w-9 items-center justify-center rounded-xl border transition-all duration-200",
                attachActive || hasFiles
                  ? "border-accent/50 bg-accent/15 text-accent"
                  : "border-white/10 bg-white/5 text-muted-fg hover:border-accent/35 hover:bg-accent/10 hover:text-accent",
              )}
            >
              <Paperclip className="h-4 w-4" />
            </button>
          )}

          <button
            type="button"
            onClick={submit}
            disabled={!canSubmit}
            aria-label="Start investigation"
            className={cn(
              "flex h-9 w-9 items-center justify-center rounded-xl border transition-all duration-200",
              canSubmit
                ? "border-accent/50 bg-accent text-accent-fg shadow-glow-accent hover:brightness-110 active:scale-95"
                : "border-white/8 bg-white/5 text-muted-fg/40 cursor-not-allowed",
            )}
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {/* Footer: mode selector + operating mode */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/6 px-4 py-2">
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-[0.18em] text-muted-fg/60 mr-1">Mode</span>
          {MODE_LABELS.map((item) => (
            <button
              key={item.id}
              type="button"
              title={item.hint}
              onClick={() => onModeChange?.(item.id)}
              className={cn(
                "rounded-lg px-2 py-0.5 text-[11px] font-medium transition",
                mode === item.id
                  ? "border border-accent/40 bg-accent/15 text-accent"
                  : "border border-transparent text-muted-fg/70 hover:bg-white/5 hover:text-fg",
              )}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-[11px] text-muted-fg/75">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              hasConnection || hasFiles ? "bg-success shadow-glow-green" : "bg-warning",
            )}
          />
          <span>{operatingLabel}</span>
        </div>
      </div>
    </div>
  );
}
