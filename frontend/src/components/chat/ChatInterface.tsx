"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronDown, PanelRightClose, PanelRightOpen } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { listInvestigations } from "@/lib/api";
import { useChatStore } from "@/stores/chatStore";
import { useStreamingQuery } from "@/hooks/useStreamingQuery";
import { usePdfQuery } from "@/hooks/usePdfQuery";
import { QueryInput, type InvestigationMode } from "./QueryInput";
import { MessageBubble } from "./MessageBubble";
import { ThinkingSteps } from "./ThinkingSteps";
import { ResultsPanel } from "@/components/results/ResultsPanel";
import { DocumentEvidencePanel } from "@/components/results/DocumentEvidencePanel";
import { PdfUploadButton } from "./PdfUploadButton";
import { CapabilityStatusPanel } from "@/components/investigation/CapabilityStatusPanel";
import { ArtifactViewer } from "@/components/investigation/ArtifactViewer";
import { InvestigationReport } from "@/components/investigation/InvestigationReport";
import { DocumentAttachmentsPanel } from "@/components/investigation/DocumentAttachmentsPanel";
import { ReplayConfirmationCard } from "./ReplayConfirmationCard";
import { CapabilityRoutePanel } from "./CapabilityRoutePanel";
import { PluginRecommendationPanel } from "./PluginRecommendationPanel";
import { SpecialistActivityPanel } from "./SpecialistActivityPanel";
import { formatDate } from "@/lib/utils";

const STARTER_PROMPTS = [
  { title: "Explain a revenue change", prompt: "Why did revenue change compared to the previous period?" },
  { title: "Verify a report", prompt: "Verify the numerical claims and metrics reported in the attached document." },
  { title: "Compare datasets", prompt: "Help compare two dataset versions and identify what changed. Tell me which inputs are needed." },
  { title: "Investigate a metric discrepancy", prompt: "Investigate which data or metric definition changed. Propose a historical replay if appropriate." },
];

