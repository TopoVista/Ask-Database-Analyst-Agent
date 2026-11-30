import { StructuredApiError } from "@/lib/errors";

export interface SseEvent<T = Record<string, unknown>> {
  type: string;
  data: T;
  event_id?: string;
}

export interface ConsumeStreamOptions {
  signal?: AbortSignal;
  endpoint?: string;
  requireCompletionEvent?: boolean;
}

const TERMINAL_EVENT_TYPES = new Set([
  "done",
  "investigation.done",
  "error",
]);

/**
 * Shared typed SSE consumer supporting:
 * - Incremental chunks and events split across chunk boundaries (LF & CRLF)
 * - Multiple events inside a single chunk
 * - Duplicate event suppression via `event_id`
 * - Clean AbortSignal cancellation
 * - Stream interruption detection so UI loading states never hang indefinitely
 */
export async function consumeEventStream(
  response: Response,
  onEvent: (event: any) => void,
  options: ConsumeStreamOptions = {},
): Promise<void> {
  if (!response.body) {
    throw new StructuredApiError({
      code: "STREAM_INTERRUPTED",
      title: "Empty response stream",
      userMessage: "The server did not open an event stream.",
      endpoint: options.endpoint,
      retryable: true,
      suggestedActions: ["retry"],
    });
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const seenEventIds = new Set<string>();
  let buffer = "";
  let sawTerminalEvent = false;

  const processLine = (rawLine: string) => {
    const line = rawLine.trimEnd();
    if (!line.startsWith("data:")) return;
    const raw = line.slice(5).trim();
    if (!raw || raw === "[DONE]") return;

    let parsed: SseEvent;
    try {
      parsed = JSON.parse(raw) as SseEvent;
    } catch {
      // Ignore malformed SSE JSON chunks safely so valid events continue.
      return;
    }

    if (typeof parsed?.event_id === "string") {
      if (seenEventIds.has(parsed.event_id)) return;
      seenEventIds.add(parsed.event_id);
    }

    if (TERMINAL_EVENT_TYPES.has(parsed?.type)) {
      sawTerminalEvent = true;
    }
    onEvent(parsed);
  };

  try {
    while (true) {
      if (options.signal?.aborted) {
        await reader.cancel().catch(() => {});
        throw new DOMException("Aborted", "AbortError");
      }

      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      let newlineIndex = buffer.indexOf("\n");
      while (newlineIndex !== -1) {
        const line = buffer.slice(0, newlineIndex);
        buffer = buffer.slice(newlineIndex + 1);
        processLine(line);
        newlineIndex = buffer.indexOf("\n");
      }
    }

    // Flush any remaining partial line at EOF
    buffer += decoder.decode();
    if (buffer.trim()) {
      for (const line of buffer.split(/\r?\n/)) {
        processLine(line);
      }
    }

    if (options.requireCompletionEvent !== false && !sawTerminalEvent) {
      throw new StructuredApiError({
        code: "STREAM_INTERRUPTED",
        title: "Stream disconnected early",
        userMessage:
          "The investigation stream ended unexpectedly before finishing.",
        endpoint: options.endpoint,
        retryable: true,
        suggestedActions: ["retry"],
      });
    }
  } finally {
    reader.releaseLock();
  }
}
