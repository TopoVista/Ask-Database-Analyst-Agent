"use client";

import { AlertTriangle, CheckCircle2, FileText, Table2 } from "lucide-react";

export type ParsedAttachment = {
  document_id: string;
  filename: string;
  file_type: string;
  byte_size: number;
  page_count: number;
  role: string;
  extraction_status: string;
  readiness_status: string;
  warnings: string[];
};

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentAttachmentsPanel({ attachments }: { attachments: ParsedAttachment[] }) {
  if (!attachments.length) return null;

  return (
    <section aria-labelledby="parsed-attachments-title" className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-start gap-3 border-b border-border px-4 py-3">
        <FileText className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
        <div>
          <h2 id="parsed-attachments-title" className="text-sm font-semibold text-fg">Evidence attached to this investigation</h2>
          <p className="mt-0.5 text-xs leading-5 text-muted-fg">Only these parsed files are used as document or dataset evidence for this run.</p>
        </div>
      </div>
      <ul className="divide-y divide-border" role="list">
        {attachments.map((attachment) => {
          const tabular = attachment.file_type === "csv" || attachment.file_type === "parquet";
          const ready = attachment.readiness_status === "ready";
          return (
            <li key={attachment.document_id} className="flex items-start gap-3 px-4 py-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[5px] border border-border bg-panel-secondary text-accent">
                {tabular ? <Table2 className="h-4 w-4" aria-hidden="true" /> : <FileText className="h-4 w-4" aria-hidden="true" />}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <p className="truncate text-sm font-medium text-fg">{attachment.filename}</p>
                  <span className="rounded-[3px] border border-border bg-panel-secondary px-1.5 py-0.5 text-[10.5px] text-muted-fg">{attachment.role}</span>
                  <span className={`inline-flex items-center gap-1 text-[11px] ${ready ? "text-success" : "text-warning"}`}>
                    {ready ? <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> : <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />}
                    {ready ? "Ready" : attachment.readiness_status}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-muted-fg">
                  {attachment.file_type.toUpperCase()} · {formatBytes(attachment.byte_size)} · {tabular ? "Tabular evidence" : `${attachment.page_count} page${attachment.page_count === 1 ? "" : "s"}`}
                </p>
                {attachment.warnings.length > 0 && <p className="mt-1.5 text-[11px] leading-4 text-warning">{attachment.warnings[0]}</p>}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
