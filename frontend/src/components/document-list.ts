/**
 * Document list — left-rail panel showing uploaded documents.
 *
 * Features:
 * - Upload via drag-and-drop or file picker
 * - Status badges (pending/indexing/ready/error)
 * - Scanned PDF badge
 * - Delete button
 */
import { LitElement, html, css } from "lit";
import { customElement, state } from "lit/decorators.js";
import { listDocuments, uploadDocument, deleteDocument, type Document } from "../services/api";

@customElement("document-list")
export class DocumentList extends LitElement {
  static styles = css`
    :host {
      display: flex;
      flex-direction: column;
      flex: 1;
      min-height: 0;
      border-top: 1px solid var(--border-color);
    }
    .header {
      padding: 12px 16px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .header h3 {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
    }
    .upload-btn {
      background: var(--accent-color);
      color: white;
      border: none;
      border-radius: 4px;
      padding: 4px 10px;
      font-size: 11px;
      cursor: pointer;
    }
    .list {
      flex: 1;
      overflow-y: auto;
      padding: 4px;
    }
    .empty-state {
      padding: 16px;
      text-align: center;
      color: var(--text-tertiary);
      font-size: 12px;
    }
    .doc-item {
      padding: 8px 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-radius: 4px;
      font-size: 12px;
    }
    .doc-item:hover {
      background: var(--bg-tertiary);
    }
    .doc-name {
      flex: 1;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: var(--text-primary);
    }
    .badge {
      padding: 2px 6px;
      border-radius: 8px;
      font-size: 10px;
      font-weight: 500;
      margin-left: 6px;
      flex-shrink: 0;
    }
    .badge.ready { background: var(--success-color); color: white; }
    .badge.pending, .badge.indexing { background: var(--warning-color); color: black; }
    .badge.error { background: var(--error-color); color: white; }
    .badge.scanned { background: var(--text-tertiary); color: white; margin-left: 4px; }
    .delete-btn {
      background: none;
      border: none;
      color: var(--text-tertiary);
      cursor: pointer;
      font-size: 14px;
      padding: 0 4px;
    }
    .delete-btn:hover {
      color: var(--error-color);
    }
    input[type="file"] {
      display: none;
    }
  `;

  @state() private _documents: Document[] = [];

  connectedCallback() {
    super.connectedCallback();
    this._loadDocuments();
    this._startPolling();
  }

  private _pollIntervalId: ReturnType<typeof setInterval> | null = null;

  private _startPolling() {
    // Poll every 3 seconds for pending/indexing documents (Bug 8)
    if (!this._pollIntervalId) {
      this._pollIntervalId = setInterval(() => {
        const hasPending = this._documents.some(
          (d) => d.status === "pending" || d.status === "indexing"
        );
        if (hasPending) {
          this._loadDocuments();
        }
      }, 3000);
    }
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    if (this._pollIntervalId) {
      clearInterval(this._pollIntervalId);
      this._pollIntervalId = null;
    }
  }

  private async _loadDocuments() {
    try {
      const data = await listDocuments(1, 100);
      this._documents = data.items;
    } catch {
    }
  }

  private _triggerUpload() {
    const input = this.renderRoot.querySelector("input[type='file']") as HTMLInputElement;
    input?.click();
  }

  private async _onFileSelected(e: Event) {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;

    try {
      await uploadDocument(file);
      this._loadDocuments();
    } catch (err: any) {
      this.dispatchEvent(
        new CustomEvent("toast", {
          detail: { message: err.message || "Upload failed", type: "error" },
          bubbles: true,
          composed: true,
        })
      );
    }
    input.value = "";
  }

  private async _deleteDoc(id: string) {
    try {
      await deleteDocument(id);
      this._documents = this._documents.filter((d) => d.id !== id);
    } catch {
      // silently handle
    }
  }

  render() {
    return html`
      <div class="header">
        <h3>Documents</h3>
        <button class="upload-btn" @click=${this._triggerUpload}>+ Upload</button>
        <input type="file" accept=".pdf,.docx,.xlsx,.pptx,.txt,.md,.html,.htm,.csv,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.openxmlformats-officedocument.presentationml.presentation,text/plain,text/markdown,text/html,text/csv" @change=${this._onFileSelected} />
      </div>

      <div class="list">
        ${this._documents.length === 0
          ? html`<div class="empty-state">No documents uploaded yet</div>`
          : this._documents.map(
              (doc) => html`
                <div class="doc-item">
                  <span class="doc-name">${doc.filename}</span>
                  <span class="badge ${doc.status}">${doc.status}</span>
                  ${doc.is_scanned
                    ? html`<span class="badge scanned">scanned</span>`
                    : ""}
                  <button class="delete-btn" @click=${() => this._deleteDoc(doc.id)}>&times;</button>
                </div>
              `
            )}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "document-list": DocumentList;
  }
}
