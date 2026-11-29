"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle, ChevronDown, TrendingUp, Database, FileCheck2,
  GitCompareArrows, ShieldCheck, Siren, ArrowRight, FileText, CheckCircle2,
} from "lucide-react";
import { useChatStore } from "@/stores/chatStore";
import { useStreamingQuery } from "@/hooks/useStreamingQuery";
import { usePdfQuery } from "@/hooks/usePdfQuery";
import { QueryInput, type InvestigationMode } from "./QueryInput";
import { MessageBubble } from "./MessageBubble";
import { ThinkingSteps } from "./ThinkingSteps";
import { ResultsPanel } from "@/components/results/ResultsPanel";
import { DocumentEvidencePanel } from "@/components/results/DocumentEvidencePanel";
import { PdfUploadButton } from "./PdfUploadButton";
import { cn } from "@/lib/utils";

const STARTER_WORKFLOWS = [
  {
    title: "Investigate why a metric changed",
    desc: "Diagnose revenue, margin, or volume shifts across time and segments.",
    prompt: "Why did revenue change compared to the previous period?",
    icon: TrendingUp,
    color: "text-accent",
    border: "border-accent/20 bg-accent/[0.06]",
    action: "prefill" as const,
  },
  {
    title: "Verify a business report",
    desc: "Upload a PDF report to extract claims and cross-check numbers.",
    prompt: "Verify the numerical claims and metrics reported in this document.",
    icon: FileCheck2,
    color: "text-blue",
    border: "border-blue/20 bg-blue/[0.06]",
    action: "attach" as const,
  },
  {
    title: "Compare two datasets",
    desc: "Inspect row-level adds, removals, and schema drift between snapshots.",
    href: "/dataset-diff",
    icon: GitCompareArrows,
    color: "text-purple",
    border: "border-purple/20 bg-purple/[0.06]",
    action: "link" as const,
  },
  {
    title: "Audit a SQL change",
    desc: "Gate a candidate query against baseline metrics and data contracts.",
    href: "/sql-regression",
    icon: ShieldCheck,
    color: "text-success",
    border: "border-success/20 bg-success/[0.06]",
    action: "link" as const,
  },
  {
    title: "Replay historical versions",
    desc: "Separate data drift from metric-definition drift in Replay Lab.",
    href: "/replay",
    icon: Database,
    color: "text-purple",
    border: "border-purple/20 bg-purple/[0.06]",
    action: "link" as const,
  },
  {
    title: "Investigate a production incident",
    desc: "Review open contract violations, shadow failures, and root evidence.",
    href: "/incidents",
    icon: Siren,
    color: "text-warning",
    border: "border-warning/20 bg-warning/[0.06]",
    action: "link" as const,
  },
];

