/**
 * Conversation list — displays all conversations in the left rail.
 *
 * Features:
 * - Empty state with "New conversation" CTA
 * - Click to switch conversations
 * - New conversation button
 */
import { LitElement, html, css } from "lit";
import { customElement, state } from "lit/decorators.js";
import { consume } from "@lit/context";
import { conversationsContext, type ConversationsState } from "../context/app-context";
import { listConversations, createConversation } from "../services/api";

@customElement("conversation-list")
export class ConversationList extends LitElement {
  static styles = css`
    :host {
      display: flex;
      flex-direction: column;
      flex: 1;
      min-height: 0;
    }
    .header {
      padding: 12px 16px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--border-color);
    }
    .header h3 {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
    }
    .new-btn {
      background: var(--accent-color);
      color: white;
      border: none;
      border-radius: 6px;
      padding: 6px 12px;
      font-size: 12px;
      cursor: pointer;
    }
    .new-btn:hover {
      background: var(--accent-hover);
    }
    .list {
      flex: 1;
      overflow-y: auto;
      padding: 4px;
    }
    .empty-state {
      padding: 24px 16px;
      text-align: center;
      color: var(--text-secondary);
      font-size: 13px;
    }
    .empty-state button {
      display: block;
      margin: 12px auto 0;
      background: var(--accent-color);
      color: white;
      border: none;
      border-radius: 6px;
      padding: 8px 16px;
      cursor: pointer;
    }
  `;

  @consume({ context: conversationsContext, subscribe: true })
  @state()
  private _convState!: ConversationsState;

  connectedCallback() {
    super.connectedCallback();
    this._loadConversations();
    this._startPolling();
  }

  // Reload when the component becomes visible again
  private _intervalId: ReturnType<typeof setInterval> | null = null;

  private _startPolling() {
    // Poll conversations every 5 seconds for updates (new titles, etc.)
    if (!this._intervalId) {
      this._intervalId = setInterval(() => this._loadConversations(), 5000);
    }
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    if (this._intervalId) {
      clearInterval(this._intervalId);
      this._intervalId = null;
    }
  }

  private async _loadConversations() {
    try {
      const data = await listConversations(1, 50);
      this.dispatchEvent(
        new CustomEvent("conversations-loaded", {
          detail: { conversations: data.items },
          bubbles: true,
          composed: true,
        })
      );
    } catch (err) {
      console.error("Failed to load conversations:", err);
    }
  }

  private async _createNew() {
    // Delegate to app-shell so it can pre-pick a default chat model
    // and surface any backend error as a toast.
    this.dispatchEvent(
      new CustomEvent("create-new-conversation", {
        bubbles: true,
        composed: true,
      })
    );
  }

  render() {
    const conversations = this._convState?.conversations || [];
    const currentId = this._convState?.currentId;

    return html`
      <div class="header">
        <h3>Conversations</h3>
        <button class="new-btn" @click=${this._createNew}>+ New</button>
      </div>

      <div class="list">
        ${conversations.length === 0
          ? html`
              <div class="empty-state">
                <p>No conversations yet</p>
                <button @click=${this._createNew}>Create your first conversation</button>
              </div>
            `
          : conversations.map(
              (conv) => html`
                <conversation-item
                  .conversation=${conv}
                  ?active=${conv.id === currentId}
                  @click=${() =>
                    this.dispatchEvent(
                      new CustomEvent("conversation-selected", {
                        detail: { id: conv.id },
                        bubbles: true,
                        composed: true,
                      })
                    )}
                ></conversation-item>
              `
            )}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "conversation-list": ConversationList;
  }
}
