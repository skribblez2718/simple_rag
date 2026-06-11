/**
 * Source chip — a clickable citation badge under assistant messages.
 *
 * Displays filename + page. Clicking opens the right-rail source panel.
 */
import { LitElement, html, css } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Citation } from "../services/api";

@customElement("source-chip")
export class SourceChip extends LitElement {
  static styles = css`
    :host {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 3px 8px;
      border-radius: 12px;
      background: var(--bg-tertiary);
      color: var(--text-secondary);
      font-size: 11px;
      cursor: pointer;
      transition: all 0.15s;
      border: 1px solid var(--border-color);
    }
    :host(:hover) {
      background: var(--accent-color);
      color: white;
      border-color: var(--accent-color);
    }
    .filename {
      font-weight: 500;
      max-width: 120px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .page {
      opacity: 0.8;
    }
  `;

  @property({ type: Object }) citation!: Citation;

  private _sanitizeFilename(name: string): string {
    // Strip HTML tags and control characters from filename
    return name.replace(/<[^>]*>/g, "").replace(/[\x00-\x1f]/g, "");
  }

  render() {
    const c = this.citation;
    return html`
      <span class="filename">${this._sanitizeFilename(c.filename || "unknown")}</span>
      ${c.page ? html`<span class="page">p.${c.page}</span>` : ""}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "source-chip": SourceChip;
  }
}
