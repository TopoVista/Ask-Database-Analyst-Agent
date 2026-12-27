"use client";

import { useState, useRef } from "react";
import { ArrowUp, FileText, Loader2, Paperclip, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatFileBytes, validateAttachment, validateAttachmentTotal } from "./PdfUploadButton";
import { PluginPicker } from "./PluginPicker";
import { classifyDriveChatIntent } from "@/lib/driveChat";
import { LocalDictation } from "./LocalDictation";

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
  voiceScope,
  databaseOnly = false,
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
  voiceScope?: string | null;
  databaseOnly?: boolean;
}) {
  const [internalValue, setInternalValue] = useState("");
  const value = controlledValue !== undefined ? controlledValue : internalValue;
  const setValue = onControlledChange ?? setInternalValue;
  const draftRef = useRef(value);
  draftRef.current = value;
  const [voiceReset, setVoiceReset] = useState(0);
  const voiceEpoch = useRef(0);

  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const hasText = Boolean(value.trim());
  const hasFiles = attachments.length > 0;
  const driveIntent = classifyDriveChatIntent(value);
  const hasInputs = Boolean(hasConnection || hasFiles || driveIntent);
  const canSubmit = !disabled && !submitting && hasInputs && (hasText || hasFiles);

  const operatingLabel = driveIntent ? "Google Drive request" : hasConnection
    ? hasFiles
      ? "Connected DB + Attachments"
      : "Connected DB"
    : hasFiles
      ? attachments.some((f) => /\.(csv|parquet|json)$/i.test(f.name))
        ? "Dataset-backed mode"
        : "Document-only mode"
      : "Connect data or attach a file";

  const submit = async () => {
    if (!canSubmit) return;
    const trimmed = value.trim();
    const filesSnapshot = [...attachments];
    setVoiceReset(++voiceEpoch.current);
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
    const seen = new Set(attachments.map((file) => `${file.name}:${file.size}`));
    const combined = [...attachments, ...valid.filter((file) => {
      const key = `${file.name}:${file.size}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })];
    const totalError = validateAttachmentTotal(combined);
    if (totalError) {
      setValidationError(totalError);
      return;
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
        "mt-composer relative border transition-colors duration-150",
        dragging
          ? "border-accent bg-panel-secondary"
          : "border-border bg-panel hover:border-border-strong focus-within:border-accent",
      )}
    >
      {/* Attached file chips */}
      {hasFiles && (
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-3.5 py-2.5">
          {attachments.map((file, index) => (
            <div
              key={`${file.name}-${file.size}-${index}`}
              className="inline-flex max-w-full items-center gap-2 rounded-[4px] border border-border-strong bg-panel-secondary px-2.5 py-1 text-[12px]"
            >
              <FileText className="h-3.5 w-3.5 shrink-0 text-accent" />
              <span className="max-w-[180px] truncate font-medium text-fg">{file.name}</span>
              <span className="font-mono text-[11px] uppercase text-muted-fg">
                {file.name.split(".").pop()} · {formatFileBytes(file.size)}
              </span>
              {onRemoveAttachment && (
                <button
                  type="button"
                  onClick={() => onRemoveAttachment(index)}
                  aria-label={`Remove ${file.name}`}
                  className="ml-0.5 flex h-4 w-4 items-center justify-center rounded-[2px] text-muted-fg hover:bg-panel hover:text-fg"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {validationError && (
        <div role="alert" className="border-b border-danger/35 bg-danger/10 px-3.5 py-2 text-[12px] text-danger">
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
              ? "Ask a question about the attached files, or submit to extract and verify claims..."
              : "Describe the problem you want to investigate...")
          }
          disabled={disabled}
          rows={3}
          aria-label="Investigation prompt"
          className="w-full resize-none bg-transparent px-4 py-4 pr-24 text-base leading-6 text-fg outline-none placeholder:text-muted-fg disabled:cursor-not-allowed disabled:opacity-50"
          style={{ minHeight: "88px", maxHeight: "160px" }}
        />

        <div className="absolute bottom-2.5 right-3 flex items-center gap-1.5">
          {onAttachClick && (
            <button
              type="button"
              onClick={onAttachClick}
              title="Attach files or documents"
              aria-label="Attach files or documents"
              className={cn(
                "flex h-8 w-8 items-center justify-center rounded-[4px] border transition-colors duration-150",
                attachActive || hasFiles
                  ? "border-accent bg-accent/15 text-accent"
                  : "border-border bg-panel-secondary text-fg-secondary hover:border-border-strong hover:text-fg",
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
              "flex h-8 w-8 items-center justify-center rounded-[4px] border transition-colors duration-150",
              canSubmit
                ? "border-accent bg-accent text-accent-fg hover:border-accent-strong hover:bg-accent-strong"
                : "cursor-not-allowed border-border bg-panel-secondary text-muted-fg/50",
            )}
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {voiceScope && <div className="border-t border-border px-3.5 py-2"><LocalDictation key={voiceReset} scope={voiceScope} disabled={Boolean(disabled || submitting)} onDraft={text=>{if(voiceEpoch.current!==voiceReset)return;const prior=draftRef.current;setValue(prior+(prior&&!/\s$/.test(prior)?" ":"")+text);}}/></div>}

      {/* Footer: mode selector + plugins + operating mode */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-3.5 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1">
            <span className="mr-1.5 text-[11px] font-medium text-muted-fg">Mode</span>
            {MODE_LABELS.map((item) => (
              <button
                key={item.id}
                type="button"
                title={item.hint}
                aria-pressed={mode === item.id}
                onClick={() => onModeChange?.(item.id)}
                className={cn(
                  "rounded-[4px] px-2 py-0.5 text-[12px] font-medium transition-colors",
                  mode === item.id
                    ? "border border-accent/50 bg-accent/12 text-accent"
                    : "border border-transparent text-muted-fg hover:bg-panel-secondary hover:text-fg",
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
          {!databaseOnly && <><span className="h-3.5 w-px bg-border" aria-hidden="true" /><PluginPicker disabled={disabled} /></>}
          {databaseOnly && <span className="text-xs text-muted-fg">Project database only</span>}
        </div>

        <div className="flex items-center gap-2 text-[12px] text-muted-fg">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              hasConnection || hasFiles ? "bg-success" : "bg-warning",
            )}
          />
          <span>{operatingLabel}</span>
        </div>
      </div>
    </div>
  );
}
