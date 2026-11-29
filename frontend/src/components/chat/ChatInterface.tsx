"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight, Database, ScrollText, Sparkles,
  TrendingUp, AlertCircle, Zap, ChevronDown,
} from "lucide-react";
import { useChatStore } from "@/stores/chatStore";
import { useStreamingQuery } from "@/hooks/useStreamingQuery";
import { QueryInput } from "./QueryInput";
import { MessageBubble } from "./MessageBubble";
import { ThinkingSteps } from "./ThinkingSteps";
import { ResultsPanel } from "@/components/results/ResultsPanel";

/* ─── Static prompt examples ─────────────────────────────────────── */

const EXAMPLE_QUERIES = [
  { text: "Why did profit drop last month?",          icon: TrendingUp,  color: "text-accent",  bg: "bg-accent/8",  border: "border-accent/20"  },
  { text: "Which products have the highest return rate?", icon: AlertCircle, color: "text-blue",    bg: "bg-blue/8",    border: "border-blue/20"    },
  { text: "What if we increase prices by 10%?",       icon: Sparkles,    color: "text-purple",  bg: "bg-purple/8",  border: "border-purple/20"  },
  { text: "Show me anomalies in this week's orders",  icon: Database,    color: "text-success", bg: "bg-success/8", border: "border-success/20" },
];

const PROMISE_POINTS = [
  {
    title: "Schema-aware",
    description: "Reads table structure before writing a single line of SQL.",
    icon: Database,
    color: "text-blue",
    bg: "bg-blue/10",
    border: "border-blue/20",
  },
  {
    title: "Fully traceable",
    description: "Every answer carries its reasoning chain and query evidence.",
    icon: ScrollText,
    color: "text-purple",
    bg: "bg-purple/10",
    border: "border-purple/20",
  },
  {
    title: "Business narrative",
    description: "Results translated into language operators can act on.",
    icon: Sparkles,
    color: "text-accent",
    bg: "bg-accent/10",
    border: "border-accent/20",
  },
];

/* ─── Component ───────────────────────────────────────────────────── */

