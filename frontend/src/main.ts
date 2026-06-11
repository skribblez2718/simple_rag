/**
 * Simple RAG — main entry point.
 *
 * Registers all Lit components and wires up the application-level
 * event handling for health checks, banner display, and routing.
 */
import "./components/theme-provider.js";
import "./components/app-shell.js";
import "./components/conversation-list.js";
import "./components/conversation-item.js";
import "./components/chat-thread.js";
import "./components/chat-message.js";
import "./components/chat-composer.js";
import "./components/source-chip.js";
import "./components/source-panel.js";
import "./components/run-state-panel.js";
import "./components/document-list.js";
import "./components/settings-page.js";
import "./components/model-picker.js";

import { getHealth } from "./services/api.js";

// ---------------------------------------------------------------------------
// Bootstrap: check health and show banners
// ---------------------------------------------------------------------------

async function checkHealth() {
  try {
    const health = await getHealth();
    const shell = document.querySelector("app-shell") as any;
    if (shell) {
      shell.showOllamaBanner = !health.ollama_reachable;
      shell.showEmbeddingBanner = !health.embedding_model_available;
    }
  } catch {
    // Health check failed — Ollama is likely unreachable
    const shell = document.querySelector("app-shell") as any;
    if (shell) {
      shell.showOllamaBanner = true;
    }
  }
}

// Run health check on load
checkHealth();

// Refresh health every 30 seconds
setInterval(checkHealth, 30_000);
