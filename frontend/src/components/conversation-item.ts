/**
 * Conversation item — a single row in the conversation list.
 */
import { LitElement, html, css } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Conversation } from "../services/api";

@customElement("conversation-item")
export class ConversationItem extends LitElement {
  static styles = css`
    :host {
      display: block;
      padding: 10px 12px;
      border-radius: 6px;
      cursor: pointer;
      transition: background 0.15s;
    }
    :host(:hover) {
      background: var(--bg-tertiary);
    }
    :host([active]) {
      background: var(--accent-color);
      color: white;
    }
    .title {
      font-size: 13px;
      font-weight: 500;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .meta {
      font-size: 11px;
      color: var(--text-tertiary);
      margin-top: 2px;
    }
    :host([active]) .meta {
      color: rgba(255, 255, 255, 0.7);
    }
  `;

  @property({ type: Object }) conversation!: Conversation;
  @property({ type: Boolean, reflect: true }) active = false;

  render() {
    const conv = this.conversation;
    return html`
      <div class="title">${conv.title || "New Conversation"}</div>
      <div class="meta">${conv.selected_model || "Default model"} &middot; ${new Date(conv.updated_at).toLocaleDateString()}</div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "conversation-item": ConversationItem;
  }
}
