/**
 * Source panel — right-rail panel showing full citation metadata.
 *
 * Displayed when a source chip is clicked. Shows:
 * - document_id, filename, page, chunk_index, excerpt
 */
import { LitElement, html, css } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Citation } from "../services/api";

@customElement("source-panel")
export class SourcePanel extends LitElement {
  static styles = css`
    :host {
      display: flex;
      flex-direction: column;
      flex: 1;
      min-height: 0;
    }
    .header {
      padding: 12px 16px;
      border-bottom: 1px solid var(--border-color);
    }
    .header h3 {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
    }
    .content {
      flex: 1;
      overflow-y: auto;
      padding: 16px;
    }
    .empty-state {
      color: var(--text-tertiary);
      font-size: 13px;
      text-align: center;
      padding: 32px 16px;
    }
    .citation-detail {
      margin-bottom: 16px;
      padding: 12px;
      background: var(--bg-primary);
      border-radius: 8px;
      border: 1px solid var(--border-color);
    }
    .field {
      margin-bottom: 6px;
      font-size: 12px;
    }
    .field-label {
      font-weight: 600;
      color: var(--text-secondary);
      margin-right: 4px;
    }
    .field-value {
      color: var(--text-primary);
      word-break: break-word;
    }
    .excerpt {
      margin-top: 8px;
      padding: 8px;
      background: var(--bg-secondary);
      border-radius: 4px;
      font-size: 12px;
      line-height: 1.5;
      white-space: pre-wrap;
      color: var(--text-primary);
    }
  `;

  @property({ type: Object }) citation: Citation | null = null;

  render() {
    if (!this.citation) {
      return html`
        <div class="header"><h3>Source Details</h3></div>
        <div class="content">
          <div class="empty-state">Click a source chip to view citation details</div>
        </div>
      `;
    }

    const c = this.citation;
    return html`
      <div class="header"><h3>Source Details</h3></div>
      <div class="content">
        <div class="citation-detail">
          <div class="field">
            <span class="field-label">Document:</span>
            <span class="field-value">${c.filename || "unknown"}</span>
          </div>
          <div class="field">
            <span class="field-label">Page:</span>
            <span class="field-value">${c.page || "N/A"}</span>
          </div>
          <div class="field">
            <span class="field-label">Chunk:</span>
            <span class="field-value">#${c.chunk_index ?? "N/A"}</span>
          </div>
          <div class="field">
            <span class="field-label">Document ID:</span>
            <span class="field-value" style="font-family: monospace; font-size: 11px;">${c.document_id || "N/A"}</span>
          </div>
          ${c.excerpt
            ? html`<div class="excerpt">${c.excerpt}</div>`
            : ""}
        </div>
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "source-panel": SourcePanel;
  }
}