export function ChatInterface() {
  const { messages, addMessage, activeConnectionId } = useChatStore();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const [attachModalOpen, setAttachModalOpen] = useState(false);
  const [promptValue, setPromptValue] = useState("");
  const [attachments, setAttachments] = useState<File[]>([]);
  const [mode, setMode] = useState<InvestigationMode>("auto");

  const {
    runQuery,
    isStreaming: isQueryStreaming,
    currentSteps: querySteps,
    currentResults: queryResults,
    currentDashboard: queryDashboard,
  } = useStreamingQuery();
  const {
    runPdfQuery,
    isStreaming: isPdfStreaming,
    currentSteps: pdfSteps,
    currentResults: pdfResults,
    currentDashboard: pdfDashboard,
    documentParsed,
    businessContext,
  } = usePdfQuery();

  const isStreaming = isQueryStreaming || isPdfStreaming;
  const currentSteps = isPdfStreaming ? pdfSteps : querySteps;
  const currentResults = isPdfStreaming ? pdfResults : queryResults;
  const currentDashboard = isPdfStreaming ? pdfDashboard : queryDashboard;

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

  const handleAddAttachments = (incoming: File[]) => {
    setAttachments((prev) => {
      const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
      const next = [...prev];
      for (const file of incoming) {
        const key = `${file.name}:${file.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(file);
        }
      }
      return next;
    });
  };

  const handleSubmit = async (question: string, files: File[], selectedMode: InvestigationMode) => {
    shouldStickRef.current = true;
    setAutoScroll(true);

    const pdfFile = files.find((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (pdfFile) {
      setAttachments([]);
      await runPdfQuery(pdfFile, activeConnectionId, question || null, selectedMode);
      return;
    }

    if (files.length > 0 && !activeConnectionId) {
      const summary = files.map((f) => `${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)`).join(", ");
      addMessage({
        role: "user",
        content: question ? `${question}\n\nAttachments: ${summary}` : `Attachments: ${summary}`,
      });
      addMessage({
        role: "assistant",
        content:
          `Received ${summary}. Upload tabular datasets on the [Datasets](/datasets) page to register and profile them with DuckDB, or attach a PDF report here for document intelligence.`,
      });
      setAttachments([]);
      return;
    }

    if (!activeConnectionId || !question) return;
    setAttachments([]);
    addMessage({ role: "user", content: question });
    await runQuery(question, activeConnectionId);
  };

  const isEmpty = messages.length === 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Scrollable investigation body */}
      <div
        ref={scrollContainerRef}
        className="min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-6 lg:px-8"
      >
        {isEmpty && (
          <div className="mx-auto flex max-w-5xl flex-col gap-5 pb-4">
            {/* Compact investigation-oriented launcher header */}
            <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-accent/25 bg-accent/10 px-3 py-1">
                  <span className="h-1.5 w-1.5 rounded-full bg-accent" />
                  <span className="text-[11px] font-medium text-accent">
                    Understand → Plan → Execute → Verify → Explain → Monitor
                  </span>
                </div>
                <h1 className="text-2xl font-semibold text-fg sm:text-3xl">
                  Start a business investigation
                </h1>
                <p className="mt-1 max-w-2xl text-sm text-fg/65">
                  Ask a natural-language question, attach a business PDF or dataset, or query your connected database with verifiable evidence.
                </p>
              </div>
            </div>

            {/* Real capability readiness indicators (no fake stats) */}
            <div className="grid gap-2.5 sm:grid-cols-3">
              <div className="flex items-center gap-3 rounded-xl border border-white/8 bg-[rgba(14,19,36,0.85)] px-3.5 py-2.5">
                <FileText className="h-4 w-4 shrink-0 text-blue" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-fg">Document Intelligence</p>
                  <p className="truncate text-[11px] text-success">Ready · Document-only supported</p>
                </div>
              </div>
              <div className="flex items-center gap-3 rounded-xl border border-white/8 bg-[rgba(14,19,36,0.85)] px-3.5 py-2.5">
                <Database className="h-4 w-4 shrink-0 text-accent" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-fg">Database SQL Analyst</p>
                  <p className={cn("truncate text-[11px]", activeConnectionId ? "text-success" : "text-muted-fg")}>
                    {activeConnectionId ? "Authorized connection active" : "Optional · Connect DB for live SQL"}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3 rounded-xl border border-white/8 bg-[rgba(14,19,36,0.85)] px-3.5 py-2.5">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-purple" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-fg">Deterministic Verification</p>
                  <p className="truncate text-[11px] text-fg/70">Replay · Diff · Contracts · Receipts</p>
                </div>
              </div>
            </div>

            {/* Starter workflows */}
            <div>
              <p className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.2em] text-muted-fg/70">
                Starter workflows
              </p>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {STARTER_WORKFLOWS.map((wf) => {
                  const Icon = wf.icon;
                  if (wf.action === "link" && wf.href) {
                    return (
                      <Link
                        key={wf.title}
                        href={wf.href}
                        className={cn(
                          "group flex flex-col justify-between rounded-2xl border p-3.5 text-left transition hover:border-white/20 hover:bg-white/[0.04]",
                          wf.border,
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <Icon className={cn("h-4 w-4 shrink-0", wf.color)} />
                          <ArrowRight className="h-3.5 w-3.5 text-muted-fg opacity-0 transition group-hover:opacity-100" />
                        </div>
                        <div className="mt-2.5">
                          <p className="text-sm font-medium text-fg">{wf.title}</p>
                          <p className="mt-0.5 text-xs leading-relaxed text-fg/60">{wf.desc}</p>
                        </div>
                      </Link>
                    );
                  }

                  return (
                    <button
                      key={wf.title}
                      type="button"
                      onClick={() => {
                        if (wf.prompt) setPromptValue(wf.prompt);
                        if (wf.action === "attach") setAttachModalOpen(true);
                      }}
                      className={cn(
                        "group flex flex-col justify-between rounded-2xl border p-3.5 text-left transition hover:border-white/20 hover:bg-white/[0.04]",
                        wf.border,
                      )}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <Icon className={cn("h-4 w-4 shrink-0", wf.color)} />
                        <ArrowRight className="h-3.5 w-3.5 text-muted-fg opacity-0 transition group-hover:opacity-100" />
                      </div>
                      <div className="mt-2.5">
                        <p className="text-sm font-medium text-fg">{wf.title}</p>
                        <p className="mt-0.5 text-xs leading-relaxed text-fg/60">{wf.desc}</p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {!activeConnectionId && (
              <div className="flex items-center gap-2.5 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-2.5 text-xs text-fg/75">
                <AlertCircle className="h-4 w-4 shrink-0 text-accent" />
                <span>
                  Running without a database? Attach a PDF report below for document-only investigation, or{" "}
                  <Link href="/connections" className="font-medium text-accent underline underline-offset-2">
                    connect a database
                  </Link>{" "}
                  for live SQL verification.
                </span>
              </div>
            )}
          </div>
        )}

        {/* Active conversation */}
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
          {businessContext && (
            <DocumentEvidencePanel
              businessContext={businessContext}
              filename={documentParsed?.filename}
              warnings={documentParsed?.warnings}
            />
          )}
          {currentResults && (
            <ResultsPanel results={currentResults} dashboard={currentDashboard} />
          )}
        </div>

        {/* Jump-to-bottom pill */}
        {isStreaming && !autoScroll && (
          <div className="sticky bottom-4 mt-4 flex justify-center">
            <button
              type="button"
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

      {/* Pinned unified multimodal composer */}
      <div className="no-print shrink-0 border-t border-white/8 bg-[rgba(8,12,24,0.92)] px-4 py-3 backdrop-blur-2xl md:px-6 lg:px-8">
        <div className="mx-auto max-w-4xl">
          <QueryInput
            value={promptValue}
            onChange={setPromptValue}
            onSubmit={handleSubmit}
            disabled={isStreaming}
            hasConnection={Boolean(activeConnectionId)}
            attachments={attachments}
            onAddAttachments={handleAddAttachments}
            onRemoveAttachment={(index) =>
              setAttachments((prev) => prev.filter((_, i) => i !== index))
            }
            mode={mode}
            onModeChange={setMode}
            onAttachClick={() => setAttachModalOpen(true)}
            attachActive={attachModalOpen}
          />
        </div>
      </div>

      {/* Unclipped modal dialog for file selection */}
      {attachModalOpen && (
        <PdfUploadButton
          existingFiles={attachments}
          onAttach={(files) => setAttachments(files)}
          isStreaming={isStreaming}
          onClose={() => setAttachModalOpen(false)}
        />
      )}
    </div>
  );
}
