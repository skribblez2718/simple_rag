/**
 * Theme provider — manages light/dark/system theme.
 *
 * Sets CSS custom properties on <html> and provides theme context.
 */
import { LitElement, html, css } from "lit";
import { customElement, state } from "lit/decorators.js";
import { ContextProvider } from "@lit/context";
import { themeContext, type ThemeState } from "../context/app-context";

const THEME_KEY = "simple-rag-theme";

@customElement("theme-provider")
export class ThemeProvider extends LitElement {
  static styles = css`
    :host {
      display: contents;
    }
  `;

  private _provider = new ContextProvider(this, { context: themeContext });

  @state()
  private _themeState: ThemeState = { theme: "system", resolved: "light" };

  constructor() {
    super();
    const saved = localStorage.getItem(THEME_KEY) as ThemeState["theme"] | null;
    if (saved && ["light", "dark", "system"].includes(saved)) {
      this._themeState.theme = saved;
    }
    this._resolveTheme();
    this._provider.setValue(this._themeState);

    // Listen for system preference changes
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (this._themeState.theme === "system") {
        this._resolveTheme();
      }
    });
  }

  private _resolveTheme() {
    const resolved =
      this._themeState.theme === "system"
        ? window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light"
        : this._themeState.theme;
    this._themeState = { ...this._themeState, resolved };
    document.documentElement.setAttribute("data-theme", resolved);
    this._provider.setValue(this._themeState);
  }

  setTheme(theme: ThemeState["theme"]) {
    this._themeState = { ...this._themeState, theme };
    localStorage.setItem(THEME_KEY, theme);
    this._resolveTheme();
  }

  render() {
    return html`<slot></slot>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "theme-provider": ThemeProvider;
  }
}
