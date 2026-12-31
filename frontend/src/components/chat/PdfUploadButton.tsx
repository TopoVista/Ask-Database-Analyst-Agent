"use client";

import { useRef, useState, useCallback, useEffect } from "react";
import {
  FileText, Upload, X, AlertCircle, CheckCircle2, Paperclip,
} from "lucide-react";
import { cn } from "@/lib/utils";

export interface AttachmentValidationError {
  filename: string;
  message: string;
}

export const SUPPORTED_EXTENSIONS = [".pdf", ".docx", ".csv", ".parquet", ".json", ".txt", ".md"];
export const MAX_ATTACHMENT_MB = 10;
export const MAX_ATTACHMENT_BYTES = MAX_ATTACHMENT_MB * 1024 * 1024;
// The Next.js proxy accepts a 24 MB body. Reserve room for multipart framing
// so a valid set of individual 10 MB files cannot fail later without an
// explanation at the point of selection.
export const MAX_TOTAL_ATTACHMENT_MB = 20;
export const MAX_TOTAL_ATTACHMENT_BYTES = MAX_TOTAL_ATTACHMENT_MB * 1024 * 1024;

export function formatFileBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function validateAttachment(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasSupportedExt = SUPPORTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasSupportedExt) {
    return `Unsupported file type. Supported: ${SUPPORTED_EXTENSIONS.join(", ")}.`;
  }
  if (file.size > MAX_ATTACHMENT_BYTES) {
    return `File exceeds the ${MAX_ATTACHMENT_MB} MB limit (${formatFileBytes(file.size)}).`;
  }
  if (file.size < 20) {
    return "File appears to be empty.";
  }
  return null;
}

export function validateAttachmentTotal(files: File[]): string | null {
  const total = files.reduce((sum, file) => sum + file.size, 0);
  if (total > MAX_TOTAL_ATTACHMENT_BYTES) {
    return `Combined attachments exceed the ${MAX_TOTAL_ATTACHMENT_MB} MB investigation limit (${formatFileBytes(total)}).`;
  }
  return null;
}

interface Props {
  onAttach: (files: File[]) => void;
  existingFiles?: File[];
  isStreaming: boolean;
  onClose: () => void;
}

/**
 * Accessible, viewport-bounded modal dialog for selecting and dropping
 * investigation documents and datasets without clipping inside the bottom bar.
 */
