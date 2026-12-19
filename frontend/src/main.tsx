// First: configures zod before any module parses with it.
import "./lib/zod-config";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./app/App";
import { ForbiddenError } from "./app/pages/forbidden";
import "./styles/index.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element in index.html");

createRoot(root, {
  // React logs every error a boundary catches. A screen the role doesn't
  // include is an expected outcome, shown as its own page, so keep it out
  // of the console; anything else is still reported.
  onCaughtError(error, info) {
    if (error instanceof ForbiddenError) return;
    console.error(error, info.componentStack);
  },
}).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