export function ChatInterface() {
  const { messages, addMessage, activeConnectionId } = useChatStore();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const { runQuery, isStreaming, currentSteps, currentResults, currentDashboard } = useStreamingQuery();

  useEffect(() => {
    if (!autoScroll || !shouldStickRef.current) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, currentSteps, currentResults, currentDashboard, autoScroll]);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const onScroll = () => {
      const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
      const near = dist < 120;
      shouldStickRef.current = near;
      setAutoScroll(near);
    };
    onScroll();
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, [messages, currentSteps, currentResults]);

  const handleSubmit = async (question: string) => {
    if (!activeConnectionId) return;
    shouldStickRef.current = true;
    setAutoScroll(true);
    addMessage({ role: "user", content: question });
    await runQuery(question, activeConnectionId);
  };

  const isEmpty = messages.length === 0;

  return (
    <div className="flex h-full flex-col">
      <div
        ref={scrollContainerRef}
        className="flex-1 overflow-y-auto px-4 py-6 md:px-6 lg:px-8"
      >

        {/* ── Empty state ─────────────────────────────────── */}
        {isEmpty && (
          <div className="mx-auto flex min-h-[calc(100vh-14rem)] max-w-5xl flex-col items-center justify-center">
            {/* Hero heading */}
            <div className="mb-10 text-center">
              <div className="mb-5 inline-flex items-center justify-center">
                <div className="relative">
                  <div className="flex h-16 w-16 items-center justify-center rounded-2xl border border-accent/30 bg-accent/15 shadow-glow-accent">
                    <Zap className="h-7 w-7 text-accent" />
                  </div>
                  <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-success text-[8px] font-bold text-white shadow-glow-green">
                    ✓
                  </span>
                </div>
              </div>
              <h1 className="text-3xl font-semibold text-fg md:text-4xl">
                What do you want to know?
              </h1>
              <p className="mx-auto mt-3 max-w-md text-base text-fg/55">
                Ask a business question. MetricTrace inspects your schema, runs the SQL,
                and returns a narrative grounded in evidence.
              </p>
            </div>

            {/* Example query cards */}
            <div className="mb-8 grid w-full max-w-3xl gap-3 sm:grid-cols-2">
              {EXAMPLE_QUERIES.map(({ text, icon: Icon, color, bg, border }) => (
                <button
                  key={text}
                  onClick={() => handleSubmit(text)}
                  disabled={!activeConnectionId}
                  className={`group flex items-center gap-3 rounded-2xl border ${border} ${bg} px-4 py-4 text-left transition-all hover:scale-[1.01] hover:shadow-card disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${border} ${bg}`}>
                    <Icon className={`h-4 w-4 ${color}`} />
                  </div>
                  <span className="flex-1 text-sm leading-6 text-fg/85">{text}</span>
                  <ArrowUpRight className={`h-4 w-4 shrink-0 ${color} opacity-0 transition group-hover:opacity-100`} />
                </button>
              ))}
            </div>

            {/* Promise points */}
            <div className="grid w-full max-w-3xl grid-cols-3 gap-3">
              {PROMISE_POINTS.map(({ title, description, icon: Icon, color, bg, border }) => (
                <div
                  key={title}
                  className={`rounded-2xl border ${border} ${bg} p-4`}
                >
                  <div className={`mb-3 flex h-8 w-8 items-center justify-center rounded-lg border ${border} bg-black/20`}>
                    <Icon className={`h-3.5 w-3.5 ${color}`} />
                  </div>
                  <p className="text-[13px] font-semibold text-fg">{title}</p>
                  <p className="mt-1 text-xs leading-5 text-fg/55">{description}</p>
                </div>
              ))}
            </div>

            {/* No connection warning */}
            {!activeConnectionId && (
              <div className="mt-8 flex items-center gap-3 rounded-2xl border border-warning/20 bg-warning/8 px-5 py-4">
                <AlertCircle className="h-4 w-4 shrink-0 text-warning" />
                <p className="text-sm text-fg/75">
                  Connect a database first — go to{" "}
                  <a href="/connections" className="font-medium text-warning underline underline-offset-2">Connections</a>{" "}
                  to get started.
                </p>
              </div>
            )}
          </div>
        )}

        {/* ── Active conversation ──────────────────────────── */}
        {!isEmpty && (
          <div className="mx-auto max-w-4xl space-y-4">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
          </div>
        )}

        {/* Streaming state */}
        <div className="mx-auto mt-4 max-w-4xl space-y-4">
          {isStreaming && <ThinkingSteps steps={currentSteps} />}
          {currentResults && (
            <ResultsPanel results={currentResults} dashboard={currentDashboard} />
          )}
        </div>

        {/* Jump-to-bottom pill */}
        {isStreaming && !autoScroll && (
          <div className="sticky bottom-4 mt-4 flex justify-center">
            <button
              onClick={() => {
                shouldStickRef.current = true;
                setAutoScroll(true);
                messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
              }}
              className="inline-flex items-center gap-2 rounded-full border border-white/14 bg-[rgba(10,15,28,0.96)] px-4 py-2 text-xs text-fg shadow-card backdrop-blur transition hover:border-white/20"
            >
              <ChevronDown className="h-3.5 w-3.5" />
              Jump to latest
            </button>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* ── Input bar ───────────────────────────────────────── */}
      <div className="border-t border-white/8 bg-[rgba(8,12,24,0.88)] px-4 py-4 backdrop-blur-2xl md:px-6 lg:px-8">
        <div className="mx-auto max-w-4xl">
          <QueryInput
            onSubmit={handleSubmit}
            disabled={isStreaming || !activeConnectionId}
            placeholder={
              !activeConnectionId
                ? "Connect a database first…"
                : "Ask a business question…"
            }
          />
        </div>
      </div>
    </div>
  );
}
