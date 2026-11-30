"use client";
import { useState } from "react";
import { AlertTriangle, ChevronDown, RefreshCw, Paperclip, ArrowRight } from "lucide-react";

export interface ErrorInfo {
  title: string;
  userMessage: string;
  recovery?: Array<{ action: string; label: string }>;
  technical?: string;
}

interface Props {
  error: ErrorInfo;
  onRetry?: () => void;
  onRemoveAttachment?: () => void;
  onContinueWithout?: () => void;
  onDismiss?: () => void;
}

export function ErrorBanner({ error, onRetry, onRemoveAttachment, onContinueWithout, onDismiss }: Props) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="rounded-[6px] border border-danger/40 bg-danger/5 p-4">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" strokeWidth={1.5} />
        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="text-[13px] font-semibold text-fg">{error.title}</p>
          <p className="text-[12.5px] leading-5 text-fg-secondary">{error.userMessage}</p>

          {/* Recovery actions */}
          {(onRetry || onRemoveAttachment || onContinueWithout) && (
            <div className="flex flex-wrap gap-2 pt-1">
              {onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="inline-flex items-center gap-1.5 rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] text-fg-secondary transition hover:border-border-strong hover:text-fg"
                >
                  <RefreshCw className="h-3 w-3" />
                  Retry
                </button>
              )}
              {onRemoveAttachment && (
                <button
                  type="button"
                  onClick={onRemoveAttachment}
                  className="inline-flex items-center gap-1.5 rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] text-fg-secondary transition hover:border-border-strong hover:text-fg"
                >
                  <Paperclip className="h-3 w-3" />
                  Remove attachment
                </button>
              )}
              {onContinueWithout && (
                <button
                  type="button"
                  onClick={onContinueWithout}
                  className="inline-flex items-center gap-1.5 rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] text-fg-secondary transition hover:border-border-strong hover:text-fg"
                >
                  <ArrowRight className="h-3 w-3" />
                  Continue without document
                </button>
              )}
            </div>
          )}

          {/* Technical details */}
          {error.technical && (
            <div>
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                className="inline-flex items-center gap-1 text-[11.5px] text-muted-fg hover:text-fg"
              >
                <ChevronDown className={`h-3 w-3 transition-transform ${expanded ? "rotate-180" : ""}`} />
                Technical details
              </button>
              {expanded && (
                <pre className="mt-2 overflow-x-auto rounded-[4px] bg-panel-secondary p-2 font-mono text-[11px] text-muted-fg">
                  {error.technical}
                </pre>
              )}
            </div>
          )}
        </div>

        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            className="shrink-0 text-muted-fg hover:text-fg"
            aria-label="Dismiss error"
          >
            ×
          </button>
        )}
      </div>
    </div>
  );
}
