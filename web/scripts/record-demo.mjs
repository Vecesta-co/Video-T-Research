// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/**
 * Record a scripted product tour with Playwright.
 *
 * This is intentionally separate from the test suite: it takes about a minute,
 * writes a media file, and must never make CI flaky. It starts the local server
 * with deterministic fake providers, uploads the sample fixture, waits for a
 * real job, tours every screen, and writes docs/screenshots/demo.webm.
 *
 * Usage, from the web/ directory:
 *   node scripts/record-demo.mjs
 *   node scripts/record-demo.mjs --out ../docs/screenshots/demo.webm
 */

import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const here = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(here, "..");
const repoRoot = path.resolve(webRoot, "..");
const sample = path.join(repoRoot, "samples", "sample.mp4");

const args = new Map();
for (let index = 2; index < process.argv.length; index += 1) {
  const key = process.argv[index];
  if (key.startsWith("--")) {
    args.set(key.slice(2), process.argv[index + 1]);
    index += 1;
  }
}

const port = args.get("port") ?? "8879";
const outPath = path.resolve(
  args.get("out") ?? path.join(repoRoot, "docs", "screenshots", "demo.webm"),
);
const dataDir = path.join(repoRoot, ".e2e-data-demo");
const videoDir = path.join(webRoot, "test-results", "demo-video");
const python =
  process.env.VTR_PYTHON ??
  path.join(
    repoRoot,
    ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
  );

function pause(page, milliseconds) {
  return page.waitForTimeout(milliseconds);
}

async function waitForHealth(url) {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        return;
      }
    } catch {
      // Server is still starting.
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`server did not become healthy at ${url}`);
}

fs.rmSync(dataDir, { recursive: true, force: true });
fs.rmSync(videoDir, { recursive: true, force: true });
fs.mkdirSync(path.dirname(outPath), { recursive: true });

const server = spawn(
  python,
  [
    "-m",
    "video_t_research.cli.main",
    "--data-dir",
    dataDir,
    "serve",
    "--no-open",
    "--host",
    "127.0.0.1",
    "--port",
    port,
  ],
  {
    cwd: repoRoot,
    env: {
      ...process.env,
      VTR_FAKE_PROVIDERS: "1",
      VTR_OFFLINE: "1",
      VTR_DATA_DIR: dataDir,
      VTR_CONFIG_FILE: path.join(dataDir, "config.json"),
    },
    stdio: ["ignore", "pipe", "pipe"],
  },
);

let browser;
try {
  await waitForHealth(`http://127.0.0.1:${port}/api/health`);

  browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: videoDir, size: { width: 1280, height: 720 } },
  });
  const page = await context.newPage();

  await page.goto(`http://127.0.0.1:${port}/`);
  await page.getByRole("heading", { name: /Ask better questions of every video/ }).waitFor();
  await pause(page, 1800);

  await page.getByLabel("Choose a video or audio file").setInputFiles(sample);
  await page.getByText("sample.mp4").waitFor();
  await pause(page, 900);
  await page.getByRole("button", { name: "Start research" }).click();
  await page.waitForURL(/#\/processing\/[^/]+/, { timeout: 60_000 });
  await page.getByRole("button", { name: "Open workspace" }).waitFor({ timeout: 180_000 });
  await pause(page, 1400);

  await page.getByRole("button", { name: "Open workspace" }).click();
  await page.waitForURL(/#\/workspace\/[^/]+/);
  await page.getByRole("heading", { name: "Thesis" }).waitFor();
  await pause(page, 2200);

  await page.getByRole("tab", { name: /Evidence/ }).click();
  await page.getByRole("heading", { name: /Moments? across/ }).waitFor();
  await pause(page, 900);
  await page.getByLabel("Search evidence").fill("Revenue");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("heading", { name: /result/ }).waitFor();
  await pause(page, 2000);

  await page.getByRole("tab", { name: /Ask/ }).click();
  await page.getByLabel("Question").fill("What did revenue do in the briefing?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.getByRole("button", { name: "Copy answer" }).first().waitFor({ timeout: 60_000 });
  await pause(page, 2200);

  await page.getByRole("tab", { name: /Map/ }).click();
  await page.getByRole("img", { name: "Mind map of the research report" }).waitFor();
  await pause(page, 1800);

  await page
    .getByRole("navigation", { name: "Primary" })
    .getByRole("link", { name: "Library", exact: true })
    .click();
  await page.waitForURL(/#\/library/);
  await pause(page, 1800);

  await page
    .getByRole("navigation", { name: "Primary" })
    .getByRole("link", { name: "Settings", exact: true })
    .click();
  await page.waitForURL(/#\/settings/);
  await pause(page, 1400);
  await page.getByRole("button", { name: /light theme/i }).click();
  await pause(page, 1200);
  await page.getByRole("button", { name: /dark theme/i }).click();
  await pause(page, 1200);

  const video = page.video();
  if (!video) {
    throw new Error("Playwright did not create a video");
  }
  await page.close();
  const recorded = await video.path();
  await context.close();
  fs.copyFileSync(recorded, outPath);
  console.log(`wrote ${outPath} (${fs.statSync(outPath).size} bytes)`);
} finally {
  if (browser) {
    await browser.close().catch(() => undefined);
  }
  server.kill();
  fs.rmSync(dataDir, { recursive: true, force: true });
}
