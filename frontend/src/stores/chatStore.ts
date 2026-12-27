import { create } from "zustand";
import type { InsightMetadata } from "@/types/agent";
import type { DatasetAnalysisResponse } from "@/lib/api";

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

export const useChatStore = create<ChatStore>((set) => ({
  messages: [],
  activeConnectionId: null,
  currentSessionId: createId(),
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

  setActiveConnection: (id) => set({ activeConnectionId: id }),
  togglePlugin: (pluginId) =>
    set((state) => ({
      enabledPlugins: state.enabledPlugins.includes(pluginId)
        ? state.enabledPlugins.filter((id) => id !== pluginId)
        : [...state.enabledPlugins, pluginId],
    })),
  setEnabledPlugins: (pluginIds) => set({ enabledPlugins: pluginIds }),
  clearMessages: () => set({ messages: [] }),
  newSession: () => set({ messages: [], currentSessionId: createId() }),
}));

