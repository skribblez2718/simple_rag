/**
 * Chat thread — displays message history in the center zone.
 *
 * Reads from three contexts (consumed from app-shell's providers):
 *  - conversationsContext — current conversation metadata (title, model)
 *  - streamingContext — live SSE token stream + errors
 *  - the messages array is held locally and reloaded when the
 *    conversation changes OR when the streaming context signals
 *    "done" (the parent reloaded the persisted messages).
 *
 * Renders:
 *  - conversation title + model picker
 *  - each persisted message (filtering out empty assistants)
 *  - optimistic user message + live streaming assistant reply
 *  - inline error if the stream failed
 */
import { LitElement, html, css } from "lit";
import { customElement, property, state, query } from "lit/decorators.js";
import { consume } from "@lit/context";
import {
  conversationsContext,
  type ConversationsState,
  streamingContext,
  type StreamingState,
  emptyStreamingState,
} from "../context/app-context";
import { getConversation, type Message } from "../services/api";

@customElement("chat-thread")
export class ChatThread extends LitElement {
  static styles = css`
    :host {
      flex: 1;
      overflow-y: auto;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .empty-state {
      flex: 1;
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--text-secondary);
      font-size: 14px;
    }
    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--border-color);
      margin-bottom: 8px;
    }
    .header h2 {
      font-size: 16px;
      font-weight: 600;
    }
    model-picker {
      font-size: 12px;
    }
    .streaming-message {
      align-self: flex-start;
      max-width: 85%;
      padding: 10px 14px;
      border-radius: 12px;
      border-bottom-left-radius: 4px;
      background: var(--bg-secondary);
      color: var(--text-primary);
      font-size: 14px;
      line-height: 1.5;
      white-space: pre-wrap;
      word-break: break-word;
      animation: fadeIn 0.2s ease;
    }
    .streaming-label {
      font-size: 11px;
      color: var(--text-tertiary);
      padding: 0 4px;
    }
    .error-banner {
      align-self: stretch;
      padding: 10px 14px;
      background: #fef2f2;
      color: #991b1b;
      border: 1px solid #fecaca;
      border-radius: 8px;
      font-size: 13px;
    }
    .phase-pill {
      display: inline-block;
      padding: 2px 8px;
      font-size: 11px;
      background: var(--bg-tertiary);
      color: var(--text-tertiary);
      border-radius: 10px;
      margin-left: 8px;
    }
    @keyframes fadeIn {
      from { opacity: 0; transform: translateY(4px); }
      to { opacity: 1; transform: translateY(0); }
    }
  `;

  @consume({ context: conversationsContext, subscribe: true })
  @state()
  private _convState!: ConversationsState;

  @consume({ context: streamingContext, subscribe: true })
  @state()
  private _streaming!: StreamingState;

  @state() private messages: Message[] = [];
  @state() private _convTitle = "";
  @state() private _convModel = "";

  @query(".scroll-anchor") private _scrollAnchor!: HTMLElement;

  private _previousConvId: string | null = null;

  updated(changed: Map<string, unknown>) {
    // When conversation ID changes, load messages for it
    const currentId = this._convState?.currentId || null;
    if (currentId !== this._previousConvId) {
      this._previousConvId = currentId;
      if (currentId) {
        this._loadConversation(currentId);
      } else {
        this.messages = [];
        this._convTitle = "";
        this._convModel = "";
      }
      return;
    }
    // When the streaming context transitions from "isStreaming" to
    // "not isStreaming" (with the same activeConvId), the parent has
    // reloaded the conversation. Reload to get the persisted messages.
    if (
      changed.has("_streaming") &&
      this._streaming &&
      !this._streaming.isStreaming &&
      this._streaming.activeConvId === currentId &&
      this._streaming.activeConvId !== null
    ) {
      this._loadConversation(currentId);
      return;
    }
    // Auto-scroll on new content
    if (
      changed.has("messages") ||
      (changed.has("_streaming") && this._streaming && this._streaming.content)
    ) {
      requestAnimationFrame(() => {
        this._scrollAnchor?.scrollIntoView({ behavior: "smooth" });
      });
    }
  }

