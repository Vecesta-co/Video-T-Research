// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

import { defineConfig, devices } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const webRoot = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(webRoot, "..");
const dataDir = process.env.VTR_E2E_DATA_DIR ?? path.join(repoRoot, ".e2e-data");
const python =
  process.env.VTR_PYTHON ??
  (process.platform === "win32"
    ? path.join(repoRoot, ".venv", "Scripts", "python.exe")
    : path.join(repoRoot, ".venv", "bin", "python"));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:8877",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "mobile-chromium",
      use: { ...devices["Pixel 7"] },
    },
  ],
  webServer: {
    command: `"${python}" -m video_t_research.cli.main --data-dir "${dataDir}" serve --no-open --host 127.0.0.1 --port 8877`,
    cwd: repoRoot,
    url: "http://127.0.0.1:8877/api/health",
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      VTR_FAKE_PROVIDERS: "1",
      VTR_OFFLINE: "1",
      VTR_DATA_DIR: dataDir,
      VTR_CONFIG_FILE: path.join(dataDir, "config.json"),
      PYTHON_KEYRING_BACKEND: "keyring.backends.null.Keyring",
      OPENAI_API_KEY: "",
      ANTHROPIC_API_KEY: "",
      GEMINI_API_KEY: "",
      NVIDIA_API_KEY: "",
      DEEPSEEK_API_KEY: "",
      LMSTUDIO_API_KEY: "",
      VLLM_API_KEY: "",
      VTR_CUSTOM_API_KEY: "",
    },
  },
});
