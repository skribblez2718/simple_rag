/**
 * API service layer for Simple RAG frontend.
 *
 * All backend communication flows through these functions.
 * Base URL is proxied by Vite dev server.
 */
const BASE = "/api";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface Document {
  id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  status: "pending" | "indexing" | "ready" | "error";
  chunk_count: number;
  is_scanned: boolean;
  error_message: string | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  selected_model: string;
  created_at: string;
  updated_at: string;
  messages?: Message[];
  documents?: Document[];
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  citations_json: string;
  created_at: string;
}

export interface Citation {
  document_id: string;
  filename: string;
  page: number;
  chunk_index: number;
  excerpt: string;
}

export interface HealthStatus {
  status: "ok" | "degraded";
  ollama_reachable: boolean;
  embedding_model_available: boolean;
  sqlite_connected: boolean;
  chroma_accessible: boolean;
}

export interface ModelInfo {
  name: string;
  size: number;
  modified_at: string;
}

export interface Settings {
  system_prompt: string;
  theme: string;
  last_used_model: string;
  embedding_model: string;
}

// ---------------------------------------------------------------------------
// Generic fetch helper
// ---------------------------------------------------------------------------

async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = `${BASE}${path}`;
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  if (!res.ok) {
    const errorBody = await res.json().catch(() => ({ error: { code: "UNKNOWN", message: res.statusText } }));
    throw new ApiError(res.status, errorBody.error?.code || "UNKNOWN", errorBody.error?.message || res.statusText);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// ---------------------------------------------------------------------------
// Health
// ---------------------------------------------------------------------------

export async function getHealth(): Promise<HealthStatus> {
  return apiFetch<HealthStatus>("/health");
}

// ---------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------

export async function getModels(): Promise<ModelInfo[]> {
  return apiFetch<ModelInfo[]>("/models");
}

// ---------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------

export async function uploadDocument(file: File): Promise<Document> {
  const formData = new FormData();
  formData.append("file", file);
  const url = `${BASE}/documents`;
  const res = await fetch(url, { method: "POST", body: formData });
  if (!res.ok) {
    const errorBody = await res.json().catch(() => ({ error: { code: "UNKNOWN", message: res.statusText } }));
    throw new ApiError(res.status, errorBody.error?.code || "UNKNOWN", errorBody.error?.message || res.statusText);
  }
  return res.json();
}

export async function listDocuments(page = 1, pageSize = 20): Promise<{ items: Document[]; total: number; page: number; page_size: number }> {
  return apiFetch(`/documents?page=${page}&page_size=${pageSize}`);
}

export async function getDocument(id: string): Promise<Document> {
  return apiFetch(`/documents/${id}`);
}

export async function deleteDocument(id: string): Promise<void> {
  return apiFetch(`/documents/${id}`, { method: "DELETE" });
}

export async function previewDocument(id: string): Promise<{ document_id: string; filename: string; text: string; is_scanned: boolean; text_length: number }> {
  return apiFetch(`/documents/${id}/preview`);
}

export async function reindexDocument(id: string): Promise<{ job_id: string; document_id: string; status: string }> {
  return apiFetch(`/documents/${id}/reindex`, { method: "POST" });
}

// ---------------------------------------------------------------------------
// Conversations
// ---------------------------------------------------------------------------

export async function createConversation(body?: { title?: string; selected_model?: string }): Promise<Conversation> {
  return apiFetch("/conversations", { method: "POST", body: JSON.stringify(body || {}) });
}

export async function listConversations(page = 1, pageSize = 20): Promise<{ items: Conversation[]; total: number; page: number; page_size: number }> {
  return apiFetch(`/conversations?page=${page}&page_size=${pageSize}`);
}

export async function getConversation(id: string): Promise<Conversation> {
  return apiFetch(`/conversations/${id}`);
}

export async function updateConversation(id: string, body: { title?: string; selected_model?: string }): Promise<Conversation> {
  return apiFetch(`/conversations/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

export async function deleteConversation(id: string): Promise<void> {
  return apiFetch(`/conversations/${id}`, { method: "DELETE" });
}

export async function addDocumentToConversation(convId: string, docId: string): Promise<Conversation> {
  return apiFetch(`/conversations/${convId}/documents`, { method: "POST", body: JSON.stringify({ document_id: docId }) });
}

export async function removeDocumentFromConversation(convId: string, docId: string): Promise<Conversation> {
  return apiFetch(`/conversations/${convId}/documents/${docId}`, { method: "DELETE" });
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

export async function getSettings(): Promise<Settings> {
  return apiFetch("/settings");
}

export async function updateSettings(body: Partial<Settings>): Promise<Settings> {
  return apiFetch("/settings", { method: "PATCH", body: JSON.stringify(body) });
}

// ---------------------------------------------------------------------------
// SSE Chat
// ---------------------------------------------------------------------------

export interface SSEEvent {
  event: "status" | "token" | "sources" | "done" | "error";
  data: Record<string, unknown>;
}

/**
 * Stream chat messages via SSE.
 * Returns an AbortController to cancel the stream.
 */
export function streamChat(
  conversationId: string,
  content: string,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void
): AbortController {
  const controller = new AbortController();

  const url = `${BASE}/conversations/${conversationId}/messages/stream`;

  fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
    body: JSON.stringify({ content }),
    signal: controller.signal,
  })
    .then(async (response) => {
      if (!response.ok) {
        // Try to read the error body as JSON. If the content-type
        // is text/event-stream, the body might be SSE-formatted, not
        // JSON. Try both.
        const contentType = response.headers.get("content-type") || "";
        let errorBody: any = { error: { code: "STREAM_ERROR", message: "Stream failed" } };
        try {
          if (contentType.includes("application/json")) {
            errorBody = await response.json();
          } else {
            // Try JSON first; fall back to extracting from SSE error event
            try {
              errorBody = await response.json();
            } catch {
              const text = await response.text();
              const errMatch = text.match(/event: error\ndata: (.+)/);
              if (errMatch) {
                try {
                  errorBody = JSON.parse(errMatch[1]);
                } catch { /* keep default */ }
              }
            }
          }
        } catch { /* keep default */ }
        onError(new ApiError(
          response.status,
          errorBody.error?.code || "STREAM_ERROR",
          errorBody.error?.message || `Request failed with status ${response.status}`
        ));
        return;
      }

      const reader = response.body?.getReader();
      if (!reader) {
        onError(new Error("No response body"));
        return;
      }

      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        let currentEvent = "";
        for (const line of lines) {
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
          } else if (line.startsWith("data: ")) {
            const dataStr = line.slice(6);
            try {
              const data = JSON.parse(dataStr);
              onEvent({ event: currentEvent as SSEEvent["event"], data });
            } catch {
              onEvent({ event: currentEvent as SSEEvent["event"], data: { raw: dataStr } });
            }
            currentEvent = "";
          }
        }
      }
      onComplete();
    })
    .catch((err) => {
      if (err.name !== "AbortError") {
        onError(err);
      }
    });

  return controller;
}
