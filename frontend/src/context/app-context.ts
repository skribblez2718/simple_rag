/**
 * Application context providers using @lit/context.
 *
 * Provides reactive shared state for:
 * - Theme (light/dark/system)
 * - Current conversation
 * - Health status
 * - Model availability
 * - Settings
 */
import { createContext } from "@lit/context";
import type { Conversation, HealthStatus, ModelInfo, Settings } from "../services/api";

// ---------------------------------------------------------------------------
// Theme context
// ---------------------------------------------------------------------------

export interface ThemeState {
  theme: "light" | "dark" | "system";
  resolved: "light" | "dark";
}

export const themeContext = createContext<ThemeState>("theme");

// ---------------------------------------------------------------------------
// Conversations context
// ---------------------------------------------------------------------------

export interface ConversationsState {
  conversations: Conversation[];
  currentId: string | null;
  loading: boolean;
}

export const conversationsContext = createContext<ConversationsState>("conversations");

// ---------------------------------------------------------------------------
// Health context
// ---------------------------------------------------------------------------

export interface HealthState {
  status: HealthStatus | null;
  ollamaDown: boolean;
  embeddingMissing: boolean;
}

export const healthContext = createContext<HealthState>("health");

// ---------------------------------------------------------------------------
// Models context
// ---------------------------------------------------------------------------

export interface ModelsState {
  models: ModelInfo[];
  loading: boolean;
}

export const modelsContext = createContext<ModelsState>("models");

// ---------------------------------------------------------------------------
// Settings context
// ---------------------------------------------------------------------------

export interface SettingsState {
  settings: Settings | null;
  loading: boolean;
}

export const settingsContext = createContext<SettingsState>("settings");

// ---------------------------------------------------------------------------
// Streaming context (new — owned by app-shell)
// ---------------------------------------------------------------------------

export interface StreamingState {
  isStreaming: boolean;
  content: string;
  citations: Citation[];
  error: { code: string; message: string } | null;
  phase: string;       // "loading" | "retrieving" | "drafting" | "warmup" | "done" | ""
  activeConvId: string | null; // conversation the stream belongs to
  activeUserMsg: Message | null; // the user message that triggered the stream
}

export const streamingContext = createContext<StreamingState>("streaming");

// Helper: an initial empty streaming state
export function emptyStreamingState(): StreamingState {
  return {
    isStreaming: false,
    content: "",
    citations: [],
    error: null,
    phase: "",
    activeConvId: null,
    activeUserMsg: null,
  };
}
