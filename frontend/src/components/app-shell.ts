/**
 * Application shell — three-zone layout + context provider.
 *
 * This component is the ROOT context provider for:
 * - conversationsContext (conversation list, current selection)
 * - healthContext (Ollama/embedding availability)
 * - modelsContext (available Ollama models)
 * - settingsContext (app settings)
 * - streamingContext (SSE streaming state — owned here, NOT in chat-thread,
 *   so the streaming is robust against event-routing bugs between siblings)
 *
 * The shell ALSO owns the SSE streaming pipeline. When the user clicks
 * Send, chat-composer dispatches "user-message-sent" → app-shell
 * listens, opens the SSE stream, and pushes events into the streaming
 * context. chat-thread reads from the context and renders live tokens.
 *
 * Zones:
 * - Left rail: conversation list + document library
 * - Center: chat thread + composer
 * - Right rail: source panel + run-state panel
 */
import { LitElement, html, css } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ContextProvider } from "@lit/context";
import {
  conversationsContext,
  type ConversationsState,
  healthContext,
  type HealthState,
  modelsContext,
  type ModelsState,
  settingsContext,
  type SettingsState,
  streamingContext,
  emptyStreamingState,
  type StreamingState,
} from "../context/app-context";
import type { Citation, Message } from "../services/api";
import {
  listConversations,
  createConversation,
  getConversation,
  getHealth,
  getModels,
  getSettings,
  streamChat,
  type SSEEvent,
  ApiError,
} from "../services/api";

@customElement("app-shell")
export class AppShell extends LitElement {
  static styles = css`
    :host {
      display: grid;
      grid-template-columns: 280px 1fr 320px;
      grid-template-rows: 48px 1fr auto;
      height: 100vh;
      width: 100vw;
      overflow: hidden;
    }

    .app-bar {
      grid-column: 1 / -1;
      background: var(--bg-primary);
      border-bottom: 1px solid var(--border-color);
      padding: 0 16px;
      display: flex;
      align-items: center;
      gap: 16px;
      z-index: 10;
    }
    .app-bar .title {
      font-size: 16px;
      font-weight: 600;
      color: var(--text-primary);
      margin-right: 8px;
    }
    .app-bar .model-section {
      margin-left: auto;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .app-bar .model-label {
      font-size: 12px;
      color: var(--text-tertiary);
    }

    .left-rail {
      grid-column: 1;
      background: var(--bg-secondary);
      border-right: 1px solid var(--border-color);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    .center-zone {
      grid-column: 2;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      background: var(--bg-primary);
    }

    .right-rail {
      grid-column: 3;
      background: var(--bg-secondary);
      border-left: 1px solid var(--border-color);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    .banner {
      padding: 8px 16px;
      background: var(--warning-color);
      color: #000;
      font-size: 13px;
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .banner button {
      background: none;
      border: none;
      cursor: pointer;
      font-size: 16px;
      padding: 0 4px;
    }

    /* Error toast — overlays at the top center of the viewport */
    .error-toast {
      position: fixed;
      top: 16px;
      left: 50%;
      transform: translateX(-50%);
      background: var(--error-color);
      color: white;
      padding: 12px 20px;
      border-radius: 8px;
      font-size: 14px;
      z-index: 1000;
      box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
      max-width: 600px;
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .error-toast button {
      background: transparent;
      border: 1px solid rgba(255, 255, 255, 0.5);
      color: white;
      padding: 2px 8px;
      border-radius: 4px;
      cursor: pointer;
      font-size: 12px;
    }

    @media (max-width: 900px) {
      :host {
        grid-template-columns: 1fr;
        grid-template-rows: auto 1fr auto;
      }
      .left-rail, .right-rail {
        display: none;
      }
    }
  `;

  // -----------------------------------------------------------------------
  // Context providers
  // -----------------------------------------------------------------------

  private _convProvider = new ContextProvider(this, { context: conversationsContext });
  private _healthProvider = new ContextProvider(this, { context: healthContext });
  private _modelsProvider = new ContextProvider(this, { context: modelsContext });
  private _settingsProvider = new ContextProvider(this, { context: settingsContext });
  private _streamingProvider = new ContextProvider(this, { context: streamingContext });

  // -----------------------------------------------------------------------
  // State
  // -----------------------------------------------------------------------

  @state()
  private _convState: ConversationsState = {
    conversations: [],
    currentId: null,
    loading: true,
  };

  @state()
  private _healthState: HealthState = {
    status: null,
    ollamaDown: false,
    embeddingMissing: false,
  };

  @state()
  private _modelsState: ModelsState = {
    models: [],
    loading: true,
  };

  @state()
  private _settingsState: SettingsState = {
    settings: null,
    loading: true,
  };

