/**
 * Chat composer — text area with send button at the bottom of the center zone.
 *
 * The composer is intentionally SIMPLE: it captures user input and
 * dispatches a "user-message-sent" event to the app-shell. App-shell
 * owns the SSE pipeline and the streaming context. This decoupling
 * is critical because:
 *
 *  - It avoids the previous bug where chat-thread never received the
 *    SSE events from chat-composer (they were siblings, not
 *    ancestors, so events with bubbles: true didn't reach chat-thread).
 *  - It makes the streaming state available to any component that
 *    wants to react (right rail status, source panel, etc.).
 *
 * Enter sends, Shift+Enter inserts a newline.
 */
import { LitElement, html, css } from "lit";
import { customElement, state, query } from "lit/decorators.js";
import { consume } from "@lit/context";
import {
  conversationsContext,
  type ConversationsState,
  streamingContext,
  type StreamingState,
} from "../context/app-context";

@customElement("chat-composer")
export class ChatComposer extends LitElement {
  static styles = css`
    :host {
      padding: 12px 16px;
      border-top: 1px solid var(--border-color);
      display: flex;
      gap: 8px;
      align-items: flex-end;
      background: var(--bg-primary);
    }
    textarea {
      flex: 1;
      border: 1px solid var(--border-color);
      border-radius: 8px;
      padding: 10px 14px;
      font-size: 14px;
      font-family: inherit;
      resize: none;
      background: var(--bg-secondary);
      color: var(--text-primary);
      outline: none;
      min-height: 40px;
      max-height: 120px;
      line-height: 1.4;
    }
    textarea:focus {
      border-color: var(--accent-color);
    }
    .send-btn, .cancel-btn {
      border: none;
      border-radius: 8px;
      padding: 8px 16px;
      cursor: pointer;
      font-size: 14px;
      font-weight: 500;
      white-space: nowrap;
    }
    .send-btn {
      background: var(--accent-color);
      color: white;
    }
    .send-btn:hover {
      background: var(--accent-hover);
    }
    .send-btn:disabled {
      opacity: 0.5;
      cursor: not-allowed;
    }
    .cancel-btn {
      background: var(--error-color);
      color: white;
    }
  `;

  @consume({ context: conversationsContext, subscribe: true })
  @state()
  private _convState!: ConversationsState;

  @consume({ context: streamingContext, subscribe: true })
  @state()
  private _streaming!: StreamingState;

  @state() private _content = "";

  @query("textarea") private _textarea!: HTMLTextAreaElement;

  private _onKeyDown(e: KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      this._send();
    }
  }

  private _onInput() {
    this._content = this._textarea.value;
    // Auto-resize
    this._textarea.style.height = "auto";
    this._textarea.style.height = Math.min(this._textarea.scrollHeight, 120) + "px";
  }

  /**
   * Dispatch the user message. App-shell listens to this event and
   * owns the SSE streaming pipeline. The composer is intentionally
   * dumb — it doesn't know about models, conversations, or streams.
   */
  private _send() {
    const content = this._content.trim();
    if (!content) return;
    if (this._streaming?.isStreaming) return;

    const convId = this._convState?.currentId || null;

    this._content = "";
    this._textarea.value = "";
    this._textarea.style.height = "auto";

    this.dispatchEvent(
      new CustomEvent("user-message-sent", {
        detail: { content, conversationId: convId },
        bubbles: true,
        composed: true,
      })
    );
  }

  /**
   * Cancel a streaming response. App-shell wires the cancel button
   * via a separate event.
   */
  private _cancel() {
    this.dispatchEvent(
      new CustomEvent("cancel-stream", {
        bubbles: true,
        composed: true,
      })
    );
  }

  render() {
    const hasContent = this._content.trim().length > 0;
    const isStreaming =
      this._streaming?.isStreaming &&
      this._streaming?.activeConvId === this._convState?.currentId;
    return html`
      <textarea
        placeholder="Type a message... (Enter to send, Shift+Enter for newline)"
        .value=${this._content}
        @keydown=${this._onKeyDown}
        @input=${this._onInput}
        ?disabled=${!!isStreaming}
        rows="1"
      ></textarea>
      ${isStreaming
        ? html`<button class="cancel-btn" @click=${this._cancel}>Stop</button>`
        : html`<button
            class="send-btn"
            ?disabled=${!hasContent}
            @click=${this._send}
          >Send</button>`}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "chat-composer": ChatComposer;
  }
}
