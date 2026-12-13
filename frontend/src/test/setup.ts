import "@testing-library/jest-dom/vitest";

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