  @state()
  private _streamingState: StreamingState = emptyStreamingState();

  @state() private _toastError: { code: string; message: string } | null = null;

  // -----------------------------------------------------------------------
  // Banners
  // -----------------------------------------------------------------------

  @property({ type: Boolean }) showOllamaBanner = false;
  @property({ type: Boolean }) showEmbeddingBanner = false;

  /**
   * The model to show in the top app-bar dropdown. If a conversation
   * is active, shows that conversation's model. Otherwise shows the
   * default (from settings or first chat model). The picker's onChange
   * persists to the active conversation OR (if none is active) stores
   * it for the NEXT new conversation via the "create-new-conversation"
   * flow (app-shell picks the default model, not the picker).
   */
  private get _currentConvModel(): string {
    if (this._convState.currentId) {
      const conv = this._convState.conversations.find(c => c.id === this._convState.currentId);
      if (conv?.selected_model) return conv.selected_model;
    }
    // Fall back to settings default
    const last = this._settingsState.settings?.last_used_model;
    if (last) return last;
    return "";
  }

  // -----------------------------------------------------------------------
  // SSE control
  // -----------------------------------------------------------------------

  private _abortController?: AbortController;
  private _toastTimer: ReturnType<typeof setTimeout> | null = null;

  // -----------------------------------------------------------------------
  // Lifecycle
  // -----------------------------------------------------------------------

  connectedCallback() {
    super.connectedCallback();

    // Publish initial context values
    this._convProvider.setValue(this._convState);
    this._healthProvider.setValue(this._healthState);
    this._modelsProvider.setValue(this._modelsState);
    this._settingsProvider.setValue(this._settingsState);
    this._streamingProvider.setValue(this._streamingState);

    // Load initial data
    this._loadConversations();
    this._loadHealth();
    this._loadModels();
    this._loadSettings();

    // Listen for conversation selection events
    this.addEventListener("conversation-selected", (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (detail?.id) {
        this._selectConversation(detail.id);
      }
    });

    // Listen for model-changed events (fired by model-picker after a successful PATCH)
    this.addEventListener("model-changed", (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (!detail?.model) return;
      if (this._convState.currentId) {
        // Update the local conversations cache so the chat-thread header shows the new model
        const conversations = this._convState.conversations.map(c =>
          c.id === this._convState.currentId ? { ...c, selected_model: detail.model } : c
        );
        this._convState = { ...this._convState, conversations };
        this._convProvider.setValue(this._convState);
      } else {
        // No active conversation: store the selection as last_used_model
        // so future "+New" conversations default to it.
        import("../services/api.js").then(m => m.updateSettings({ last_used_model: detail.model }));
        if (this._settingsState.settings) {
          this._settingsState.settings.last_used_model = detail.model;
          this._settingsProvider.setValue(this._settingsState);
        }
      }
    });

    // Listen for user-message-sent from chat-composer — OWN the SSE pipeline here
    this.addEventListener("user-message-sent", (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (detail?.content) {
        this._handleUserMessageSent(detail.content, detail.conversationId || null);
      }
    });

    // Listen for create-new-conversation requests from conversation-list
    this.addEventListener("create-new-conversation", () => {
      this._createNewConversation();
    });

    // Listen for cancel-stream requests from chat-composer
    this.addEventListener("cancel-stream", () => {
      this._abortController?.abort();
      this._abortController = undefined;
      this._streamingState = {
        ...this._streamingState,
        isStreaming: false,
        phase: "",
      };
      this._streamingProvider.setValue(this._streamingState);
    });
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._abortController?.abort();
    if (this._toastTimer) clearTimeout(this._toastTimer);
  }

  // -----------------------------------------------------------------------
  // Data loading
  // -----------------------------------------------------------------------

  private async _loadConversations() {
    try {
      const data = await listConversations(1, 50);
      this._convState = {
        ...this._convState,
        conversations: data.items,
        loading: false,
      };
      this._convProvider.setValue(this._convState);
    } catch (err) {
      console.error("Failed to load conversations:", err);
      this._convState = { ...this._convState, loading: false };
      this._convProvider.setValue(this._convState);
    }
  }

  private async _loadHealth() {
    try {
      const health = await getHealth();
      this._healthState = {
        status: health,
        ollamaDown: !health.ollama_reachable,
        embeddingMissing: !health.embedding_model_available,
      };
      this._healthProvider.setValue(this._healthState);
      this.showOllamaBanner = !health.ollama_reachable;
      this.showEmbeddingBanner = !health.embedding_model_available;
    } catch {
      this._healthState = { status: null, ollamaDown: true, embeddingMissing: true };
      this._healthProvider.setValue(this._healthState);
      this.showOllamaBanner = true;
    }
  }

