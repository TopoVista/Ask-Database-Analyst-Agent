"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { API_URL } from "@/lib/constants";
import { submitReplay, listPlugins, executePluginAction } from "@/lib/api";
import { classifyDriveChatIntent, answerDriveChat, isDriveChatEnabled } from "@/lib/driveChat";
import { consumeEventStream } from "@/lib/streaming";
import { parseApiErrorResponse } from "@/lib/errors";
import { useChatStore } from "@/stores/chatStore";
import type { AgentStep, DashboardResult, QueryResult } from "@/types/agent";
import type { SpecialistCoverage } from "@/components/chat/SpecialistActivityPanel";

export interface ChatReplayCandidate {
  workspace_id: string;
  source_name: string;
  metric_name: string;
  old_version_id: string;
  new_version_id: string;
  old_definition_id: string;
  new_definition_id: string;
}

export interface ChatSourcePlan {
  plugin_id: string;
  title: string;
  status: string;
  reason: string;
}
export interface ChatCapabilityRoute {
  capability_id: string;
  title: string;
  status: string;
  reason: string;
  requires_confirmation?: boolean;
}

export interface PluginRecommendation {
  plugin_id: string;
  title: string;
  status: "available_to_enable" | "available_to_connect";
  reason: string;
}

function isReplayCandidate(value: unknown): value is ChatReplayCandidate {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  return [
    "workspace_id",
    "source_name",
    "metric_name",
    "old_version_id",
    "new_version_id",
    "old_definition_id",
    "new_definition_id",
  ].every((key) => typeof candidate[key] === "string" && candidate[key].length > 0);
}

