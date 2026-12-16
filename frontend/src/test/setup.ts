import "@testing-library/jest-dom/vitest";

import { configure } from "@testing-library/react";

import { queryClient } from "@/app/queryClient";
import { chatStore } from "@/features/assistant/chat-store";
import { session } from "@/features/auth/session";

import { server } from "./server";

// Screens load on demand, and with every test file running in parallel
// an import can take several seconds on a busy machine. A real failure
// still fails, just later: findBy* waits up to 8 s.
configure({ asyncUtilTimeout: 8000 });

// jsdom has no matchMedia. Tests that need "dark system" set
// window.__prefersDark before rendering.
declare global {
  interface Window {
    __prefersDark?: boolean;
  }
}

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (query: string): MediaQueryList => ({
    matches: query.includes("dark") ? Boolean(window.__prefersDark) : false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }),
});

beforeEach(() => {
  window.__prefersDark = false;
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

// Browser APIs jsdom lacks, used by cmdk (scrollIntoView), Radix menus
// (pointer capture, ResizeObserver) and the router (scrollTo).
Element.prototype.scrollIntoView ??= function scrollIntoView() {};
Element.prototype.hasPointerCapture ??= () => false;
Element.prototype.releasePointerCapture ??= () => {};
window.scrollTo = () => {};
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  chatStore.reset();
  session.reset();
  queryClient.clear();
});
afterAll(() => server.close());