export function ChatInterface() {
  const router = useRouter();
  const { messages, addMessage, activeConnectionId } = useChatStore();
  const { getToken, isLoaded, userId } = useAuth();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const [attachModalOpen, setAttachModalOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [promptValue, setPromptValue] = useState("");
  const [attachments, setAttachments] = useState<File[]>([]);
  const [activeRunKind, setActiveRunKind] = useState<"document" | "query" | null>(null);

  const recentInvestigations = useQuery({
    queryKey: ["investigations", "recent"],
    queryFn: async () => listInvestigations(await getToken()),
    enabled: isLoaded && Boolean(userId) && messages.length === 0,
    retry: false,
  });

  const {
    runQuery,
    isStreaming: isQueryStreaming,
    currentSteps: querySteps,
    currentResults: queryResults,
    currentDashboard: queryDashboard,
    capabilityRoutes,
    pluginRecommendations,
    specialistCoverage,
    replayCandidate,
    isSubmittingReplay,
    replaySubmissionError,
    confirmReplayCandidate,
  } = useStreamingQuery();
  const {
    runPdfQuery,
    isStreaming: isPdfStreaming,
    currentSteps: pdfSteps,
    currentResults: pdfResults,
    currentDashboard: pdfDashboard,
    documentParsed,
    attachmentsParsed,
    specialistCoverage: documentSpecialistCoverage,
    businessContext,
    capabilities,
    artifacts,
    investigationReport,
  } = usePdfQuery();

  const isStreaming = isQueryStreaming || isPdfStreaming;
  const currentSteps = isPdfStreaming ? pdfSteps : querySteps;
  const currentResults = isPdfStreaming ? pdfResults : queryResults;
  const currentDashboard = isPdfStreaming ? pdfDashboard : queryDashboard;

  useEffect(() => {
    if (!autoScroll || !shouldStickRef.current) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, currentSteps, currentResults, currentDashboard, capabilities, artifacts, investigationReport, autoScroll]);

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

  const handleSubmit = async (
    question: string,
    submittedFiles: File[],
    selectedMode: InvestigationMode,
  ) => {
    if (submittedFiles.length > 0) {
      setActiveRunKind("document");
      setAttachments([]);
      await runPdfQuery(submittedFiles, activeConnectionId, question || null, selectedMode);
      return;
    }

    if (!activeConnectionId) {
      addMessage({
        role: "assistant",
        content:
          "No database connection or file is attached. Select a database in the header or attach a PDF/CSV/Parquet document to start.",
        isError: true,
      });
      return;
    }

    setActiveRunKind("query");
    await runQuery(question, activeConnectionId!);
  };

  const isEmpty = messages.length === 0;
  const recentItems = (recentInvestigations.data ?? []).slice(0, 4);
  const hasInspectorContent = Boolean(businessContext || documentParsed);
  const hasInvestigationArtifacts = capabilities.length > 0 || artifacts.length > 0 || Boolean(investigationReport);
  const visibleSpecialistCoverage = activeRunKind === "document" ? documentSpecialistCoverage : specialistCoverage;
  const handleConfirmReplay = async () => {
    const replay = await confirmReplayCandidate();
    if (replay?.replay_id) {
      router.push(`/replay?replay=${encodeURIComponent(replay.replay_id)}`);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {isEmpty ? (
        /* Restrained investigation launcher: heading + prominent composer + compact workflows */
        <div
          ref={scrollContainerRef}
          className="min-h-0 flex-1 overflow-y-auto px-4 py-8 md:px-8 lg:px-12"
        >
          <div className="mx-auto max-w-3xl space-y-8">
            <header className="space-y-2">
              <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-fg sm:text-[32px]">
                What changed, and why?
              </h1>
              <p className="text-[14.5px] leading-6 text-fg-secondary">
                Investigate a business problem using your data and documents.
              </p>
            </header>

            <section aria-label="Investigation composer" className="space-y-3">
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
                mode="auto"
                onAttachClick={() => setAttachModalOpen(true)}
                attachActive={attachModalOpen}
              />

              {!activeConnectionId && attachments.length === 0 && (
                <p className="text-[12.5px] text-muted-fg">
                  No database is selected. Attach a PDF, CSV, or Parquet file for document analysis, or{" "}
                  <Link href="/connections" className="text-accent underline underline-offset-4 hover:text-accent-strong">
                    add a database connection
                  </Link>
                  .
                </p>
              )}
            </section>

            <section aria-label="Starter prompts" className="space-y-3">
              <h2 className="text-[12px] font-medium text-muted-fg">Try asking</h2>
              <div className="flex flex-wrap gap-2">
                {STARTER_PROMPTS.map((starter) => (
                  <button key={starter.title} type="button" onClick={() => setPromptValue(starter.prompt)}
                    className="min-h-10 rounded-lg border border-border bg-panel px-3 py-2 text-left text-[13px] font-medium text-fg-secondary hover:border-border-strong hover:text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                    {starter.title}
                  </button>
                ))}
              </div>
              <p className="text-[12px] leading-5 text-muted-fg">Suggestions fill your draft. Some investigations need historical versions, additional inputs, or confirmation in the relevant workbench.</p>
            </section>

            {/* Real recent investigations (shown only when present) */}
            {recentItems.length > 0 && (
              <section aria-label="Recent investigations" className="space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-[12px] font-medium text-muted-fg">Recent investigations</h2>
                  <Link href="/investigations" className="text-[12px] text-accent hover:underline">
                    View all
                  </Link>
                </div>
                <div className="divide-y divide-border rounded-[6px] border border-border bg-panel">
                  {recentItems.map((inv) => (
                    <Link
                      key={inv.id}
                      href={`/investigations/${inv.id}`}
                      className="flex items-center justify-between gap-4 px-4 py-2.5 text-[13px] transition-colors hover:bg-panel-secondary"
                    >
                      <span className="truncate font-medium text-fg">{inv.title}</span>
                      <span className="shrink-0 font-mono text-[11px] text-muted-fg">
                        {inv.status} Â· {formatDate(inv.created_at)}
                      </span>
                    </Link>
                  ))}
                </div>
              </section>
            )}
          </div>
        </div>
      ) : (
        /* Active investigation workspace: central canvas + optional collapsible evidence inspector */
        <>
          <div className="flex min-h-0 flex-1 overflow-hidden">
            <div
              ref={scrollContainerRef}
              className="min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-6 lg:px-8"
            >
              <div className="mx-auto max-w-4xl space-y-5">
                {hasInspectorContent && (
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={() => setInspectorOpen((v) => !v)}
                      className="inline-flex items-center gap-1.5 rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] text-fg-secondary hover:border-border-strong hover:text-fg"
                    >
                      {inspectorOpen ? (
                        <>
                          <PanelRightClose className="h-3.5 w-3.5" />
                          Hide evidence inspector
                        </>
                      ) : (
                        <>
                          <PanelRightOpen className="h-3.5 w-3.5" />
                          Show evidence inspector
                        </>
                      )}
                    </button>
                  </div>
                )}

                <div className="space-y-4">
                  {messages.map((message) => (
                    <MessageBubble key={message.id} message={message} />
                  ))}
                </div>

                {isStreaming && <ThinkingSteps steps={currentSteps} />}

                <SpecialistActivityPanel specialists={visibleSpecialistCoverage} isStreaming={isStreaming} />

                {replayCandidate && (
                  <ReplayConfirmationCard
                    candidate={replayCandidate}
                    isSubmitting={isSubmittingReplay}
                    error={replaySubmissionError}
                    onConfirm={handleConfirmReplay}
                  />
                )}

                {capabilityRoutes.length > 0 && <CapabilityRoutePanel routes={capabilityRoutes} />}

                <PluginRecommendationPanel
                  recommendations={pluginRecommendations}
                  onOpenPlugins={() => window.dispatchEvent(new Event("metrictrace:open-plugins"))}
                />

                {/* Investigation workspace: capability plan + artifacts + report */}
                {hasInvestigationArtifacts && (
                  <div className="space-y-4">
                    {/* Capability Status Panel */}
                    {capabilities.length > 0 && (
                      <CapabilityStatusPanel capabilities={capabilities} />
                    )}

                    {/* Analytical Artifact Viewers */}
                    {artifacts.length > 0 && (
                      <div className="space-y-3">
                        {artifacts.map((artifact, i) => (
                          <ArtifactViewer key={`${artifact.kind}-${i}`} artifact={artifact} index={i} />
                        ))}
                      </div>
                    )}

                    {/* Investigation Report */}
                    {investigationReport && (
                      <div className="rounded-[6px] border border-border bg-panel p-4">
                        <InvestigationReport report={investigationReport} />
                      </div>
                    )}
                  </div>
                )}

                {hasInspectorContent && inspectorOpen && businessContext && (
                  <div className="xl:hidden">
                    <DocumentEvidencePanel
                      businessContext={businessContext}
                      filename={documentParsed?.filename}
                      warnings={documentParsed?.warnings}
                    />
                  </div>
                )}

                {attachmentsParsed.length > 0 && <DocumentAttachmentsPanel attachments={attachmentsParsed} />}

                {currentResults && (
                  <ResultsPanel results={currentResults} dashboard={currentDashboard} />
                )}

                {isStreaming && !autoScroll && (
                  <div className="sticky bottom-4 flex justify-center">
                    <button
                      type="button"
                      onClick={() => {
                        shouldStickRef.current = true;
                        setAutoScroll(true);
                        messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
                      }}
                      className="inline-flex items-center gap-1.5 rounded-[4px] border border-border-strong bg-panel px-3 py-1.5 text-[12px] text-fg shadow-overlay"
                    >
                      <ChevronDown className="h-3.5 w-3.5" />
                      Jump to latest
                    </button>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            </div>

            {hasInspectorContent && inspectorOpen && businessContext && (
              <aside
                aria-label="Evidence inspector"
                className="no-print hidden w-96 shrink-0 overflow-y-auto border-l border-border bg-bg-nav p-4 xl:block"
              >
                <DocumentEvidencePanel
                  businessContext={businessContext}
                  filename={documentParsed?.filename}
                  warnings={documentParsed?.warnings}
                />
              </aside>
            )}
          </div>

          <div className="no-print shrink-0 border-t border-border bg-bg-nav px-4 py-3 md:px-6 lg:px-8">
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
                mode="auto"
                onAttachClick={() => setAttachModalOpen(true)}
                attachActive={attachModalOpen}
              />
            </div>
          </div>
        </>
      )}

      {attachModalOpen && (
        <PdfUploadButton
          onAttach={(files) => {
            handleAddAttachments(files);
            setAttachModalOpen(false);
          }}
          existingFiles={attachments}
          isStreaming={isStreaming}
          onClose={() => setAttachModalOpen(false)}
        />
      )}
    </div>
  );
}
