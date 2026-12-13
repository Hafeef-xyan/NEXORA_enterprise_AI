/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API origin when it differs from the app's (see src/lib/api/client.ts). */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
