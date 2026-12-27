"use client";

import type { Message } from "@/stores/chatStore";
import { cn } from "@/lib/utils";
import { RichTextMessage } from "./RichTextMessage";
import { DatasetAnalysisEvidence } from "./DatasetAnalysisDesk";
import { Activity, User } from "lucide-react";

export function MessageBubble({ message }: { message: Message }) {
  const isUser = message.role === "user";

  return (
    <div className={cn("mt-message flex gap-3", isUser ? "flex-row-reverse" : "flex-row")}>
      {/* Avatar */}
      <div className={cn(
        "mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] border",
        isUser
          ? "border-accent/30 bg-accent/15"
          : "border-blue/25 bg-blue/10"
      )}>
        {isUser
          ? <User className="h-3.5 w-3.5 text-accent" />
          : <Activity className="h-3.5 w-3.5 text-blue" />}
      </div>

      {/* Bubble */}
      <div
        className={cn(
          "max-w-[min(42rem,calc(100%-3rem))] min-w-0 break-words rounded-[6px] border px-4 py-3",
          isUser
            ? "mt-user-bubble border-border bg-panel-secondary"
            : "mt-answer-bubble border-transparent bg-transparent"
        )}
      >
        {/* Role label */}
        <div className="mb-2 flex items-center gap-2">
          <span className={cn(
            "text-xs font-semibold",
            isUser ? "text-muted-fg" : "text-fg"
          )}>
            {isUser ? "You" : "MetricTrace"}
          </span>
          {message.isStreaming && (
            <span className="inline-flex items-center gap-1 text-[10px] text-blue/60">
              <span className="h-1 w-1 animate-pulse rounded-full bg-blue" />
              thinking
            </span>
          )}
          {message.isError && (
            <span className="text-[10px] text-danger">error</span>
          )}
        </div>

        {/* Content */}
        {isUser || message.isError || message.plainText ? (
          <p className="whitespace-pre-wrap text-sm leading-7 text-fg/90">
            {message.content || (message.isStreaming ? "…" : "")}
          </p>
        ) : (
          <RichTextMessage text={message.content || (message.isStreaming ? "…" : "")} />
        )}
        {!isUser && message.datasetAnalysis && <DatasetAnalysisEvidence result={message.datasetAnalysis} />}
      </div>
    </div>
  );
}
