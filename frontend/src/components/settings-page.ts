/**
 * Settings page — accessible from a gear icon in the app shell.
 *
 * Features:
 * - System prompt editor (textarea with Save and Reset)
 * - Theme toggle (light/dark/system)
 * - Embedding model selector (driven by /api/models)
 */
import { LitElement, html, css } from "lit";
import { customElement, state } from "lit/decorators.js";
import { getSettings, updateSettings, getModels, type Settings, type ModelInfo } from "../services/api";

@customElement("settings-page")
export class SettingsPage extends LitElement {
  static styles = css`
    :host {
      display: block;
      padding: 24px;
      max-width: 700px;
      margin: 0 auto;
    }
    h2 {
      font-size: 20px;
      font-weight: 600;
      margin-bottom: 24px;
      color: var(--text-primary);
    }
    .section {
      margin-bottom: 24px;
    }
    .section h3 {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-secondary);
      margin-bottom: 8px;
    }
    textarea {
      width: 100%;
      min-height: 120px;
      border: 1px solid var(--border-color);
      border-radius: 8px;
      padding: 12px;
      font-size: 13px;
      font-family: monospace;
      background: var(--bg-secondary);
      color: var(--text-primary);
      resize: vertical;
    }
    .actions {
      display: flex;
      gap: 8px;
      margin-top: 8px;
    }
    button {
      border: 1px solid var(--border-color);
      border-radius: 6px;
      padding: 6px 16px;
      font-size: 13px;
      cursor: pointer;
      background: var(--bg-secondary);
      color: var(--text-primary);
    }
    button.primary {
      background: var(--accent-color);
      color: white;
      border-color: var(--accent-color);
    }
    button.primary:hover {
      background: var(--accent-hover);
    }
    select {
      border: 1px solid var(--border-color);
      border-radius: 6px;
      padding: 8px 12px;
      font-size: 13px;
      background: var(--bg-secondary);
      color: var(--text-primary);
      min-width: 200px;
    }
  `;

  @state() private _settings: Settings | null = null;
  @state() private _models: ModelInfo[] = [];
  @state() private _loading = true;
  @state() private _editedPrompt = "";
  @state() private _saved = false;

  connectedCallback() {
    super.connectedCallback();
    this._load();
  }

  private async _load() {
    try {
      const [settings, models] = await Promise.all([getSettings(), getModels()]);
      this._settings = settings;
      this._models = models;
      this._editedPrompt = settings.system_prompt || "";
    } catch {
      // silently handle
    } finally {
      this._loading = false;
    }
  }

  private async _savePrompt() {
    try {
      await updateSettings({ system_prompt: this._editedPrompt });
      this._saved = true;
      setTimeout(() => (this._saved = false), 2000);
    } catch {
      // handle error
    }
  }

  private _resetPrompt() {
    const defaultPrompt = "You are a helpful research assistant. Answer questions based on the provided document excerpts. Always cite your sources explicitly. If the provided documents do not contain the information needed to answer, state that clearly.";
    this._editedPrompt = defaultPrompt;
  }

  private async _onThemeChange(e: Event) {
    const theme = (e.target as HTMLSelectElement).value;
    try {
      await updateSettings({ theme });
      if (this._settings) this._settings.theme = theme;
      this.dispatchEvent(
        new CustomEvent("theme-changed", {
          detail: { theme },
          bubbles: true,
          composed: true,
        })
      );
    } catch {
      // revert
    }
  }

  private async _onEmbeddingModelChange(e: Event) {
    const model = (e.target as HTMLSelectElement).value;
    try {
      await updateSettings({ embedding_model: model });
      if (this._settings) this._settings.embedding_model = model;
    } catch {
      // revert
    }
  }

  render() {
    if (this._loading) {
      return html`<div style="padding: 24px; color: var(--text-tertiary);">Loading settings...</div>`;
    }

    const embeddingModels = this._models.filter(
      (m) => m.name.includes("embed") || m.name.includes("nomic")
    );

    return html`
      <h2>Settings</h2>

      <div class="section">
        <h3>System Prompt</h3>
        <textarea
          .value=${this._editedPrompt}
          @input=${(e: Event) => (this._editedPrompt = (e.target as HTMLTextAreaElement).value)}
        ></textarea>
        <div class="actions">
          <button class="primary" @click=${this._savePrompt}>
            ${this._saved ? "✓ Saved" : "Save"}
          </button>
          <button @click=${this._resetPrompt}>Reset to Default</button>
        </div>
      </div>

      <div class="section">
        <h3>Theme</h3>
        <select .value=${this._settings?.theme || "system"} @change=${this._onThemeChange}>
          <option value="system">System</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </div>

      <div class="section">
        <h3>Embedding Model</h3>
        <select
          .value=${this._settings?.embedding_model || ""}
          @change=${this._onEmbeddingModelChange}
        >
          <option value="">None selected</option>
          ${embeddingModels.map(
            (m) => html`<option value=${m.name}>${m.name}</option>`
          )}
        </select>
        ${embeddingModels.length === 0
          ? html`<p style="color: var(--text-tertiary); font-size: 12px; margin-top: 6px;">
              No embedding models found. Pull one via Ollama (e.g., <code>ollama pull nomic-embed-text</code>).
              Document ingestion is blocked until an embedding model is available.
            </p>`
          : ""}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "settings-page": SettingsPage;
  }
}
