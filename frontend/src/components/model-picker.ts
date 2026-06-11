/**
 * Model picker — dropdown for selecting the chat model per conversation.
 *
 * Filters the /api/models list to only show chat-capable models
 * (excludes embedding models like "nomic-embed-text" and OCR models
 * like "glm-ocr:bf16").
 *
 * Persists selection via PATCH /api/conversations/{id}.
 */
import { LitElement, html, css } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { consume } from "@lit/context";
import { conversationsContext } from "../context/app-context";
import { getModels, updateConversation, type ModelInfo } from "../services/api";

@customElement("model-picker")
export class ModelPicker extends LitElement {
  static styles = css`
    :host {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    select {
      border: 1px solid var(--border-color);
      border-radius: 4px;
      padding: 4px 8px;
      font-size: 13px;
      background: var(--bg-primary);
      color: var(--text-primary);
      cursor: pointer;
      max-width: 200px;
    }
    .label {
      font-size: 12px;
      color: var(--text-tertiary);
    }
    .warn {
      font-size: 11px;
      color: var(--error-color);
    }
  `;

  @consume({ context: conversationsContext, subscribe: true })
  private _convState: any;

  @property({ type: String }) selectedModel = "";

  @state() private _models: ModelInfo[] = [];
  @state() private _loading = true;

  connectedCallback() {
    super.connectedCallback();
    this._loadModels();
  }

  private async _loadModels() {
    try {
      this._loading = true;
      this._models = await getModels();
    } catch {
      this._models = [];
    } finally {
      this._loading = false;
    }
  }

  /**
   * Filter to chat-capable models. Excludes:
   *  - embedding models (names containing "embed")
   *  - OCR models (names containing "ocr")
   *  - image-generation models (names containing "image", "dall-e", "sdxl")
   *  - vision-only models (names containing "vision", "llava")
   *
   * We use substring matching on the model name as a heuristic. Cloud
   * models with generic names (like "kimi-k2.5:cloud") are included
   * since they default to chat.
   */
  private _isChatModel(name: string): boolean {
    const lower = name.toLowerCase();
    const exclude = ["embed", "ocr", "dall-e", "sdxl", "image", "vision", "llava"];
    return !exclude.some(token => lower.includes(token));
  }

  private get _chatModels(): ModelInfo[] {
    return this._models.filter(m => this._isChatModel(m.name));
  }

  private async _onChange(e: Event) {
    const model = (e.target as HTMLSelectElement).value;
    const convId = this._convState?.currentId;
    if (!convId) return;
    try {
      await updateConversation(convId, { selected_model: model });
      this.selectedModel = model;
      this.dispatchEvent(
        new CustomEvent("model-changed", {
          detail: { model },
          bubbles: true,
          composed: true,
        })
      );
    } catch (err) {
      console.error("Failed to update model", err);
    }
  }

  render() {
    if (this._loading) {
      return html`<span class="label">Model: loading…</span>`;
    }

    const chatModels = this._chatModels;
    const hasModel = this.selectedModel && this.selectedModel.length > 0;
    // If the currently-selected model is not in the chat list (e.g. it
    // is an embedding/OCR model that was set by mistake), still show it
    // but in a "warning" style so the user knows to pick a different one.
    const isCurrentInChatList = chatModels.some(m => m.name === this.selectedModel);

    return html`
      <span class="label">Model:</span>
      <select .value=${this.selectedModel} @change=${this._onChange}>
        <option value="" ?selected=${!hasModel}>
          ${hasModel && !isCurrentInChatList ? this.selectedModel : "(select a model)"}
        </option>
        ${chatModels.map(
          (m) => html`<option value=${m.name} ?selected=${m.name === this.selectedModel}>${m.name}</option>`
        )}
      </select>
      ${!isCurrentInChatList && hasModel
        ? html`<span class="warn" title="This model is not a chat model">⚠</span>`
        : ""}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "model-picker": ModelPicker;
  }
}