  private async _loadModels() {
    try {
      const models = await getModels();
      this._modelsState = { models, loading: false };
      this._modelsProvider.setValue(this._modelsState);
    } catch {
      this._modelsState = { models: [], loading: false };
      this._modelsProvider.setValue(this._modelsState);
    }
  }

  private async _loadSettings() {
    try {
      const settings = await getSettings();
      this._settingsState = { settings, loading: false };
      this._settingsProvider.setValue(this._settingsState);
    } catch {
      this._settingsState = { settings: null, loading: false };
      this._settingsProvider.setValue(this._settingsState);
    }
  }

  // -----------------------------------------------------------------------
  // Conversation actions
  // -----------------------------------------------------------------------

  private async _selectConversation(id: string) {
    this._convState = { ...this._convState, currentId: id };
    this._convProvider.setValue(this._convState);
  }

  /**
   * Create a new conversation and select it. Called when the
   * conversation-list fires a "create-new-conversation" event.
   * We pre-pick a default chat model so the user doesn't have to
   * manually select one before chatting.
   */
  private async _createNewConversation() {
    const defaultModel = this._pickDefaultModel();
    try {
      const conv = await createConversation(
        defaultModel ? { selected_model: defaultModel } : {}
      );
      this._convState = {
        ...this._convState,
        currentId: conv.id,
        conversations: [conv, ...this._convState.conversations],
      };
      this._convProvider.setValue(this._convState);
    } catch (err: any) {
      this._showError({
        code: "CREATE_FAILED",
        message: err?.message || "Failed to create conversation",
      });
    }
  }

  /**
   * Handle the user clicking Send. This is the central place that
   * drives the entire SSE streaming flow. It is robust because:
   *
   *  - All updates flow through the streamingContext (a Lit context)
   *    so any child can read the latest streaming state reactively.
   *  - Errors are surfaced to the user via a toast AND stored in the
   *    streaming context (so chat-thread can render an error message).
   *  - The user's typed message is shown optimistically by writing it
   *    to the conversations context (chat-thread re-loads on
   *    currentId change so it sees fresh data).
   */
  private async _handleUserMessageSent(content: string, requestedConvId: string | null) {
    if (this._streamingState.isStreaming) return;
    const trimmed = content.trim();
    if (!trimmed) return;

    // If the composer didn't supply a conv ID (e.g. it failed to read
    // the context), fall back to currentId.
    let convId = requestedConvId || this._convState.currentId;

    // Edge case: still no conv (very first load). Auto-create with
    // a sensible default model so the user's first message always
    // gets through.
    if (!convId) {
      try {
        const defaultModel = this._pickDefaultModel();
        const conv = await createConversation(defaultModel ? { selected_model: defaultModel } : {});
        convId = conv.id;
        this._convState = {
          ...this._convState,
          currentId: convId,
          conversations: [conv, ...this._convState.conversations],
        };
        this._convProvider.setValue(this._convState);
      } catch (err: any) {
        this._showError({ code: "CREATE_FAILED", message: err?.message || "Failed to create conversation" });
        return;
      }
    }

    // Build the optimistic user message so the chat-thread shows it
    // immediately. chat-thread re-reads messages on currentId change
    // and via the optimistic _onUserMessageSent listener, so this
    // is best-effort.
    const optimisticUserMsg: Message = {
      id: -Date.now(),
      role: "user",
      content: trimmed,
      citations_json: "[]",
      created_at: new Date().toISOString(),
    };

    // Update streaming state: isStreaming=true, content cleared, error cleared
    this._streamingState = {
      isStreaming: true,
      content: "",
      citations: [],
      error: null,
      phase: "loading",
      activeConvId: convId,
      activeUserMsg: optimisticUserMsg,
    };
    this._streamingProvider.setValue(this._streamingState);
    this._toastError = null;

    // If no abort controller, that's fine — defensive cleanup
    if (this._abortController) {
      this._abortController.abort();
    }

    // Open the SSE stream. The callbacks update the streaming context
    // on every event so the chat-thread renders tokens live.
    this._abortController = streamChat(
      convId,
      trimmed,
      (event: SSEEvent) => this._onSSEEvent(event, convId),
      (error: Error) => this._onSSEError(error, convId),
      () => this._onSSEComplete(convId),
    );
  }

