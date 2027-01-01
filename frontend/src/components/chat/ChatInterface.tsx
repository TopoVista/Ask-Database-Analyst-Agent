"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ChevronDown, PanelRightClose, PanelRightOpen } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { listInvestigations } from "@/lib/api";
import { consumeAskDraft } from "@/lib/askDraft";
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
import { CapabilityExplorer } from "./CapabilityExplorer";
import { SpecialistActivityPanel } from "./SpecialistActivityPanel";
import { formatDate } from "@/lib/utils";
import { classifyDriveChatIntent } from "@/lib/driveChat";
import { DatasetAnalysisDesk } from "./DatasetAnalysisDesk";
import { MonthlyReviewDesk } from "./MonthlyReviewDesk";
import { AskWorkspace } from "./AskWorkspace";
import type { TaskId } from "@/lib/askIntent.mjs";

const STARTER_WORKFLOWS = [
  {
    title: "Explain a metric change",
    detail: "Diagnose revenue, margin, or volume shifts across periods.",
    prompt: "Why did revenue change compared to the previous period?",
    action: "prompt" as const,
  },
  {
    title: "Verify a business report",
    detail: "Attach a PDF to extract page-cited claims and check numbers.",
    prompt: "Verify the numerical claims and metrics reported in this document.",
    action: "attach" as const,
  },
  {
    title: "Compare two datasets",
    detail: "Inspect row-level additions, removals, and schema drift.",
    href: "/dataset-diff",
    action: "link" as const,
  },
  {
    title: "Investigate a data discrepancy",
    detail: "Run four-way historical replay to separate data from definition drift.",
    href: "/replay",
    action: "link" as const,
  },
  {
    title: "Audit a SQL change",
    detail: "Gate candidate queries against baseline metrics and contracts.",
    href: "/sql-regression",
    action: "link" as const,
  },
];

