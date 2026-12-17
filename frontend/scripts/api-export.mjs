// Export the backend's OpenAPI schema to openapi.json, with the
// project's own Python: the virtual environment at ../env when there is
// one (Windows or POSIX layout), else NEXORA_PYTHON, else python3 or
// python from the PATH.
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const backend = resolve(root, "backend");

const candidates = [
  process.env.NEXORA_PYTHON,
  resolve(root, "env", "Scripts", "python.exe"),
  resolve(root, "env", "bin", "python"),
  resolve(backend, ".venv", "Scripts", "python.exe"),
  resolve(backend, ".venv", "bin", "python"),
].filter(Boolean);

const python =
  candidates.find((path) => existsSync(path)) ??
  (process.platform === "win32" ? "python" : "python3");

const result = spawnSync(
  python,
  ["-m", "app.cli.export_openapi", resolve(root, "frontend", "openapi.json")],
  { cwd: backend, stdio: "inherit" },
);
if (result.error) {
  console.error(
    `Couldn't run ${python}: ${result.error.message}. Set NEXORA_PYTHON to the backend's Python.`,
  );
  process.exit(1);
}
process.exit(result.status ?? 1);
