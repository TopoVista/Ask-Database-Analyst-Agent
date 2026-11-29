"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { useChatStore } from "@/stores/chatStore";
import { useStreamingQuery } from "@/hooks/useStreamingQuery";
import { usePdfQuery } from "@/hooks/usePdfQuery";
import { QueryInput, type InvestigationMode } from "./QueryInput";
import { MessageBubble } from "./MessageBubble";
import { ThinkingSteps } from "./ThinkingSteps";
import { ResultsPanel } from "@/components/results/ResultsPanel";
import { DocumentEvidencePanel } from "@/components/results/DocumentEvidencePanel";
import { PdfUploadButton } from "./PdfUploadButton";
import { ExecutiveOverviewGrid } from "./ExecutiveOverviewGrid";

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
          <ExecutiveOverviewGrid
            hasConnection={Boolean(activeConnectionId)}
            mode={mode}
            onModeChange={setMode}
            onSelectPrompt={setPromptValue}
            onOpenAttach={() => setAttachModalOpen(true)}
          />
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