export function PdfUploadButton({ onAttach, existingFiles = [], isStreaming, onClose }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [staged, setStaged] = useState<File[]>(existingFiles);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const addFiles = useCallback((incoming: FileList | File[]) => {
    const list = Array.from(incoming);
    const accepted: File[] = [];
    for (const file of list) {
      const err = validateAttachment(file);
      if (err) {
        setError(`${file.name}: ${err}`);
        return;
      }
      accepted.push(file);
    }
    const seen = new Set(staged.map((f) => `${f.name}:${f.size}`));
    const next = [...staged];
    for (const file of accepted) {
      const key = `${file.name}:${file.size}`;
      if (!seen.has(key)) {
        seen.add(key);
        next.push(file);
      }
    }
    const totalError = validateAttachmentTotal(next);
    if (totalError) {
      setError(totalError);
      return;
    }
    setError(null);
    setStaged(next);
  }, [staged]);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
    },
    [addFiles],
  );

  const handleConfirm = () => {
    if (isStreaming) return;
    onAttach(staged);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="attachment-dialog-title"
    >
      <div
        className="fixed inset-0 bg-black/70 "
        onClick={onClose}
      />

      <div className="relative z-10 flex max-h-[85dvh] w-full max-w-xl flex-col overflow-hidden rounded-[6px] border border-border bg-panel-secondary ">
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between border-b border-border px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-[6px] border border-accent/25 bg-accent/10">
              <FileText className="h-4 w-4 text-accent" />
            </div>
            <div>
              <h3 id="attachment-dialog-title" className="text-sm font-semibold text-fg">
                Attach investigation files
              </h3>
              <p className="text-[11px] text-muted-fg">
                PDF or DOCX reports, CSV/Parquet datasets, JSON, or text notes (works with or without a DB)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close attachment dialog"
            className="flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-panel-secondary text-muted-fg transition hover:border-border hover:text-fg"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {/* Drop zone */}
          <div
            role="button"
            tabIndex={0}
            aria-label="Drop files here or press Enter to browse"
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            onClick={() => inputRef.current?.click()}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                inputRef.current?.click();
              }
            }}
            className={cn(
              "flex cursor-pointer flex-col items-center justify-center gap-2.5 rounded-[6px] border-2 border-dashed p-6 text-center transition-all outline-none focus-visible:ring-2 focus-visible:ring-accent",
              dragging
                ? "border-accent/60 bg-accent/8"
                : "border-border bg-white/[0.02] hover:border-border hover:bg-panel-secondary",
            )}
          >
            <input
              ref={inputRef}
              type="file"
              multiple
              accept={SUPPORTED_EXTENSIONS.join(",")}
              className="hidden"
              onChange={(e) => {
                if (e.target.files?.length) addFiles(e.target.files);
                e.target.value = "";
              }}
            />

            <div className={cn(
              "flex h-11 w-11 items-center justify-center rounded-[6px] border transition",
              dragging ? "border-accent/40 bg-accent/15" : "border-border bg-panel-secondary",
            )}>
              <Upload className={cn("h-5 w-5", dragging ? "text-accent" : "text-muted-fg")} />
            </div>
            <div>
              <p className="text-sm font-semibold text-fg">
                {dragging ? "Drop files to attach" : "Drop files here or click to browse"}
              </p>
              <p className="mt-1 text-xs text-muted-fg">
                Supported: PDF, DOCX, CSV, Parquet, JSON, TXT, MD · max {MAX_ATTACHMENT_MB} MB each / {MAX_TOTAL_ATTACHMENT_MB} MB total
              </p>
            </div>
          </div>

          {error && (
            <div role="alert" className="flex items-center gap-2.5 rounded-[6px] border border-danger/25 bg-danger/10 px-4 py-3">
              <AlertCircle className="h-4 w-4 shrink-0 text-danger" />
              <p className="text-xs text-danger">{error}</p>
            </div>
          )}

          {staged.length > 0 && (
            <div className="space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-muted-fg">
                Attached ({staged.length})
              </p>
              <div className="space-y-1.5">
                {staged.map((file, idx) => (
                  <div
                    key={`${file.name}-${file.size}-${idx}`}
                    className="flex items-center justify-between gap-3 rounded-[6px] border border-success/25 bg-success/5 px-3 py-2"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
                      <div className="min-w-0">
                        <p className="truncate text-xs font-medium text-fg">{file.name}</p>
                        <p className="text-[10.5px] text-muted-fg">
                          {file.name.split(".").pop()?.toUpperCase()} · {formatFileBytes(file.size)} · Ready
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setStaged((prev) => prev.filter((_, i) => i !== idx))}
                      aria-label={`Remove ${file.name}`}
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-border bg-panel-secondary text-muted-fg hover:text-fg"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-border bg-bg-nav px-5 py-3">
          <span className="text-[11px] text-muted-fg">
            Attachments stay scoped to your workspace.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-[6px] border border-border bg-panel-secondary px-3.5 py-2 text-xs font-medium text-fg-secondary transition hover:border-border-strong hover:text-fg"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirm}
              disabled={isStreaming}
              className="inline-flex items-center gap-1.5 rounded-[6px] border border-accent bg-accent px-4 py-2 text-xs font-semibold text-accent-fg transition hover:border-accent-strong hover:brightness-105 disabled:opacity-40"
            >
              <Paperclip className="h-3.5 w-3.5" />
              {staged.length ? `Use ${staged.length} file${staged.length > 1 ? "s" : ""}` : "Done"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