  private _onSSEEvent(event: SSEEvent, convId: string) {
    // Ignore events for a stream that no longer matches the active conv
    if (this._streamingState.activeConvId !== convId) return;

    if (event.event === "token") {
      this._streamingState = {
        ...this._streamingState,
        content: this._streamingState.content + (event.data.content || ""),
        phase: "drafting",
      };
    } else if (event.event === "sources") {
      this._streamingState = {
        ...this._streamingState,
        citations: (event.data.citations as Citation[]) || [],
      };
    } else if (event.event === "status") {
      this._streamingState = {
        ...this._streamingState,
        phase: (event.data.phase as string) || this._streamingState.phase,
      };
    } else if (event.event === "error") {
      this._streamingState = {
        ...this._streamingState,
        error: {
          code: (event.data.code as string) || "STREAM_ERROR",
          message: (event.data.message as string) || "Stream error",
        },
      };
    } else if (event.event === "done") {
      // Handled in _onSSEComplete which is called right after
    }
    this._streamingProvider.setValue(this._streamingState);
  }

  private _onSSEError(error: Error, convId: string) {
    if (this._streamingState.activeConvId !== convId) return;
    const errObj = error instanceof ApiError
      ? { code: error.code, message: error.message }
      : { code: "STREAM_ERROR", message: error.message || "Stream failed" };
    this._streamingState = {
      ...this._streamingState,
      isStreaming: false,
      error: errObj,
    };
    this._streamingProvider.setValue(this._streamingState);
    this._showError(errObj);
    // Reload the conversation so the persisted user message appears
    this._loadConversationMessages(convId);
    this._loadConversations();
  }

  private async _onSSEComplete(convId: string) {
    if (this._streamingState.activeConvId !== convId) return;
    this._streamingState = {
      ...this._streamingState,
      isStreaming: false,
      phase: "done",
    };
    this._streamingProvider.setValue(this._streamingState);
    // Reload the conversation to pick up the persisted assistant message
    await this._loadConversationMessages(convId);
    await this._loadConversations();
    // After a brief moment, clear the streaming content so the chat-thread
    // shows the now-persisted message instead of the live-streamed one
    // (which would otherwise duplicate the message)
    setTimeout(() => {
      if (this._streamingState.activeConvId === convId) {
        this._streamingState = emptyStreamingState();
        this._streamingProvider.setValue(this._streamingState);
      }
    }, 250);
  }

  private _showError(err: { code: string; message: string }) {
    this._toastError = err;
    if (this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toastError = null;
    }, 6000);
  }

  /**
   * Pick a default chat model to seed new conversations with.
   * Priority: last_used_model setting → first non-embedding/OCR model
   * → empty string (let the user pick).
   */
  private _pickDefaultModel(): string {
    const last = this._settingsState.settings?.last_used_model;
    if (last) return last;
    const chatOnly = (name: string) => {
      const lower = name.toLowerCase();
      // Exclude embedding models and OCR models from the chat defaults
      return !lower.includes("embed") && !lower.includes("ocr");
    };
    const first = this._modelsState.models.find(m => chatOnly(m.name));
    return first?.name || "";
  }

  private async _loadConversationMessages(id: string) {
    try {
      const conv = await getConversation(id);
      const conversations = this._convState.conversations.map(c =>
        c.id === id ? { ...c, ...conv, messages: conv.messages || [] } : c
      );
      this._convState = { ...this._convState, conversations };
      this._convProvider.setValue(this._convState);
    } catch {
      // Silently handle
    }
  }

  // -----------------------------------------------------------------------
  // Render
  // -----------------------------------------------------------------------

  render() {
    return html`
      ${this.showOllamaBanner
        ? html`<div class="banner" style="grid-column: 1 / -1;">
            ⚠️ Ollama is not reachable. Ensure Ollama is running on localhost:11434.
            <button @click=${() => { this.showOllamaBanner = false; }}>&times;</button>
          </div>`
        : ""}
      ${this.showEmbeddingBanner
        ? html`<div class="banner" style="grid-column: 1 / -1;">
            ⚠️ No embedding model installed. Document ingestion is blocked until one is available.
            <button @click=${() => { this.showEmbeddingBanner = false; }}>&times;</button>
          </div>`
        : ""}

      <!-- App bar: always visible, model picker always accessible -->
      <div class="app-bar">
        <span class="title">Simple RAG</span>
        <div class="model-section">
          <span class="model-label">Chat model:</span>
          <model-picker
            .selectedModel=${this._currentConvModel}
          ></model-picker>
        </div>
      </div>

      <div class="left-rail">
        <conversation-list></conversation-list>
        <document-list></document-list>
      </div>

      <div class="center-zone">
        <chat-thread></chat-thread>
        <chat-composer></chat-composer>
      </div>

      <div class="right-rail">
        <source-panel></source-panel>
        <run-state-panel></run-state-panel>
      </div>

      ${this._toastError
        ? html`<div class="error-toast" role="alert">
            <span><strong>${this._toastError.code}:</strong> ${this._toastError.message}</span>
            <button @click=${() => { this._toastError = null; }}>Dismiss</button>
          </div>`
        : ""}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "app-shell": AppShell;
  }
}
