/**
 * Run state panel — per-turn status timeline in the right rail.
 *
 * Reads from the streaming context (provided by app-shell) to show
 * the current execution phase. When a new phase arrives, it appends
 * to the local timeline; when the stream ends, it auto-clears.
 */
import { LitElement, html, css } from "lit";
import { customElement, state } from "lit/decorators.js";
import { consume } from "@lit/context";
import { streamingContext, type StreamingState } from "../context/app-context";

interface StatusEvent {
  phase: string;
  message: string;
  timestamp: number;
}

@customElement("run-state-panel")
export class RunStatePanel extends LitElement {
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
    }
    .header h3 {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
    }
    .timeline {
      flex: 1;
      overflow-y: auto;
      padding: 0 16px 16px;
    }
    .empty-state {
      color: var(--text-tertiary);
      font-size: 13px;
      text-align: center;
      padding: 16px;
    }
    .event {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 6px 0;
      font-size: 12px;
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      flex-shrink: 0;
    }
    .dot.loading { background: var(--text-tertiary); }
    .dot.retrieving { background: var(--warning-color); }
    .dot.no_sources { background: var(--warning-color); }
    .dot.drafting { background: var(--accent-color); }
    .dot.warmup { background: var(--warning-color); }
    .dot.done { background: var(--success-color); }
    .dot.error { background: var(--error-color); }
    .phase-name {
      font-weight: 500;
      color: var(--text-primary);
      text-transform: capitalize;
    }
    .phase-msg {
      color: var(--text-tertiary);
      font-size: 11px;
    }
  `;

  @consume({ context: streamingContext, subscribe: true })
  @state()
  private _streaming!: StreamingState;

  @state() private _events: StatusEvent[] = [];
  @state() private _previousConvId: string | null = null;

  updated(changed: Map<string, unknown>) {
    if (!changed.has("_streaming") || !this._streaming) return;
    // When the conversation changes, clear the timeline
    if (this._streaming.activeConvId !== this._previousConvId) {
      this._previousConvId = this._streaming.activeConvId;
      this._events = [];
      if (this._streaming.activeConvId) {
        this._events.push({ phase: this._streaming.phase || "starting", message: "...", timestamp: Date.now() });
      }
      return;
    }
    // Append new phase events as they arrive
    if (this._streaming.phase && this._streaming.isStreaming) {
      const last = this._events[this._events.length - 1];
      if (!last || last.phase !== this._streaming.phase) {
        this._events = [
          ...this._events,
          {
            phase: this._streaming.phase,
            message: this._streamMessage(this._streaming.phase),
            timestamp: Date.now(),
          },
        ];
      }
    }
  }

  private _streamMessage(phase: string): string {
    switch (phase) {
      case "loading": return "Loading conversation context...";
      case "retrieving": return "Searching documents...";
      case "no_sources": return "No relevant information found";
      case "drafting": return "Generating response...";
      case "warmup": return "Model is warming up...";
      case "done": return "Response complete";
      default: return phase;
    }
  }

  render() {
    return html`
      <div class="header"><h3>Run State</h3></div>
      <div class="timeline">
        ${this._events.length === 0
          ? html`<div class="empty-state">Send a message to see execution progress</div>`
          : this._events.map(
              (e) => html`
                <div class="event">
                  <div class="dot ${e.phase}"></div>
                  <span class="phase-name">${e.phase}</span>
                  <span class="phase-msg">${e.message}</span>
                </div>
              `
            )}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "run-state-panel": RunStatePanel;
  }
}
