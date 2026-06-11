/**
 * Chat message — displays a single user or assistant message.
 *
 * Assistant messages render source chips from citations_json.
 */
import { LitElement, html, css } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Message, Citation } from "../services/api";

@customElement("chat-message")
export class ChatMessage extends LitElement {
  static styles = css`
    :host {
      display: flex;
      flex-direction: column;
      max-width: 85%;
      animation: fadeIn 0.2s ease;
    }
    :host([role="user"]) {
      align-self: flex-end;
    }
    :host([role="assistant"]) {
      align-self: flex-start;
    }
    @keyframes fadeIn {
      from { opacity: 0; transform: translateY(4px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .bubble {
      padding: 10px 14px;
      border-radius: 12px;
      font-size: 14px;
      line-height: 1.5;
      white-space: pre-wrap;
      word-break: break-word;
    }
    :host([role="user"]) .bubble {
      background: var(--accent-color);
      color: white;
      border-bottom-right-radius: 4px;
    }
    :host([role="assistant"]) .bubble {
      background: var(--bg-secondary);
      color: var(--text-primary);
      border-bottom-left-radius: 4px;
    }
    .sources {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      margin-top: 6px;
      padding: 0 4px;
    }
    .role-label {
      font-size: 11px;
      color: var(--text-tertiary);
      margin-bottom: 2px;
      padding: 0 4px;
    }
  `;

  @property({ type: Object }) message!: Message;
  @property({ type: String, reflect: true }) role = "user";

  private _parsedCitations: Citation[] = [];

  willUpdate(changed: Map<string, unknown>) {
    if (changed.has("message") && this.message) {
      this.role = this.message.role;
      try {
        this._parsedCitations = JSON.parse(this.message.citations_json || "[]");
      } catch {
        this._parsedCitations = [];
      }
    }
  }

  render() {
    const msg = this.message;
    // Filter empty/whitespace-only assistant messages (from legacy bugs)
    if (msg.role === "assistant" && !msg.content?.trim()) {
      return html``;
    }
    return html`
      <div class="role-label">${msg.role === "user" ? "You" : "Assistant"}</div>
      <div class="bubble">${msg.content}</div>
      ${this._parsedCitations.length > 0
        ? html`
            <div class="sources">
              ${this._parsedCitations.map(
                (c) => html`<source-chip .citation=${c}></source-chip>`
              )}
            </div>
          `
        : ""}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "chat-message": ChatMessage;
  }
}
