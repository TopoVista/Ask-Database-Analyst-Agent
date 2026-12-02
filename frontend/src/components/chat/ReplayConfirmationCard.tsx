"use client";

import { Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { ChatReplayCandidate } from "@/hooks/useStreamingQuery";

interface ReplayConfirmationCardProps {
  candidate: ChatReplayCandidate;
  isSubmitting: boolean;
  error: string | null;
  onConfirm: () => void;
}

export function ReplayConfirmationCard({
  candidate,
  isSubmitting,
  error,
  onConfirm,
}: ReplayConfirmationCardProps) {
  return (
    <section
      aria-labelledby="chat-replay-confirmation-title"
      className="rounded-[6px] border border-border bg-panel p-4"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h2 id="chat-replay-confirmation-title" className="text-sm font-semibold text-fg">
            Historical replay is ready
          </h2>
          <p className="text-[12px] leading-5 text-fg-secondary">
            Compare the two latest immutable versions of {candidate.source_name} using the two latest definitions of {candidate.metric_name}.
          </p>
          <p className="text-[11px] leading-4 text-muted-fg">
            Starting this replay creates a durable four-cell evidence record. Review and confirm before it is queued.
          </p>
        </div>
        <Button type="button" size="sm" onClick={onConfirm} disabled={isSubmitting} className="shrink-0">
          <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
          {isSubmitting ? "Starting replay…" : "Start exact replay"}
        </Button>
      </div>
      {error && <p role="alert" className="mt-3 text-xs text-danger">{error}</p>}
    </section>
  );
}

