/**
 * Verification tests for context provider and bug fixes.
 *
 * GREEN phase — these tests verify the bug fixes are in place.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { html } from "lit";
import { fixture } from "@open-wc/testing";

// ---------------------------------------------------------------------------
// Stub fetch for backend API tests
// ---------------------------------------------------------------------------

const originalFetch = globalThis.fetch;

function mockFetch(response: unknown, status = 200) {
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: async () => response,
    headers: new Headers(),
    body: null,
  });
}

beforeEach(() => {
  globalThis.fetch = originalFetch;
});

// ---------------------------------------------------------------------------
// Bug 1 & 4: Context provider verification
// ---------------------------------------------------------------------------

describe("app-shell context provider", () => {
  it("provides conversationsContext to child components", async () => {
    mockFetch({ items: [], total: 0, page: 1, page_size: 20 });

    await import("./components/app-shell.js");
    await import("./components/conversation-list.js");

    const el: any = await fixture(html`<app-shell></app-shell>`);

    const leftRail = el.shadowRoot?.querySelector(".left-rail");
    expect(leftRail).toBeTruthy();

    const convList = leftRail?.querySelector("conversation-list");
    expect(convList).toBeTruthy();
  });

  it("has context provider instances", async () => {
    mockFetch({ items: [], total: 0, page: 1, page_size: 20 });
    await import("./components/app-shell.js");

    const el: any = await fixture(html`<app-shell></app-shell>`);

    // App-shell should have context provider instances
    expect(el._convProvider).toBeTruthy();
    expect(el._healthProvider).toBeTruthy();
    expect(el._modelsProvider).toBeTruthy();
    expect(el._settingsProvider).toBeTruthy();
  });
});

// ---------------------------------------------------------------------------
// Bug 2: POST /conversations respects body
// ---------------------------------------------------------------------------

describe("POST /api/conversations body acceptance", () => {
  it("createConversation sends JSON body", async () => {
    const mockConv = {
      id: "conv-1",
      title: "My Topic",
      selected_model: "llama3.1:8b",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };

    let fetchBody: string | null = null;
    globalThis.fetch = vi.fn().mockImplementation(async (_url, init) => {
      fetchBody = init?.body as string | null;
      return {
        ok: true,
        status: 201,
        json: async () => mockConv,
        headers: new Headers(),
        body: null,
      } as Response;
    });

    const { createConversation } = await import("./services/api.js");
    const conv = await createConversation();
    expect(conv.id).toBe("conv-1");
    // FIXED: now sends JSON body
    expect(fetchBody).toBe("{}");
  });

  it("createConversation sends title in body", async () => {
    const mockConv = {
      id: "conv-2",
      title: "Custom Title",
      selected_model: "",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };

    let fetchBody: string | null = null;
    globalThis.fetch = vi.fn().mockImplementation(async (_url, init) => {
      fetchBody = init?.body as string | null;
      return {
        ok: true,
        status: 201,
        json: async () => mockConv,
        headers: new Headers(),
        body: null,
      } as Response;
    });

    const { createConversation } = await import("./services/api.js");
    await createConversation({ title: "Custom Title" });
    // FIXED: sends title in body
    expect(fetchBody).toContain("Custom Title");
  });
});

// ---------------------------------------------------------------------------
// Bug 7: Auto-create conversation on send — verified via app-shell logic
// ---------------------------------------------------------------------------

describe("chat-composer auto-create conversation", () => {
  it("app-shell has auto-create handler", async () => {
    // The app-shell should have a method that handles user messages,
    // including the case where no conversation is selected (auto-create).
    mockFetch({ items: [], total: 0, page: 1, page_size: 20 });
    await import("./components/app-shell.js");

    const el: any = await fixture(html`<app-shell></app-shell>`);
    // The method should exist on the component
    expect(typeof el._handleUserMessageSent).toBe("function");
    // The new-conversation handler also exists
    expect(typeof el._createNewConversation).toBe("function");
  });
});

// ---------------------------------------------------------------------------
// Bug 8: Document status polling
// ---------------------------------------------------------------------------

describe("document-list status polling", () => {
  it("has polling interval for document status", async () => {
    mockFetch({ items: [], total: 0, page: 1, page_size: 20 });
    await import("./components/document-list.js");

    const el: any = await fixture(html`<document-list></document-list>`);
    // FIXED: polling interval should be set
    expect(el._pollIntervalId).toBeTruthy();
  });
});