  private async _loadConversation(id: string) {
    try {
      const conv = await getConversation(id);
      this.messages = conv.messages || [];
      this._convTitle = conv.title;
      this._convModel = conv.selected_model;
    } catch (err) {
      console.error("Failed to load conversation", err);
      this.messages = [];
    }
  }

  /** Filter out empty/whitespace-only assistant messages (defensive). */
  private get _visibleMessages(): Message[] {
    return this.messages.filter(
      (msg) => msg.role !== "assistant" || (msg.content?.trim() || "").length > 0
    );
  }

  /**
   * Combine the persisted message history with the live streaming
   * state. If a stream is active for the current conversation:
   *  - Add the optimistic user message (if not already in history)
   *  - Show the live assistant content (after a label)
   * If the stream errored, show the error in the assistant area.
   */
  private get _renderedItems(): Array<
    | { kind: "message"; msg: Message; key: string }
    | { kind: "streaming-user"; msg: Message; key: string }
    | { kind: "streaming-label"; key: string }
    | { kind: "streaming-content"; content: string; key: string }
    | { kind: "streaming-error"; code: string; message: string; key: string }
  > {
    const items: Array<any> = [];
    const currentId = this._convState?.currentId;

    // 1) Persisted messages
    for (const m of this._visibleMessages) {
      items.push({ kind: "message", msg: m, key: `m-${m.id}` });
    }

    // 2) Streaming state (only if it's for the current conversation)
    if (this._streaming && this._streaming.activeConvId === currentId) {
      // Optimistic user message — only show if not already in the history.
      // The parent reloads on stream complete; until then, the user
      // message won't be in `this.messages` yet.
      const userMsg = this._streaming.activeUserMsg;
      if (userMsg && !this.messages.some(m => m.content === userMsg.content && m.role === "user")) {
        items.push({ kind: "streaming-user", msg: userMsg, key: `su-${userMsg.id}` });
      }
      // Live streaming label + content
      if (this._streaming.content || this._streaming.isStreaming) {
        items.push({ kind: "streaming-label", key: "sl-1" });
        items.push({
          kind: "streaming-content",
          content: this._streaming.content || "",
          key: "sc-1",
        });
      }
      // Inline error (only if no content streamed)
      if (this._streaming.error && !this._streaming.content) {
        items.push({
          kind: "streaming-error",
          code: this._streaming.error.code,
          message: this._streaming.error.message,
          key: "se-1",
        });
      }
    }

    return items;
  }

  render() {
    if (!this._convState?.currentId) {
      return html`<div class="empty-state">Select a conversation to start chatting</div>`;
    }

    const items = this._renderedItems;
    const isStreaming = this._streaming?.isStreaming
      && this._streaming?.activeConvId === this._convState?.currentId;
    const phase = isStreaming ? this._streaming.phase : "";

    return html`
      <div class="header">
        <h2>${this._convTitle || "New Conversation"}${
          isStreaming && phase ? html`<span class="phase-pill">${phase}</span>` : ""
        }</h2>
      </div>
      ${items.length === 0
        ? html`<div class="empty-state"><p>Send a message to begin</p></div>`
        : ""}
      ${items.map((item) => {
        if (item.kind === "message") {
          return html`<chat-message .message=${item.msg}></chat-message>`;
        } else if (item.kind === "streaming-user") {
          return html`<chat-message .message=${item.msg}></chat-message>`;
        } else if (item.kind === "streaming-label") {
          return html`<div class="streaming-label">Assistant${
            isStreaming && !this._streaming.content ? " is thinking..." : ""
          }</div>`;
        } else if (item.kind === "streaming-content") {
          return html`<div class="streaming-message">${item.content}${
            isStreaming ? html`<span style="opacity:0.5">▍</span>` : ""
          }</div>`;
        } else if (item.kind === "streaming-error") {
          return html`<div class="error-banner">
            <strong>${item.code}:</strong> ${item.message}
          </div>`;
        }
        return null;
      })}
      <div class="scroll-anchor"></div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "chat-thread": ChatThread;
  }
}