export function ChatInterface({ initialTask }: { initialTask?: TaskId } = {}) {
  const { isLoaded, userId } = useAuth();
  if (!isLoaded || !userId) return <div className="ask-page"><section className="ask-intro" aria-labelledby="ask-gate-heading"><p className="ask-wordmark">MetricTrace / Investigator</p><h1 id="ask-gate-heading">Continue your investigation</h1><p className="ask-lead">Sign in to select authorized evidence and retain an investigation.</p><div className="ask-gate"><div><h2>Sign in to your workspace</h2><p>Private data remains unavailable until your session is authorized. After sign-in, paste your copied question into Ask or enter it again. No anonymous question is saved.</p><Link className="ask-primary" href="/sign-in">Sign in <ArrowRight size={15}/></Link><Link className="ask-secondary" href="/kpi-review">Try local example</Link></div></div></section></div>;
  return <OwnerChat key={userId} initialTask={initialTask}/>;
}
function OwnerChat({ initialTask }: { initialTask?: TaskId }) {
  const router = useRouter();
  const { messages: storedMessages, addMessage, activeConnectionId, currentSessionId, sessionOwnerId, activeProjectId } = useChatStore();
  const { getToken, isLoaded, userId } = useAuth();
  const ownerId = isLoaded ? userId ?? null : null;
  const ownerRef = useRef<string | null>(null);
  ownerRef.current = ownerId;
  const datasetScopeCurrent = () => ownerId !== null && ownerRef.current === ownerId && useChatStore.getState().currentSessionId === currentSessionId;
  // Owner-scoped result transcripts belong to the account that explicitly requested them.
  const sessionScopeReady = Boolean(ownerId && sessionOwnerId === ownerId);
  const messages = useMemo(() => sessionScopeReady ? storedMessages.filter((message) => !message.scopeOwnerId || message.scopeOwnerId === ownerId) : [], [sessionScopeReady, storedMessages, ownerId]);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const [attachModalOpen, setAttachModalOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [promptValue, setPromptValue] = useState("");
  const composerRef = useRef<HTMLElement>(null);
  const [guidedBusy, setGuidedBusy] = useState(false);
  const [attachments, setAttachments] = useState<File[]>([]);
  const [mode, setMode] = useState<InvestigationMode>("auto");
  const [datasetBusy, setDatasetBusy] = useState(false);
  const [monthlyOpen, setMonthlyOpen] = useState(false);
  useEffect(() => { setDatasetBusy(false); }, [ownerId, currentSessionId]);
  const [runKind, setRunKind] = useState<"document" | "query" | "drive" | "dataset" | null>(null);
  const [runScope, setRunScope] = useState<string | null>(null);
  const scope = JSON.stringify([ownerId, sessionOwnerId, currentSessionId]);
  const activeRunKind = sessionScopeReady && runScope === scope ? runKind : null;
  const setActiveRunKind = (kind: typeof runKind) => {
    setRunScope(scope);
    setRunKind(kind);
  };
  useEffect(() => {
    setRunKind(null);
    setRunScope(null);
    setInspectorOpen(false);
    setAttachModalOpen(false);
    setMonthlyOpen(false);
    setAttachments([]);
    setMode("auto");
    setPromptValue("");
  }, [ownerId, currentSessionId]);
  useEffect(()=>{if(ownerId&&sessionScopeReady){const draft=consumeAskDraft(ownerId);if(draft!==null)setPromptValue(draft)}},[ownerId,sessionScopeReady]);

  const recentInvestigations = useQuery({
    queryKey: ["investigations", "recent", ownerId],
    queryFn: async () => listInvestigations(await getToken()),
    enabled: sessionScopeReady && !activeProjectId && messages.length === 0,
    retry: false,
  });

  const {
    runQuery,
    isStreaming: isQueryStreaming,
    currentSteps: querySteps,
    currentResults: queryResults,
    currentDashboard: queryDashboard,
    capabilityRoutes,
    sourcePlan,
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
  const currentSteps = useMemo(() => activeRunKind === "document" ? pdfSteps : activeRunKind === "query" ? querySteps : [], [activeRunKind, pdfSteps, querySteps]);
  const standaloneResult = activeRunKind === "drive" || activeRunKind === "dataset";
  const currentResults = activeRunKind === "document" ? pdfResults : activeRunKind === "query" ? queryResults : null;
  const currentDashboard = activeRunKind === "document" ? pdfDashboard : activeRunKind === "query" ? queryDashboard : null;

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
    if (!sessionScopeReady || useChatStore.getState().sessionOwnerId !== ownerId) return;
    if (activeProjectId && (submittedFiles.length || classifyDriveChatIntent(question) || useChatStore.getState().enabledPlugins.length)) {
      addMessage({ role: "user", content: question, scopeOwnerId: ownerId ?? undefined });
      addMessage({ role: "assistant", content: "This saved project currently supports its pinned database only. Use a new standalone investigation for files and connectors; project-specific source permissions and document history are not yet available. Nothing was queried.", plainText: true, scopeOwnerId: ownerId ?? undefined });
      return;
    }
    if (classifyDriveChatIntent(question)) {
      setActiveRunKind("drive");
      if (submittedFiles.length > 0) {
        addMessage({ role: "user", content: question, scopeOwnerId: userId ?? undefined });
        addMessage({ role: "assistant", content: "This request includes Google Drive and uploaded files. To avoid mixing sources, choose either Drive listing or analysis of the attached files. Nothing was queried.", plainText: true, scopeOwnerId: userId ?? undefined });
        return;
      }
      await runQuery(question, activeConnectionId);
      return;
    }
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
  const hasInspectorContent = activeRunKind === "document" && Boolean(businessContext || documentParsed);
  const hasInvestigationArtifacts = activeRunKind === "document" && (capabilities.length > 0 || artifacts.length > 0 || Boolean(investigationReport));
  const visibleSpecialistCoverage = activeRunKind === "document" ? documentSpecialistCoverage : activeRunKind === "query" ? specialistCoverage : [];
  const handleConfirmReplay = async () => {
    const replay = await confirmReplayCandidate();
    if (replay?.replay_id) {
      router.push(`/replay?replay=${encodeURIComponent(replay.replay_id)}`);
    }
  };

  const monthlyDesk = sessionScopeReady && !activeProjectId && ownerId && (
    <details open={monthlyOpen} onToggle={event=>setMonthlyOpen(event.currentTarget.open)} className="rounded-[6px] border border-border px-4 py-3 text-sm">
      <summary className="cursor-pointer font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">Compare monthly actuals and targets</summary>
      {monthlyOpen && <div className="mt-3"><MonthlyReviewDesk key={scope} ownerId={ownerId} getToken={getToken} isScopeCurrent={datasetScopeCurrent} disabled={isStreaming || datasetBusy || guidedBusy} /></div>}
    </details>
  );
  const datasetDesk = sessionScopeReady && !activeProjectId && ownerId && <DatasetAnalysisDesk
                key={`${ownerId}:${currentSessionId}`}
                ownerId={ownerId}
                getToken={getToken}
                isScopeCurrent={datasetScopeCurrent}
                disabled={isStreaming || guidedBusy}
                onBusyChange={setDatasetBusy}
                onTranscript={(question, answer, result) => {
                  if (!datasetScopeCurrent()) return;
                  setActiveRunKind("dataset");
                  addMessage({ role: "user", content: question, scopeOwnerId: ownerId });
                  addMessage({ role: "assistant", content: answer, plainText: true, scopeOwnerId: ownerId, datasetAnalysis: result });
                }}
              />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {sessionScopeReady && (!isEmpty || activeProjectId) && (
        <div className="no-print flex shrink-0 justify-end border-b border-border px-4 py-2 md:px-6">
          <button type="button" disabled={isStreaming || datasetBusy || guidedBusy}
            className="min-h-10 rounded-[4px] border border-border bg-panel px-3 text-sm font-medium text-fg-secondary hover:border-border-strong hover:text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
            onClick={()=>{setPromptValue("");setAttachments([]);useChatStore.getState().newSession();}}>
            New investigation
          </button>
        </div>
      )}
      {isEmpty ? (
        /* Restrained investigation launcher: heading + prominent composer + compact workflows */
        <div
          ref={scrollContainerRef}
          className="min-h-0 flex-1 overflow-y-auto px-5 py-8 md:px-10 lg:px-14"
        >
          <div className="mt-launch mx-auto max-w-3xl">
            <header className="mt-launch-title">
              <h1>
                What would you like to investigate?
              </h1>
              <p className="text-[14.5px] leading-6 text-fg-secondary">
                Ask a business question, attach evidence, or investigate why a metric changed.
              </p>
            </header>

            <section ref={composerRef} aria-label="Investigation composer" className="mt-compose-zone">
              <QueryInput
                value={promptValue}
                onChange={setPromptValue}
                onSubmit={handleSubmit}
                disabled={isStreaming || datasetBusy || guidedBusy || !sessionScopeReady}
                hasConnection={Boolean(activeConnectionId)}
                attachments={attachments}
                onAddAttachments={activeProjectId ? undefined : handleAddAttachments}
                onRemoveAttachment={(index) =>
                  setAttachments((prev) => prev.filter((_, i) => i !== index))
                }
                mode={mode}
                onModeChange={setMode}
                onAttachClick={activeProjectId ? undefined : () => setAttachModalOpen(true)}
                databaseOnly={Boolean(activeProjectId)}
                attachActive={attachModalOpen}
              />

              {activeProjectId && <p className="text-sm text-muted-fg">Saved project · Database-only conversation. For files and other sources, start a standalone investigation.</p>}
              {sessionScopeReady && !activeProjectId && <AskWorkspace key={scope} initialTask={initialTask} question={promptValue} disabled={isStreaming || datasetBusy} isScopeCurrent={datasetScopeCurrent} onBusyChange={setGuidedBusy} onOpenMonthly={()=>setMonthlyOpen(true)} onFocusComposer={()=>composerRef.current?.querySelector<HTMLTextAreaElement>("textarea")?.focus()} />}
              {monthlyDesk}
              {!activeProjectId && datasetDesk}

              {!activeConnectionId && attachments.length === 0 && !classifyDriveChatIntent(promptValue) && (
                <p className="text-[12.5px] text-muted-fg">
                  No database is selected. Attach a PDF, CSV, or Parquet file for document analysis, or{" "}
                  <Link href="/connections" className="text-accent underline underline-offset-4 hover:text-accent-strong">
                    add a database connection
                  </Link>
                  .
                </p>
              )}
            </section>

            {/* Compact starter workflow rows */}
            {!activeProjectId && <section aria-label="Starter workflows" className="mt-starter">
              <h2>Start with a question or a workflow</h2>
              <div className="mt-starter-list">
                {STARTER_WORKFLOWS.map((wf) => {
                  const inner = (
                    <>
                      <div className="min-w-0">
                        <p className="text-[13.5px] font-medium text-fg">{wf.title}</p>
                        <p className="mt-0.5 text-[12.5px] leading-5 text-muted-fg">{wf.detail}</p>
                      </div>
                      <ArrowRight className="h-4 w-4 shrink-0 text-muted-fg transition-transform group-hover:translate-x-0.5 group-hover:text-accent" />
                    </>
                  );

                  if (wf.action === "link" && wf.href) {
                    return (
                      <Link
                        key={wf.title}
                        href={wf.href}
                        className="mt-starter-row group"
                      >
                        {inner}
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
                      className="mt-starter-row group w-full"
                    >
                      {inner}
                    </button>
                  );
                })}
              </div>
            </section>}

            {!activeProjectId && <details className="mt-capabilities">
              <summary>Explore all analysis capabilities <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" /></summary>
              <div className="mt-4"><CapabilityExplorer onDraftPrompt={setPromptValue} /></div>
            </details>}

            {/* Real recent investigations (shown only when present) */}
            {!activeProjectId && recentItems.length > 0 && (
              <section aria-label="Recent investigations" className="mt-recent space-y-2">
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
                        {inv.status} · {formatDate(inv.created_at)}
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
              <div className="mx-auto max-w-3xl space-y-5">
                {hasInspectorContent && (
                  <div className="flex justify-end">
                    <button
                      type="button"
                      aria-expanded={inspectorOpen}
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

                <div className="mt-transcript" aria-label="Investigation conversation">
                  {messages.map((message) => (
                    <MessageBubble key={message.id} message={message} />
                  ))}
                </div>

                {isStreaming && activeRunKind && <ThinkingSteps steps={currentSteps} />}


                {!activeProjectId && activeRunKind === "query" && replayCandidate && (
                  <ReplayConfirmationCard
                    candidate={replayCandidate}
                    isSubmitting={isSubmittingReplay}
                    error={replaySubmissionError}
                    onConfirm={handleConfirmReplay}
                  />
                )}


                {!activeProjectId && activeRunKind === "query" && sourcePlan.length > 0 && (
                  <details className="rounded-lg border border-border px-4 py-3 text-sm">
                    <summary className="cursor-pointer font-medium">Connected source availability</summary>
                    <p className="my-2 text-muted-foreground">Eligibility is not proof that a source returned evidence. Only the listed read-only operations may be considered.</p>
                    <ul className="space-y-2">{sourcePlan.map(source => (
                      <li key={source.plugin_id}><strong>{source.title}</strong> · {source.status === "eligible_read_only" ? "Eligible, not verified" : "Not queried"}<p className="text-muted-foreground">{source.reason}</p></li>
                    ))}</ul>
                  </details>
                )}

                <PluginRecommendationPanel
                  recommendations={activeRunKind === "query" && !activeProjectId ? pluginRecommendations : []}
                  onOpenPlugins={() => window.dispatchEvent(new Event("metrictrace:open-plugins"))}
                />

                {/* Investigation workspace: capability plan + artifacts + report */}
                {hasInvestigationArtifacts && (
                  <div className="space-y-4">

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


                {currentResults && (
                  <ResultsPanel results={currentResults} dashboard={currentDashboard} />
                )}
                {!isStreaming && !standaloneResult && (visibleSpecialistCoverage.length > 0 || (activeRunKind === "query" && capabilityRoutes.length > 0) || (activeRunKind === "document" && (capabilities.length > 0 || attachmentsParsed.length > 0))) && (
                  <details className="rounded-[6px] border border-border px-4 py-3">
                    <summary className="cursor-pointer text-sm font-medium text-fg-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">Review analysis methods and sources</summary>
                    <div className="mt-4 space-y-4">
                      <SpecialistActivityPanel specialists={visibleSpecialistCoverage} isStreaming={false} />
                      {activeRunKind === "query" && capabilityRoutes.length > 0 && <CapabilityRoutePanel routes={capabilityRoutes} />}
                      {activeRunKind === "document" && capabilities.length > 0 && <CapabilityStatusPanel capabilities={capabilities} />}
                      {activeRunKind === "document" && attachmentsParsed.length > 0 && <DocumentAttachmentsPanel attachments={attachmentsParsed} />}
                    </div>
                  </details>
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

                {monthlyDesk}
                {ownerId && !activeProjectId && <details className="rounded-[6px] border border-border px-4 py-3 text-sm">
                  <summary className="cursor-pointer font-medium">Analyze another uploaded dataset</summary>
                  {datasetDesk}
                </details>}
                <div ref={messagesEndRef} />
              </div>
            </div>

            {hasInspectorContent && inspectorOpen && businessContext && (
              <aside
                aria-label="Evidence inspector"
                className="no-print hidden w-[21rem] shrink-0 overflow-y-auto border-l border-border bg-bg-nav p-4 xl:block"
              >
                <DocumentEvidencePanel
                  businessContext={businessContext}
                  filename={documentParsed?.filename}
                  warnings={documentParsed?.warnings}
                />
              </aside>
            )}
          </div>

          <div className="no-print shrink-0 border-t border-border bg-bg px-4 py-3 md:px-6 lg:px-8">
            <div className="mx-auto max-w-3xl">
              <QueryInput
                value={promptValue}
                onChange={setPromptValue}
                onSubmit={handleSubmit}
                disabled={isStreaming || datasetBusy || !sessionScopeReady}
                hasConnection={Boolean(activeConnectionId)}
                attachments={attachments}
                onAddAttachments={activeProjectId ? undefined : handleAddAttachments}
                onRemoveAttachment={(index) =>
                  setAttachments((prev) => prev.filter((_, i) => i !== index))
                }
                mode={mode}
                onModeChange={setMode}
                onAttachClick={activeProjectId ? undefined : () => setAttachModalOpen(true)}
                databaseOnly={Boolean(activeProjectId)}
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
