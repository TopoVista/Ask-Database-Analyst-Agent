"use client";
import { useCallback, useRef, useState } from "react";
import { Upload, X, FileText, FileSpreadsheet, Database } from "lucide-react";
import { cn } from "@/lib/utils";

export type AttachmentRole =
  | "document"
  | "baseline_data"
  | "current_data"
  | "settlement"
  | "observations"
  | "baseline_sql"
  | "candidate_sql";

export interface AttachedFile {
  file: File;
  role: AttachmentRole;
}

const ROLE_LABELS: Record<AttachmentRole, string> = {
  document: "Primary Document",
  baseline_data: "Baseline Data",
  current_data: "Current Data",
  settlement: "Settlement Feed",
  observations: "Observations",
  baseline_sql: "Baseline SQL",
  candidate_sql: "Candidate SQL",
};

function inferRole(file: File): AttachmentRole {
  const name = file.name.toLowerCase();
  if (name.endsWith(".sql")) return name.includes("base") || name.includes("old") ? "baseline_sql" : "candidate_sql";
  if (file.type === "application/pdf" || file.name.toLowerCase().endsWith(".docx")) return "document";
  if (name.includes("base") || name.includes("old") || name.includes("before")) return "baseline_data";
  if (name.includes("current") || name.includes("new") || name.includes("after")) return "current_data";
  if (name.includes("settl") || name.includes("reconcil")) return "settlement";
  if (name.includes("obs") || name.includes("metric") || name.includes("kpi")) return "observations";
  return "current_data";
}

function fileIcon(file: File) {
  if (file.type === "application/pdf" || file.name.toLowerCase().endsWith(".docx")) return <FileText className="h-4 w-4 text-accent" strokeWidth={1.5} />;
  if (file.name.endsWith(".sql")) return <Database className="h-4 w-4 text-info" strokeWidth={1.5} />;
  return <FileSpreadsheet className="h-4 w-4 text-success" strokeWidth={1.5} />;
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

interface Props {
  attachments: AttachedFile[];
  onChange: (files: AttachedFile[]) => void;
  disabled?: boolean;
}

export function AttachmentUploader({ attachments, onChange, disabled }: Props) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const addFiles = useCallback(
    (incoming: File[]) => {
      const seen = new Set(attachments.map((a) => `${a.file.name}:${a.file.size}`));
      const next = [...attachments];
      for (const file of incoming) {
        const key = `${file.name}:${file.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push({ file, role: inferRole(file) });
        }
      }
      onChange(next);
    },
    [attachments, onChange],
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (disabled) return;
      addFiles(Array.from(e.dataTransfer.files));
    },
    [addFiles, disabled],
  );

  const updateRole = (index: number, role: AttachmentRole) => {
    const next = attachments.map((a, i) => (i === index ? { ...a, role } : a));
    onChange(next);
  };

  const removeFile = (index: number) => {
    onChange(attachments.filter((_, i) => i !== index));
  };

  return (
    <div className="space-y-3">
      {/* Drop zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={() => !disabled && inputRef.current?.click()}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-[6px] border border-dashed px-4 py-6 transition-colors",
          dragging ? "border-accent bg-panel-secondary" : "border-border bg-panel hover:border-border-strong",
          disabled && "pointer-events-none opacity-50",
        )}
      >
        <Upload className="h-5 w-5 text-muted-fg" strokeWidth={1.5} />
        <div className="text-center">
          <p className="text-[13px] font-medium text-fg">Drop files or click to browse</p>
          <p className="mt-0.5 text-[12px] text-muted-fg">PDF · DOCX · CSV · Parquet · JSON · SQL</p>
        </div>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.csv,.parquet,.json,.sql,.txt"
          className="hidden"
          onChange={(e) => { if (e.target.files) addFiles(Array.from(e.target.files)); }}
        />
      </div>

      {/* File list */}
      {attachments.length > 0 && (
        <div className="space-y-1.5">
          {attachments.map((att, i) => (
            <div key={`${att.file.name}-${i}`} className="flex items-center gap-2.5 rounded-[6px] border border-border bg-panel px-3 py-2">
              {fileIcon(att.file)}
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12.5px] font-medium text-fg">{att.file.name}</p>
                <p className="text-[11px] text-muted-fg">{formatBytes(att.file.size)}</p>
              </div>
              <select
                value={att.role}
                onChange={(e) => updateRole(i, e.target.value as AttachmentRole)}
                disabled={disabled}
                className="rounded-[4px] border border-border bg-panel-secondary px-2 py-1 text-[11.5px] text-fg-secondary focus:border-border-strong focus:outline-none"
              >
                {(Object.entries(ROLE_LABELS) as [AttachmentRole, string][]).map(([k, v]) => (
                  <option key={k} value={k}>{v}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => removeFile(i)}
                disabled={disabled}
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[4px] text-muted-fg hover:bg-panel-secondary hover:text-fg"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
