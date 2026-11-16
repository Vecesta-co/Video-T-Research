// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/**
 * Full smoke flow against the built SPA and the local API.
 *
 * The API runs with deterministic fake providers and an isolated data folder,
 * so the test exercises ingest, ffprobe, audio, frames, STT, Moments, synthesis,
 * indexing, report rendering, evidence search, streamed chat, mind map, library,
 * settings, and the theme toggle without a model server or network.
 */

import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const sample = path.join(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "samples",
  "sample.mp4",
);

test.describe("Video-T-Research smoke", () => {
  test.beforeEach(async ({ request }) => {
    // Keep runs independent: the API uses an isolated data directory, but a
    // failed run can leave a finished job behind for the next browser session.
    const response = await request.get("/api/jobs");
    expect(response.ok()).toBeTruthy();
    const payload = (await response.json()) as { jobs?: Array<{ job_id: string }> };
    for (const job of payload.jobs ?? []) {
      const deleted = await request.delete(`/api/jobs/${encodeURIComponent(job.job_id)}`);
      expect(deleted.ok()).toBeTruthy();
    }
  });

  test("upload, research, ask, and manage a video", async ({ page }) => {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: /Ask better questions of every video/ }),
    ).toBeVisible();
    await expect(page.getByText("Local-first research").first()).toBeVisible();

    await page.getByLabel("Choose a video or audio file").setInputFiles(sample);
    await expect(page.getByText("sample.mp4")).toBeVisible();
    await page.getByRole("button", { name: "Start research" }).click();

    await page.waitForURL(/#\/processing\/[^/]+/, { timeout: 60_000 });
    await expect(page.getByRole("heading", { name: "sample.mp4" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Open workspace" })).toBeVisible({
      timeout: 180_000,
    });

    await page.getByRole("button", { name: "Open workspace" }).click();
    await page.waitForURL(/#\/workspace\/[^/]+/);
    await expect(page.getByText("Research workspace", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Thesis" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Executive summary" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Chapters" })).toBeVisible();

    await page.getByRole("tab", { name: /Evidence/ }).click();
    await expect(page.getByRole("heading", { name: /Moments? across/ })).toBeVisible();
    await page.getByLabel("Search evidence").fill("Revenue");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByRole("heading", { name: /result/ })).toBeVisible();
    await expect(
      page
        .locator("#panel-evidence > div:not([hidden])")
        .getByText(/Revenue grew 42 percent/)
        .first(),
    ).toBeVisible();

    await page.getByRole("tab", { name: /Ask/ }).click();
    await page.getByLabel("Question").fill("What did revenue do in the briefing?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByRole("button", { name: "Copy answer" }).first()).toBeVisible({
      timeout: 60_000,
    });
    await expect(page.getByText("Sources").first()).toBeVisible();

    await page.getByRole("tab", { name: /Map/ }).click();
    await expect(
      page.getByRole("img", { name: "Mind map of the research report" }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { name: "Entity co-occurrence" })).toBeVisible();

    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "Library", exact: true })
      .click();
    await page.waitForURL(/#\/library/);
    await expect(page.getByRole("heading", { name: "Library" })).toBeVisible();
    await expect(page.getByText("sample.mp4").first()).toBeVisible();
    await expect(page.getByText("Ready", { exact: true }).first()).toBeVisible();

    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "Settings", exact: true })
      .click();
    await page.waitForURL(/#\/settings/);
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
    await expect(page.getByText("Model slots")).toBeVisible();
    await expect(page.getByText("Providers & API keys")).toBeVisible();
    await expect(page.getByText("Local data")).toBeVisible();

    await page.getByRole("button", { name: /light theme/i }).click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);
    await page.getByRole("button", { name: /dark theme/i }).click();
    await expect(page.locator("html")).toHaveClass(/dark/);

    await page.getByRole("button", { name: "Keyboard shortcuts" }).click();
    await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeHidden();
  });
});
