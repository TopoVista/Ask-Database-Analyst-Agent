"use client";

/**
 * usePdfQuery — mirrors useStreamingQuery but accepts a document File instead of a
 * typed question.  The backend parses the document, extracts business context,
 * and streams back SSE events including:
 *   - document.parsed  → DocumentParsedEvent (metadata)
 *   - context.ready    → BusinessContext (claims, metrics, capabilities)
 *   - pdf_context      → PdfContextEvent (extracted question + summary)
 *   - step/intent/query_result/analysis/specialist_result/insight_token/done/error
 */

import { useCallback, useRef, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { analyzePdf, type PdfContextEvent, type DocumentParsedEvent, type BusinessContext } from "@/lib/api";
import { consumeEventStream } from "@/lib/streaming";
import { useChatStore } from "@/stores/chatStore";
import type { AgentStep, DashboardResult, QueryResult } from "@/types/agent";
import type { CapabilityStatus } from "@/components/investigation/CapabilityStatusPanel";
import type { ArtifactData } from "@/components/investigation/ArtifactViewer";
import { normalizeInvestigationReport, type InvestigationReportData } from "@/lib/investigationReport";
import type { ParsedAttachment } from "@/components/investigation/DocumentAttachmentsPanel";
import type { SpecialistCoverage } from "@/components/chat/SpecialistActivityPanel";

export function usePdfQuery() {
  const [isStreaming, setIsStreaming]             = useState(false);
  const [currentSteps, setCurrentSteps]           = useState<AgentStep[]>([]);
  const [currentResults, setCurrentResults]       = useState<QueryResult[] | null>(null);
  const [currentDashboard, setCurrentDashboard]   = useState<DashboardResult | null>(null);
  const [pdfContext, setPdfContext]                = useState<PdfContextEvent | null>(null);
  const [documentParsed, setDocumentParsed]       = useState<DocumentParsedEvent | null>(null);
  const [attachmentsParsed, setAttachmentsParsed] = useState<ParsedAttachment[]>([]);
  const [specialistCoverage, setSpecialistCoverage] = useState<SpecialistCoverage[]>([]);
  const [businessContext, setBusinessContext]     = useState<BusinessContext | null>(null);
  const [capabilities, setCapabilities]           = useState<CapabilityStatus[]>([]);
  const [artifacts, setArtifacts]                 = useState<ArtifactData[]>([]);
  const [investigationReport, setInvestigationReport] = useState<InvestigationReportData | null>(null);

  const { addMessage, updateLastMessage, currentSessionId } = useChatStore();
  const { getToken, isLoaded, userId } = useAuth();
  const ownerRef = useRef<string | null>(null);
  ownerRef.current = isLoaded ? userId ?? null : null;

  const runPdfQuery = useCallback(
    async (file: File | File[], connectionId?: string | null, question?: string | null, mode: string = "auto") => {
      const files = Array.isArray(file) ? file : [file];
      if (files.length === 0) return;
      const primaryFile = files[0];
      setIsStreaming(true);
      setCurrentSteps([]);
      setCurrentResults(null);
      setCurrentDashboard(null);
      setPdfContext(null);
      setDocumentParsed(null);
      setAttachmentsParsed([]);
      setSpecialistCoverage([]);
      setBusinessContext(null);
      setCapabilities([]);
      setArtifacts([]);
      setInvestigationReport(null);

      const activeScope = () => useChatStore.getState().currentSessionId === currentSessionId && useChatStore.getState().sessionOwnerId === (userId ?? null) && ownerRef.current === (userId ?? null);
      let insightBuffer = "";
      const queryResults: QueryResult[] = [];
      let intent: unknown        = null;
      let analysis: unknown      = null;
      let specialistResults: unknown[] = [];

      // Show user submission immediately
      addMessage({
        role: "user",
        scopeOwnerId: userId ?? undefined,
        content: question?.trim()
          ? `📄 **${files.map((item) => item.name).join(", ")}**\n\n${question.trim()}`
          : `📄 Uploaded: **${files.map((item) => item.name).join(", ")}**`,
      });
      // Placeholder assistant message while streaming
      addMessage({ role: "assistant", content: "", isStreaming: true, scopeOwnerId: userId ?? undefined });

      try {
        const token = await getToken();
        if (!activeScope()) return;
        const response = await analyzePdf(files, connectionId, currentSessionId, token, question, mode);

        await consumeEventStream(response, (event) => {
          if (!activeScope()) return;
          switch (event.type) {
            case "document.parsed": {
              const parsed = event.data as DocumentParsedEvent;
              setDocumentParsed(parsed);
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "document_parsed",
                  message: `Parsed ${parsed.filename || primaryFile.name} — ${parsed.page_count} page${parsed.page_count !== 1 ? "s" : ""} · ${parsed.document_kind} · ${parsed.extraction_status}`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "context.ready": {
              const ctx = event.data as BusinessContext;
              setBusinessContext(ctx);
              const claimCount = ctx.reported_claims?.length ?? 0;
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "context_ready",
                  message: `Business context ready — ${claimCount} claim${claimCount !== 1 ? "s" : ""} extracted, ${ctx.relevant_metrics?.length ?? 0} metrics identified`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "attachments.parsed": {
              const parsed = Array.isArray(event.data) ? event.data as ParsedAttachment[] : [];
              setAttachmentsParsed(parsed.filter((attachment) => typeof attachment?.document_id === "string" && typeof attachment?.filename === "string"));
              break;
            }
            case "pdf_context": {
              const ctx = event.data as PdfContextEvent;
              setPdfContext(ctx);
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "pdf_parsing",
                  message: `Investigation question: "${ctx.question}"`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "step":
              setCurrentSteps((prev) => [
                ...prev,
                { ...event.data, timestamp: Date.now() },
              ]);
              break;
            case "intent":
              intent = event.data;
              break;
            case "query_result":
              queryResults.push({
                taskId:          event.data.task_id,
                taskDescription: event.data.task_description,
                sql:             event.data.sql,
                rows:            event.data.rows ?? [],
                columns:         event.data.columns ?? [],
                success:         Boolean(event.data.success),
                rowCount:        event.data.row_count ?? event.data.rows?.length ?? 0,
                error:           event.data.error ?? null,
                chartSpec:       event.data.chart_spec ?? null,
              });
              setCurrentResults([...queryResults]);
              break;
            case "analysis":
              analysis = event.data;
              break;
            case "specialist_result":
              specialistResults = [...specialistResults, event.data];
              if (typeof event.data?.specialist === "string") {
                setSpecialistCoverage((previous) => previous.map((specialist) => specialist.id === event.data.specialist ? {
                  ...specialist,
                  resultAvailable: true,
                  executionMode: typeof event.data.execution_mode === "string" ? event.data.execution_mode : "local_fallback",
                } : specialist));
              }
              if (event.data.specialist === "dashboard_expert") {
                setCurrentDashboard(event.data.result as DashboardResult);
              }
              break;
            case "specialist_routing": {
              const specialists = (event.data?.specialists ?? []) as SpecialistCoverage[];
              setSpecialistCoverage(specialists.filter((specialist) => typeof specialist.id === "string" && typeof specialist.name === "string"));
              break;
            }
            case "capability.plan": {
              // The document endpoint emits a bare array; older streams used
              // an object wrapper. Support both contracts during migration.
              const caps = Array.isArray(event.data)
                ? (event.data as CapabilityStatus[])
                : ((event.data as Record<string, unknown>)?.capabilities as CapabilityStatus[] ?? []);
              setCapabilities(caps);
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "capability_plan",
                  message: `Capability plan ready — ${caps.length} capabilities evaluated`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "artifact": {
              const art = event.data as ArtifactData;
              setArtifacts((prev) => [...prev, art]);
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "artifact",
                  message: `Artifact ready: ${art.kind}`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "report.ready": {
              const rpt = normalizeInvestigationReport(event.data);
              setInvestigationReport(rpt);
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "report_ready",
                  message: `Investigation report ready — evidence: ${rpt.evidence_status ?? "unknown"}`,
                  timestamp: Date.now(),
                },
              ]);
              break;
            }
            case "insight_token":
              insightBuffer += event.data.token;
              updateLastMessage(insightBuffer);
              break;
            case "done":
              updateLastMessage(insightBuffer, {
                isStreaming: false,
                metadata: {
                  intent,
                  analysis,
                  queryResults,
                  specialistResults,
                  executionTimeMs: event.data.execution_time_ms,
                },
              });
              break;
            case "error":
              updateLastMessage(`Error: ${event.data.message}`, {
                isStreaming: false,
                isError: true,
              });
              break;
            default:
              break;
          }
        });
      } catch (error) {
        const message =
          error instanceof Error
            ? error.message
            : "Something went wrong analysing the document. Please try again.";
        if (activeScope()) updateLastMessage(message, { isStreaming: false, isError: true });
      } finally {
        setIsStreaming(false);
      }
    },
    [addMessage, updateLastMessage, currentSessionId, getToken, userId],
  );

  return {
    runPdfQuery,
    isStreaming,
    currentSteps,
    currentResults,
    currentDashboard,
    pdfContext,
    documentParsed,
    attachmentsParsed,
    specialistCoverage,
    businessContext,
    capabilities,
    artifacts,
    investigationReport,
  };
}
