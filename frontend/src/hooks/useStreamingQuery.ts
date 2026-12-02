"use client";

import { useCallback, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { API_URL } from "@/lib/constants";
import { consumeEventStream } from "@/lib/streaming";
import { useChatStore } from "@/stores/chatStore";
import type { AgentStep, DashboardResult, QueryResult } from "@/types/agent";

export function useStreamingQuery() {
  const [isStreaming, setIsStreaming] = useState(false);
  const [currentSteps, setCurrentSteps] = useState<AgentStep[]>([]);
  const [currentResults, setCurrentResults] = useState<QueryResult[] | null>(null);
  const [currentDashboard, setCurrentDashboard] = useState<DashboardResult | null>(null);
  const { addMessage, updateLastMessage, currentSessionId, enabledPlugins } = useChatStore();
  const { getToken } = useAuth();

  const runQuery = useCallback(
    async (question: string, connectionId: string) => {
      setIsStreaming(true);
      setCurrentSteps([]);
      setCurrentResults(null);
      setCurrentDashboard(null);

      const token = await getToken();
      let insightBuffer = "";
      const queryResults: QueryResult[] = [];
      let intent: unknown = null;
      let analysis: unknown = null;
      let specialistResults: unknown[] = [];

      addMessage({ role: "assistant", content: "", isStreaming: true });

      try {
        const response = await fetch(`${API_URL}/api/v1/queries/run`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify({
            question,
            connection_id: connectionId,
            session_id: currentSessionId,
            enabled_plugins: enabledPlugins,
          }),
        });

        if (!response.ok) {
          const text = await response.text();
          throw new Error(text || `HTTP ${response.status}`);
        }

        await consumeEventStream(response, (event) => {
          switch (event.type) {
            case "capability.plan": {
              const routes = (event.data?.routes ?? []) as Array<{
                title?: string;
                status?: string;
                reason?: string;
              }>;
              for (const route of routes) {
                setCurrentSteps((prev) => [
                  ...prev,
                  {
                    step: "capability_routing",
                    message: `${route.title ?? "Capability"}: ${route.reason ?? route.status ?? "planned"}`,
                    timestamp: Date.now(),
                  },
                ]);
              }
              break;
            }
            case "plugin_context": {
              const plugins = (event.data?.plugins ?? []) as { name: string; summary: string }[];
              for (const p of plugins) {
                setCurrentSteps((prev) => [
                  ...prev,
                  {
                    step: "plugin_context",
                    message: `${p.name}: ${p.summary}`,
                    timestamp: Date.now(),
                  },
                ]);
              }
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
                taskId: event.data.task_id,
                taskDescription: event.data.task_description,
                sql: event.data.sql,
                rows: event.data.rows ?? [],
                columns: event.data.columns ?? [],
                success: Boolean(event.data.success),
                rowCount: event.data.row_count ?? event.data.rows?.length ?? 0,
                error: event.data.error ?? null,
                chartSpec: event.data.chart_spec ?? null,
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
        const message = error instanceof Error ? error.message : "Something went wrong. Please try again.";
        updateLastMessage(message, {
          isStreaming: false,
          isError: true,
        });
      } finally {
        setIsStreaming(false);
      }
    },
    [addMessage, updateLastMessage, currentSessionId, enabledPlugins, getToken]
  );

  return { runQuery, isStreaming, currentSteps, currentResults, currentDashboard };
}
