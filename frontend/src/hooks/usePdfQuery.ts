"use client";

/**
 * usePdfQuery — mirrors useStreamingQuery but accepts a PDF File instead of a
 * typed question.  The backend parses the PDF, extracts the business question,
 * and streams back the same SSE events.  An extra "pdf_context" event carries
 * the extracted question so the UI can display it as a user message.
 */

import { useCallback, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { API_URL } from "@/lib/constants";
import { analyzePdf, type PdfContextEvent } from "@/lib/api";
import { consumeEventStream } from "@/lib/streaming";
import { useChatStore } from "@/stores/chatStore";
import type { AgentStep, DashboardResult, QueryResult } from "@/types/agent";

export function usePdfQuery() {
  const [isStreaming, setIsStreaming]       = useState(false);
  const [currentSteps, setCurrentSteps]     = useState<AgentStep[]>([]);
  const [currentResults, setCurrentResults] = useState<QueryResult[] | null>(null);
  const [currentDashboard, setCurrentDashboard] = useState<DashboardResult | null>(null);
  const [pdfContext, setPdfContext]          = useState<PdfContextEvent | null>(null);

  const { addMessage, updateLastMessage, currentSessionId } = useChatStore();
  const { getToken } = useAuth();

  const runPdfQuery = useCallback(
    async (file: File, connectionId?: string | null, question?: string | null, mode: string = "auto") => {
      setIsStreaming(true);
      setCurrentSteps([]);
      setCurrentResults(null);
      setCurrentDashboard(null);
      setPdfContext(null);

      const token = await getToken();
      let insightBuffer = "";
      const queryResults: QueryResult[] = [];
      let intent: unknown        = null;
      let analysis: unknown      = null;
      let specialistResults: unknown[] = [];
      let extractedQuestion      = question?.trim() || `Analysing ${file.name}…`;

      // Show user submission immediately
      addMessage({
        role: "user",
        content: question?.trim()
          ? `📄 **${file.name}**\n\n${question.trim()}`
          : `📄 Uploaded: **${file.name}**`,
      });
      // Placeholder assistant message while streaming
      addMessage({ role: "assistant", content: "", isStreaming: true });

      try {
        const response = await analyzePdf(file, connectionId, currentSessionId, token, question, mode);

        await consumeEventStream(response, (event) => {
          switch (event.type) {
            case "pdf_context": {
              const ctx = event.data as PdfContextEvent;
              setPdfContext(ctx);
              extractedQuestion = ctx.question;
              // Update the user message bubble to show the extracted question
              // We do this by injecting a synthetic step message first so the
              // user immediately sees what question was derived from their PDF.
              setCurrentSteps((prev) => [
                ...prev,
                {
                  step: "pdf_parsing",
                  message: `Extracted question: "${ctx.question}"`,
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
              if (event.data.specialist === "dashboard_expert") {
                setCurrentDashboard(event.data.result as DashboardResult);
              }
              break;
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
            : "Something went wrong analysing the PDF. Please try again.";
        updateLastMessage(message, { isStreaming: false, isError: true });
      } finally {
        setIsStreaming(false);
      }
    },
    [addMessage, updateLastMessage, currentSessionId, getToken],
  );

  return {
    runPdfQuery,
    isStreaming,
    currentSteps,
    currentResults,
    currentDashboard,
    pdfContext,
  };
}
