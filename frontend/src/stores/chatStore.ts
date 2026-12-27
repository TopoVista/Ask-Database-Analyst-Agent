import { create } from "zustand";
import type { InsightMetadata } from "@/types/agent";
import type { DatasetAnalysisResponse } from "@/lib/api";
import type { QueryHistoryRead, SessionRead } from "@/types/api";
import { resumeTranscript } from "@/lib/sessionResume";

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  isStreaming?: boolean;
  isError?: boolean;
  plainText?: boolean;
  scopeOwnerId?: string;
  datasetAnalysis?: DatasetAnalysisResponse;
  metadata?: InsightMetadata;
  createdAt: string;
}

interface ChatStore {
  messages: Message[];
  activeConnectionId: string | null;
  currentSessionId: string;
  sessionOwnerId: string | null;
  activeProjectId: string | null;
  pinnedConnectionId: string | null;
  syncOwner: (ownerId: string | null) => void;
  resumeSession: (ownerId: string, session: SessionRead, history: QueryHistoryRead[], canContinue: boolean) => boolean;
  enabledPlugins: string[];
  driveChatOwnerId: string | null;
  setDriveChatEnabled: (ownerId: string | null, enabled: boolean) => void;
  addMessage: (msg: Omit<Message, "id" | "createdAt">) => void;
  updateLastMessage: (content: string, updates?: Partial<Message>) => void;
  setActiveConnection: (id: string | null) => void;
  togglePlugin: (pluginId: string) => void;
  setEnabledPlugins: (pluginIds: string[]) => void;
  clearMessages: () => void;
  newSession: () => void;
}

const createId = () => globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2);

export const useChatStore = create<ChatStore>((set, get) => ({
  messages: [],
  activeConnectionId: null,
  currentSessionId: createId(),
  sessionOwnerId: null,
  activeProjectId: null,
  pinnedConnectionId: null,
  syncOwner: (ownerId) => {
    if (get().sessionOwnerId !== ownerId) set({
      sessionOwnerId: ownerId, messages: [], currentSessionId: createId(),
      activeConnectionId: null, activeProjectId: null, pinnedConnectionId: null,
      enabledPlugins: [], driveChatOwnerId: null,
    });
  },
  resumeSession: (ownerId, session, history, canContinue) => {
    if (!ownerId || get().sessionOwnerId !== ownerId || !session.id || !session.user_id || !session.connection_id) return false;
    set({
      messages: resumeTranscript(ownerId, session, history), currentSessionId: session.id,
      activeConnectionId: canContinue ? session.connection_id : null,
      activeProjectId: session.project_id ?? null, pinnedConnectionId: session.connection_id,
      enabledPlugins: [], driveChatOwnerId: null,
    });
    return true;
  },
  enabledPlugins: [],
  driveChatOwnerId: null,
  setDriveChatEnabled: (ownerId, enabled) => set((state) => ({
    driveChatOwnerId: enabled && ownerId ? ownerId : null,
    enabledPlugins: [...state.enabledPlugins.filter((id) => id !== "gdrive"), ...(enabled && ownerId ? ["gdrive"] : [])],
  })),

  addMessage: (msg) =>
    set((state) => ({
      messages: [...state.messages, { ...msg, id: createId(), createdAt: new Date().toISOString() }],
    })),

  updateLastMessage: (content, updates = {}) =>
    set((state) => {
      const messages = [...state.messages];
      const last = messages[messages.length - 1];
      if (last?.role === "assistant") {
        messages[messages.length - 1] = { ...last, content, ...updates };
      }
      return { messages };
    }),

  setActiveConnection: (id) => set((state) => state.pinnedConnectionId
    ? { activeConnectionId: id === null ? null : state.activeConnectionId }
    : { activeConnectionId: id }),
  togglePlugin: (pluginId) =>
    set((state) => ({
      enabledPlugins: state.enabledPlugins.includes(pluginId)
        ? state.enabledPlugins.filter((id) => id !== pluginId)
        : [...state.enabledPlugins, pluginId],
    })),
  setEnabledPlugins: (pluginIds) => set({ enabledPlugins: pluginIds }),
  clearMessages: () => set({ messages: [] }),
  newSession: () => set({
    messages: [], currentSessionId: createId(), activeProjectId: null, pinnedConnectionId: null,
    enabledPlugins: [], driveChatOwnerId: null,
  }),
}));

