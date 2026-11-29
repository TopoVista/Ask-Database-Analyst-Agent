"use client";

import type { Message } from "@/stores/chatStore";
import { cn } from "@/lib/utils";
import { RichTextMessage } from "./RichTextMessage";
import { Zap, User } from "lucide-react";

export function MessageBubble({ message }: { message: Message }) {
  const isUser = message.role === "user";

  return (
    <div className={cn("flex gap-3", isUser ? "flex-row-reverse" : "flex-row")}>
      {/* Avatar */}
      <div className={cn(
        "mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border",
        isUser
          ? "border-accent/30 bg-accent/15"
          : "border-blue/25 bg-blue/10"
      )}>
        {isUser
          ? <User className="h-3.5 w-3.5 text-accent" />
          : <Zap className="h-3.5 w-3.5 text-blue" />}
      </div>

      {/* Bubble */}
      <div
        className={cn(
          "max-w-[min(42rem,calc(100%-3rem))] rounded-2xl border px-5 py-4 shadow-card",
          isUser
            ? "rounded-tr-sm border-accent/18 bg-[linear-gradient(145deg,rgba(60,46,14,0.75),rgba(30,22,8,0.9))]"
            : "rounded-tl-sm border-white/8 bg-[rgba(14,19,36,0.92)]"
        )}
      >
        {/* Role label */}
        <div className="mb-2 flex items-center gap-2">
          <span className={cn(
            "text-[10px] font-semibold uppercase tracking-[0.22em]",
            isUser ? "text-accent/70" : "text-blue/70"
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
        {isUser || message.isError ? (
          <p className="whitespace-pre-wrap text-sm leading-7 text-fg/90">
            {message.content || (message.isStreaming ? "…" : "")}
          </p>
        ) : (
          <RichTextMessage text={message.content || (message.isStreaming ? "…" : "")} />
        )}
      </div>
    </div>
  );
}
