"use client";

/**
 * useStreamingAnalysis — multi-file investigation streaming hook.
 * Posts FormData to /api/v1/documents/analyze with:
 *   - files (multiple File objects)
 *   - attachment_roles (JSON role map: {filename: role})
 *   - connection_id (optional)
 *   - question (optional)
 *   - mode: "auto" | "guided" | "expert"
 *
 * Dispatches SSE events to local React state and exposes structured results.
 */

import { useCallback, useRef, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { consumeEventStream } from "@/lib/streaming";
import { useChatStore } from "@/stores/chatStore";
import type { AttachedFile } from "@/components/investigation/AttachmentUploader";
import type { CapabilityStatus } from "@/components/investigation/CapabilityStatusPanel";
import type { ArtifactData } from "@/components/investigation/ArtifactViewer";
import type { InvestigationReportData } from "@/components/investigation/InvestigationReport";
import type { ErrorInfo } from "@/components/investigation/ErrorBanner";

export type AnalysisPhase =
  | "idle"
  | "uploading"
  | "parsing"
  | "planning"
  | "executing"
  | "done"
  | "error";

export interface AnalysisState {
  phase: AnalysisPhase;
  progressMessage: string;
  capabilities: CapabilityStatus[];
  artifacts: ArtifactData[];
  report: InvestigationReportData | null;
  error: ErrorInfo | null;
  operatingMode: string | null;
  documentParsed: { filename: string; page_count: number; document_kind: string } | null;
}

const INITIAL_STATE: AnalysisState = {
  phase: "idle",
  progressMessage: "",
  capabilities: [],
  artifacts: [],
  report: null,
  error: null,
  operatingMode: null,
  documentParsed: null,
};

export function useStreamingAnalysis() {
  const [state, setState] = useState<AnalysisState>(INITIAL_STATE);
  const abortRef = useRef<AbortController | null>(null);
  const { getToken } = useAuth();
  const { addMessage, updateLastMessage, activeConnectionId } = useChatStore();

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setState(INITIAL_STATE);
  }, []);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    setState((prev) => ({ ...prev, phase: "idle", progressMessage: "Cancelled." }));
  }, []);

  const submit = useCallback(
    async (
      attachments: AttachedFile[],
      question: string,
      mode: "auto" | "guided" | "expert" = "auto",
    ) => {
      if (attachments.length === 0) return;

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setState({
        ...INITIAL_STATE,
        phase: "uploading",
        progressMessage: "Uploading files…",
      });

      const token = await getToken();

      // Build FormData
      const form = new FormData();
      const roleMap: Record<string, string> = {};
      for (const att of attachments) {
        form.append("files", att.file, att.file.name);
        roleMap[att.file.name] = att.role;
      }
      form.append("attachment_roles", JSON.stringify(roleMap));
      if (activeConnectionId) form.append("workspace_id", activeConnectionId);
      if (question.trim()) form.append("question", question.trim());
      form.append("mode", mode);

      // Post user message
      const fileList = attachments.map((a) => a.file.name).join(", ");
      addMessage({
        role: "user",
        content: question.trim()
          ? `📎 ${fileList}\n\n${question.trim()}`
          : `📎 Uploaded: ${fileList}`,
      });
      addMessage({ role: "assistant", content: "", isStreaming: true });

      let insightBuffer = "";

      try {
        setState((prev) => ({ ...prev, phase: "uploading" }));
        const headers: HeadersInit = {};
        if (token) headers["Authorization"] = `Bearer ${token}`;

        const response = await fetch("/api/v1/documents/analyze", {
          method: "POST",
          headers,
          body: form,
          signal: controller.signal,
        });

        if (!response.ok) {
          const text = await response.text().catch(() => `HTTP ${response.status}`);
          let userMsg = "The investigation request failed.";
          if (response.status === 405) userMsg = "The upload endpoint returned Method Not Allowed. This is a server configuration issue.";
          else if (response.status === 413) userMsg = "The file(s) are too large to upload. Try uploading smaller files.";
          else if (response.status === 422) userMsg = "The server could not process the uploaded files. Check the file format.";
          else if (response.status >= 500) userMsg = "A server error occurred. Please try again.";

          setState((prev) => ({
            ...prev,
            phase: "error",
            error: {
              title: `Upload failed (HTTP ${response.status})`,
              userMessage: userMsg,
              technical: text.slice(0, 400),
              recovery: [{ action: "retry", label: "Retry" }],
            },
          }));
          updateLastMessage(userMsg, { isStreaming: false, isError: true });
          return;
        }

        setState((prev) => ({ ...prev, phase: "parsing", progressMessage: "Parsing document…" }));

        await consumeEventStream(
          response,
          (event) => {
            switch (event.type) {
              case "stage":
                setState((prev) => ({ ...prev, progressMessage: event.data?.message ?? event.data?.stage ?? "" }));
                break;

              case "document.parsed":
              case "attachments.parsed": {
                const d = event.data;
                setState((prev) => ({
                  ...prev,
                  phase: "planning",
                  progressMessage: `Parsed: ${d.filename ?? "document"} — ${d.page_count ?? "?"} pages`,
                  documentParsed: d,
                }));
                break;
              }

              case "context.ready":
                setState((prev) => ({ ...prev, progressMessage: "Business context extracted. Planning investigation…" }));
                break;

              case "capability.plan": {
                const caps = (event.data?.capabilities ?? []) as CapabilityStatus[];
                setState((prev) => ({
                  ...prev,
                  phase: "executing",
                  progressMessage: `Running ${caps.filter((c) => c.status !== "unavailable" && c.status !== "skipped").length} capabilities…`,
                  capabilities: caps,
                }));
                break;
              }

              case "artifact": {
                const art = event.data as ArtifactData;
                setState((prev) => ({ ...prev, artifacts: [...prev.artifacts, art] }));
                break;
              }

              case "report.ready": {
                const rpt = event.data as InvestigationReportData;
                setState((prev) => ({
                  ...prev,
                  phase: "done",
                  progressMessage: "Investigation complete.",
                  report: rpt,
                  operatingMode: (event.data as Record<string, unknown>).operating_mode as string ?? prev.operatingMode,
                }));
                break;
              }

              case "insight_token":
                insightBuffer += event.data?.token ?? "";
                updateLastMessage(insightBuffer);
                break;

              case "done":
                updateLastMessage(insightBuffer || "Investigation complete.", {
                  isStreaming: false,
                  metadata: { executionTimeMs: event.data?.execution_time_ms },
                });
                setState((prev) => ({ ...prev, phase: "done", progressMessage: "Done." }));
                break;

              case "error": {
                const msg = event.data?.message ?? "Investigation failed.";
                updateLastMessage(msg, { isStreaming: false, isError: true });
                setState((prev) => ({
                  ...prev,
                  phase: "error",
                  error: {
                    title: "Investigation error",
                    userMessage: msg,
                    recovery: [{ action: "retry", label: "Retry" }],
                  },
                }));
                break;
              }

              default:
                break;
            }
          },
          { signal: controller.signal },
        );
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        const msg = err instanceof Error ? err.message : "An unexpected error occurred.";
        updateLastMessage(msg, { isStreaming: false, isError: true });
        setState((prev) => ({
          ...prev,
          phase: "error",
          error: {
            title: "Investigation failed",
            userMessage: msg,
            technical: err instanceof Error ? err.stack?.slice(0, 300) : undefined,
            recovery: [{ action: "retry", label: "Retry" }],
          },
        }));
      }
    },
    [getToken, activeConnectionId, addMessage, updateLastMessage],
  );

  return { state, submit, cancel, reset };
}