export function useStreamingQuery() {
  const [isStreaming, setIsStreaming] = useState(false);
  const [currentSteps, setCurrentSteps] = useState<AgentStep[]>([]);
  const [currentResults, setCurrentResults] = useState<QueryResult[] | null>(null);
  const [currentDashboard, setCurrentDashboard] = useState<DashboardResult | null>(null);
  const [sourcePlan, setSourcePlan] = useState<ChatSourcePlan[]>([]);
  const [capabilityRoutes, setCapabilityRoutes] = useState<ChatCapabilityRoute[]>([]);
  const [pluginRecommendations, setPluginRecommendations] = useState<PluginRecommendation[]>([]);
  const [specialistCoverage, setSpecialistCoverage] = useState<SpecialistCoverage[]>([]);
  const [replayCandidate, setReplayCandidate] = useState<ChatReplayCandidate | null>(null);
  const [isSubmittingReplay, setIsSubmittingReplay] = useState(false);
  const [replaySubmissionError, setReplaySubmissionError] = useState<string | null>(null);
  const { addMessage, updateLastMessage, currentSessionId, enabledPlugins } = useChatStore();
  const { getToken, isLoaded, userId } = useAuth();
  const currentUserRef = useRef<string | null>(null);
  currentUserRef.current = isLoaded ? userId ?? null : null;
  useEffect(() => {
    const owner = isLoaded ? userId ?? null : null;
    currentUserRef.current = owner;
    const state = useChatStore.getState();
    if (state.driveChatOwnerId && state.driveChatOwnerId !== owner) {
      state.setDriveChatEnabled(null, false);
    }
    return () => {
      if (currentUserRef.current === owner) currentUserRef.current = null;
    };
  }, [isLoaded, userId]);

  const runQuery = useCallback(
    async (question: string, connectionId: string | null) => {
      setIsStreaming(true);
      setCurrentSteps([]);
      setCurrentResults(null);
      setCurrentDashboard(null);
      setCapabilityRoutes([]);
      setSourcePlan([]);
      setPluginRecommendations([]);
      setSpecialistCoverage([]);
      setReplayCandidate(null);
      setReplaySubmissionError(null);

      const driveIntent = classifyDriveChatIntent(question);
      if (driveIntent) {
        addMessage({ role: "user", content: question, scopeOwnerId: userId ?? undefined });
        addMessage({ role: "assistant", content: "", isStreaming: true, plainText: true, scopeOwnerId: userId ?? undefined });
        try {
          const message = await answerDriveChat(driveIntent, {
            isEnabled: () => {
              const state = useChatStore.getState();
              return currentUserRef.current === userId && isDriveChatEnabled(state.enabledPlugins, state.driveChatOwnerId, currentUserRef.current);
            },
            getToken,
            listPlugins,
            execute: executePluginAction,
          });
          if (useChatStore.getState().currentSessionId === currentSessionId && currentUserRef.current === (userId ?? null)) {
            updateLastMessage(message, { isStreaming: false, plainText: true });
          }
        } finally {
          setIsStreaming(false);
        }
        return;
      }
      if (!connectionId) {
        addMessage({ role: "assistant", content: "Select an authorized database or attach a file before requesting SQL analysis.", isError: true });
        setIsStreaming(false);
        return;
      }

      const activeScope = () => useChatStore.getState().currentSessionId === currentSessionId && useChatStore.getState().sessionOwnerId === (userId ?? null) && currentUserRef.current === (userId ?? null);
      addMessage({ role: "user", content: question, scopeOwnerId: userId ?? undefined });
      addMessage({ role: "assistant", content: "", isStreaming: true, scopeOwnerId: userId ?? undefined });
      let insightBuffer = "";
      const queryResults: QueryResult[] = [];
      let intent: unknown = null;
      let analysis: unknown = null;
      let specialistResults: unknown[] = [];

      try {
        const token = await getToken();
        if (!activeScope()) return;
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
            enabled_plugins: useChatStore.getState().activeProjectId ? [] : enabledPlugins.filter((id) => id !== "gdrive" || (currentUserRef.current === userId && isDriveChatEnabled(useChatStore.getState().enabledPlugins, useChatStore.getState().driveChatOwnerId, currentUserRef.current))),
          }),
        });

        if (!response.ok) {
          throw await parseApiErrorResponse(response, {
            endpoint: "/api/v1/queries/run",
            hasConnection: true,
          });
        }

        await consumeEventStream(response, (event) => {
          if (!activeScope()) return;
          switch (event.type) {
            case "capability.plan": {
              const routes = (event.data?.routes ?? []) as Array<ChatCapabilityRoute & { resolved_inputs?: unknown }>;
              setCapabilityRoutes(routes);
              const sourceData = event.data?.analysis_plan as { sources?: unknown } | undefined;
              const planned = Array.isArray(sourceData?.sources) ? sourceData.sources : [];
              setSourcePlan(planned.filter((s): s is ChatSourcePlan => Boolean(s && typeof s === "object" &&
                ["plugin_id","title","status","reason"].every(k => typeof (s as Record<string,unknown>)[k] === "string"))));
              for (const route of routes) {
                if (route.status === "ready_for_confirmation" && isReplayCandidate(route.resolved_inputs)) {
                  setReplayCandidate(route.resolved_inputs);
                }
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
            case "plugin.recommendations": {
              const recommendations = (event.data?.recommendations ?? []) as PluginRecommendation[];
              setPluginRecommendations(recommendations);
              break;
            }
            case "specialist_routing": {
              const specialists = (event.data?.specialists ?? []) as SpecialistCoverage[];
              setSpecialistCoverage(
                specialists.filter((specialist) => typeof specialist.id === "string" && typeof specialist.name === "string"),
              );
              if (specialists.length) {
                setCurrentSteps((prev) => [
                  ...prev,
                  {
                    step: "specialist_routing",
                    message: `Selected specialist coverage: ${specialists.map((specialist) => specialist.name ?? "analysis").join(", ")}.`,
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
        if (activeScope()) updateLastMessage(message, {
          isStreaming: false,
          isError: true,
        });
      } finally {
        setIsStreaming(false);
      }
    },
    [addMessage, updateLastMessage, currentSessionId, enabledPlugins, getToken, userId]
  );

  const confirmReplayCandidate = useCallback(async () => {
    if (!replayCandidate) return null;
    setIsSubmittingReplay(true);
    setReplaySubmissionError(null);
    try {
      const replay = await submitReplay(replayCandidate, await getToken());
      setReplayCandidate(null);
      return replay;
    } catch (error) {
      const message = error instanceof Error ? error.message : "The replay could not be started.";
      setReplaySubmissionError(message);
      return null;
    } finally {
      setIsSubmittingReplay(false);
    }
  }, [getToken, replayCandidate]);

  return {
    runQuery,
    isStreaming,
    currentSteps,
    currentResults,
    currentDashboard,
    capabilityRoutes,
    sourcePlan,
    pluginRecommendations,
    specialistCoverage,
    replayCandidate,
    isSubmittingReplay,
    replaySubmissionError,
    confirmReplayCandidate,
  };
}
