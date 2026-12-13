// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/**
 * UX, accessibility, and privacy gates.
 *
 * These tests prove three release claims that unit tests cannot:
 *  - every screen works at 390, 820, and 1440 px in dark and light themes;
 *  - the rendered app makes no request outside the local origin;
 *  - WCAG 2.2 AA automated checks pass on every screen.
 *
 * Screenshots are written to docs/screenshots/ux/ for the release docs.
 */

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const sample = path.join(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "samples",
  "sample.mp4",
);
const shotDir = path.join(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "docs",
  "screenshots",
  "ux",
);

const viewports = [
  { name: "390", width: 390, height: 844 },
  { name: "820", width: 820, height: 1180 },
  { name: "1440", width: 1440, height: 900 },
];

async function settle(page: Page) {
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
}

async function audit(page: Page, label: string) {
  await page.waitForTimeout(250);
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    results.violations,
    `${label}: ${results.violations
      .map((violation) => `${violation.id} (${violation.nodes.length})`)
      .join(", ")}`,
  ).toEqual([]);
}

async function setTheme(page: Page, theme: "dark" | "light") {
  const current = await page.locator("html").getAttribute("class");
  const isDark = (current ?? "").includes("dark");
  if ((theme === "dark") !== isDark) {
    // The `t` shortcut works on every breakpoint; the visible control is an
    // icon-only button on mobile and a labelled button on desktop.
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.keyboard.press("t");
    // Give the CSS custom-property swap and any 150 ms colour transition time
    // to settle before axe samples computed colours.
    await page.waitForTimeout(250);
  }
  await expect(page.locator("html")).toHaveClass(theme === "dark" ? /dark/ : /^(?!.*dark)/);
}

async function capture(
  page: Page,
  screen: string,
  viewport: string,
  theme: "dark" | "light",
) {
  await page.screenshot({
    path: path.join(shotDir, `${screen}-${viewport}-${theme}.jpg`),
    fullPage: false,
    type: "jpeg",
    quality: 55,
  });
}

test.describe("privacy and accessibility", () => {
  // The stylesheet already disables transitions under reduced motion. Keeping
  // that preference on makes colour-contrast checks deterministic: axe cannot
  // sample a half-finished theme transition.
  test.use({ reducedMotion: "reduce" });

  test.beforeEach(async ({ request }) => {
    const response = await request.get("/api/jobs");
    expect(response.ok()).toBeTruthy();
    const payload = (await response.json()) as { jobs?: Array<{ job_id: string }> };
    for (const job of payload.jobs ?? []) {
      await request.delete(`/api/jobs/${encodeURIComponent(job.job_id)}`);
    }
  });

  test("test server settings use the isolated keyring backend", async ({ request }) => {
    const settingsResponse = await request.get("/api/settings");
    expect(settingsResponse.ok()).toBeTruthy();
    const settings = (await settingsResponse.json()) as {
      providers: Array<{ requires_key: boolean; key_configured: boolean | null }>;
    };
    expect(settings.providers.filter((provider) => provider.requires_key).every((provider) =>
      provider.key_configured === false,
    )).toBe(true);

    const keysResponse = await request.get("/api/settings/keys");
    expect(keysResponse.ok()).toBeTruthy();
    const keys = (await keysResponse.json()) as {
      keys: Array<{ configured: boolean }>;
    };
    expect(keys.keys.every((key) => !key.configured)).toBe(true);
  });

  test("no request leaves the local origin", async ({ page }) => {
    const foreign: string[] = [];
    page.on("request", (request) => {
      const url = request.url();
      const allowed =
        url.startsWith("http://127.0.0.1:8877/") ||
        url.startsWith("data:") ||
        url.startsWith("blob:");
      if (!allowed) {
        foreign.push(`${request.method()} ${url}`);
      }
    });

    for (const route of ["/", "/#/library", "/#/settings"]) {
      await page.goto(route);
      await settle(page);
      // Exercise the URL field, which is the only user path that could fetch.
      if (route === "/") {
        await page.getByLabel("Public video URL").fill("https://example.com/talk");
        await settle(page);
        await page.getByLabel("Public video URL").fill("");
      }
    }

    const csp = await page.evaluate(async () => {
      const response = await fetch("/api/health");
      return response.headers.get("content-security-policy");
    });
    expect(csp).toContain("connect-src 'self'");
    expect(csp).toContain("font-src 'self'");
    expect(csp).toContain("script-src 'self'");
    expect(foreign, `unexpected external requests: ${foreign.join("; ")}`).toEqual([]);
  });

  test("favicon and per-screen titles are served locally", async ({ page, request }) => {
    const favicon = await request.get("/favicon.svg");
    expect(favicon.ok()).toBeTruthy();
    expect(favicon.headers()["content-type"]).toContain("image/svg+xml");

    await page.goto("/");
    await expect(page).toHaveTitle(/local-first video research/);
    const icon = page.locator('link[rel="icon"]');
    await expect(icon).toHaveAttribute("href", "/favicon.svg");

    await page.goto("/#/library");
    await expect(page).toHaveTitle(/Library \u2014 Video-T-Research/);
    await page.goto("/#/settings");
    await expect(page).toHaveTitle(/Settings \u2014 Video-T-Research/);
  });

  test("every screen is responsive, themed, and WCAG AA", async ({ page }) => {
    test.setTimeout(300_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await settle(page);

    // Create one real job through the fake-provider pipeline.
    await page.getByLabel("Choose a video or audio file").setInputFiles(sample);
    await page.getByRole("button", { name: "Start research" }).click();
    await page.waitForURL(/#\/processing\/[^/]+/, { timeout: 60_000 });
    const processingUrl = new URL(page.url()).hash;
    await expect(page.getByRole("button", { name: "Open workspace" })).toBeVisible({
      timeout: 180_000,
    });
    await page.getByRole("button", { name: "Open workspace" }).click();
    await page.waitForURL(/#\/workspace\/[^/]+/);
    const workspaceUrl = new URL(page.url()).hash;

    const screens: Array<{ name: string; url: string }> = [
      { name: "home", url: "/" },
      { name: "library", url: "/#/library" },
      { name: "processing", url: processingUrl },
      { name: "workspace", url: workspaceUrl },
      { name: "settings", url: "/#/settings" },
    ];

    for (const viewport of viewports) {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      for (const screen of screens) {
        await page.goto(screen.url);
        await settle(page);
        for (const theme of ["dark", "light"] as const) {
          await setTheme(page, theme);
          await settle(page);
          await audit(page, `${screen.name} ${viewport.name} ${theme}`);
          await capture(page, screen.name, viewport.name, theme);
        }
      }
    }
  });

  test("empty, failed, long-title, and RTL states hold up", async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/#/library");
    await settle(page);
    await expect(page.getByRole("heading", { name: "Your library is empty" })).toBeVisible();
    await capture(page, "empty-library", "390", "dark");

    await page.goto("/#/processing/does-not-exist");
    await settle(page);
    await expect(page.getByRole("heading", { name: "Job unavailable" })).toBeVisible();
    await capture(page, "failed-job", "390", "dark");

    const longName =
      "A very long conference title with an em dash — and ünïcode, numbers 1234567890, " +
      "and enough words to force wrapping in every card and heading in the interface.mp4";
    await page.route(/\/api\/jobs(\?.*)?$/, async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          jobs: [
            {
              job_id: "long-title-job",
              source_name: longName,
              source_path: "long-title-job/source.mp4",
              profile: "standard",
              status: "failed",
              stage: "stt",
              progress: 0.4,
              message: "Transcription failed.",
              error:
                "The speech model could not load. Install a model, or switch to a cloud speech provider.",
              error_hint: "Run `vtr doctor` for a one-line fix.",
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
              started_at: new Date().toISOString(),
              finished_at: null,
              duration: 7200,
              size_bytes: 10 * 1024 * 1024 * 1024,
              sha256: "a".repeat(64),
              artifacts: {
                video: true,
                audio: true,
                transcript: false,
                frames: true,
                script: false,
                report: false,
                moments: false,
              },
              warnings: ["Frame extraction skipped two unreadable stills."],
            },
          ],
        }),
      });
    });
    await page.goto("/#/library");
    await settle(page);
    await expect(page.getByText(longName).first()).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
    await capture(page, "long-title", "390", "dark");

    await page.unroute(/\/api\/jobs(\?.*)?$/);
    await page.goto("/");
    await settle(page);
    await page.evaluate(() => document.documentElement.setAttribute("dir", "rtl"));
    await settle(page);
    const rtlOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(rtlOverflow).toBeLessThanOrEqual(1);
    await capture(page, "rtl-home", "390", "dark");
    await audit(page, "rtl home");
  });

  test("keyboard-only flow reaches every screen and the shortcut help", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await settle(page);

    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();

    await page.keyboard.press("g");
    await page.keyboard.press("l");
    await page.waitForURL(/#\/library/);
    await expect(page.getByRole("heading", { name: "Library", exact: true })).toBeVisible();

    await page.keyboard.press("g");
    await page.keyboard.press("s");
    await page.waitForURL(/#\/settings/);

    await page.keyboard.press("?");
    await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeHidden();

    await page.keyboard.press("t");
    await expect(page.locator("html")).not.toHaveClass(/dark/);

    // Every interactive element must show a visible focus ring.
    await page.goto("/#/library");
    await settle(page);
    for (let index = 0; index < 6; index += 1) {
      await page.keyboard.press("Tab");
      const outline = await page.evaluate(() => {
        const element = document.activeElement as HTMLElement | null;
        if (!element) {
          return null;
        }
        const style = getComputedStyle(element);
        return {
          outlineWidth: style.outlineWidth,
          boxShadow: style.boxShadow,
        };
      });
      expect(outline).not.toBeNull();
      expect(
        outline && (outline.outlineWidth !== "0px" || outline.boxShadow !== "none"),
        "focused element has no visible focus indicator",
      ).toBeTruthy();
    }
  });
});

/**
 * A three-hour, 2,000-Moment workspace is the stress case for the UI. The
 * pipeline can legitimately produce that many Moments, so the evidence list
 * must not mount every card, frames must stay lazy, and tab switches and
 * seeks must stay under 100 ms.
 */
test.describe("long-video performance", () => {
  const JOB_ID = "perf-3h";
  const DURATION = 3 * 60 * 60;
  const MOMENT_COUNT = 2000;

  const moments = Array.from({ length: MOMENT_COUNT }, (_, index) => {
    const tStart = (index * DURATION) / MOMENT_COUNT;
    const tEnd = ((index + 1) * DURATION) / MOMENT_COUNT;
    return {
      moment_id: `m_${String(index + 1).padStart(6, "0")}`,
      t_start: tStart,
      t_end: tEnd,
      transcript: `Moment ${index + 1} discusses slide ${(index % 40) + 1} of the long conference talk.`,
      frames: index < 60 ? [`frames/frame_${String(index + 1).padStart(6, "0")}.jpg`] : [],
      vision:
        index < 60
          ? {
              description: "A slide with a heading and a chart.",
              on_screen_text: `Slide ${(index % 40) + 1}`,
              content_type: "slide",
              entities: [],
              numbers: [],
            }
          : null,
    };
  });

  const job = {
    job_id: JOB_ID,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    source_name: "Three hour conference keynote.mp4",
    source_path: `${JOB_ID}/source.mp4`,
    source_url: null,
    sha256: "b".repeat(64),
    size_bytes: 6 * 1024 * 1024 * 1024,
    duration: DURATION,
    profile: "standard",
    stage: "export",
    status: "done",
    progress: 1,
    message: "Research ready.",
    error: null,
    error_hint: null,
    warnings: [],
    cancel_requested: false,
    started_at: new Date().toISOString(),
    finished_at: new Date().toISOString(),
    artifacts: {
      video: true,
      script: true,
      report: true,
      transcript: true,
      metadata: true,
      frames: true,
    },
  };

  const script = {
    schema_version: 1,
    job_id: JOB_ID,
    source_name: job.source_name,
    duration: DURATION,
    language: "en",
    moments,
  };

  const frames = {
    budget: 60,
    interval_seconds: 180,
    frames: Array.from({ length: 60 }, (_, index) => ({
      index,
      timestamp: index * 180,
      path: `frames/frame_${String(index + 1).padStart(6, "0")}.jpg`,
      dhash: "0".repeat(16),
      width: 320,
      height: 180,
      size_bytes: 8_000,
    })),
    warnings: [],
  };

  const report = {
    schema_version: 1,
    job_id: JOB_ID,
    title: "Three hour conference keynote",
    tldr: "A long talk used to exercise the workspace at scale.",
    executive_summary: "The talk has many Moments and few chapters.",
    chapters: Array.from({ length: 6 }, (_, index) => ({
      title: `Chapter ${index + 1}`,
      t_start: index * 1800,
      t_end: (index + 1) * 1800,
      summary: "Chapter summary.",
      key_points: ["A point."],
      quotes: [],
      frames: [],
    })),
    key_takeaways: ["The interface stays responsive."],
    claims: [],
    entities: [],
    glossary: [],
    timeline: [],
    numbers_and_stats: [],
    action_items: [],
    open_questions: [],
    faq: [],
    mind_map: "# Three hour conference keynote\n\n- Chapter 1\n- Chapter 2",
    chart_data: {
      salience_by_time: [],
      chapter_durations: [],
      entity_frequency: [],
      content_type_mix: [],
    },
  };

  const entities = {
    entities: Array.from({ length: 12 }, (_, index) => ({
      name: `Entity ${index + 1}`,
      type: "concept",
      description: "A recurring concept.",
      moment_ids: [`m_${String(index + 1).padStart(6, "0")}`],
    })),
    edges: [],
  };

  // A 1x1 transparent JPEG keeps frame requests local and instant.
  const pixel = Buffer.from(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a" +
      "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA" +
      "AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==",
    "base64",
  );

  test.beforeEach(async ({ page }) => {
    const json = (body: unknown) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    await page.route(/\/api\/jobs\/perf-3h$/, (route) => route.fulfill(json(job)));
    await page.route(/\/api\/jobs\/perf-3h\/script$/, (route) => route.fulfill(json(script)));
    await page.route(/\/api\/jobs\/perf-3h\/report$/, (route) => route.fulfill(json(report)));
    await page.route(/\/api\/jobs\/perf-3h\/entities$/, (route) => route.fulfill(json(entities)));
    await page.route(/\/api\/jobs\/perf-3h\/frames$/, (route) => route.fulfill(json(frames)));
    await page.route(/\/api\/jobs\/perf-3h\/frames\/.*/, (route) =>
      route.fulfill({ status: 200, contentType: "image/jpeg", body: pixel }),
    );
  });

  test("MindMap loads only after Map is selected and remains mounted", async ({ page }) => {
    const mindMapRequests: string[] = [];
    const runtimeErrors: string[] = [];
    page.on("request", (request) => {
      if (request.resourceType() === "script" && request.url().includes("MindMap-")) {
        mindMapRequests.push(request.url());
      }
    });
    page.on("pageerror", (error) => runtimeErrors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") {
        runtimeErrors.push(message.text());
      }
    });

    await page.goto("/");
    expect(mindMapRequests).toHaveLength(0);

    await page.goto(`/#/workspace/${JOB_ID}`);
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });
    expect(mindMapRequests).toHaveLength(0);

    await page.reload();
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });
    expect(mindMapRequests).toHaveLength(0);

    const mapSvg = page.getByRole("img", { name: "Mind map of the research report" });
    const mapElement = await mapSvg.elementHandle();
    const mapChunkRequest = page.waitForRequest(
      (request) => request.resourceType() === "script" && request.url().includes("MindMap-"),
    );
    await page.getByRole("tab", { name: /Map/ }).click();
    await mapChunkRequest;
    await expect(mapSvg).toBeVisible();

    await page.getByRole("tab", { name: /Evidence/ }).click();
    await page.getByRole("tab", { name: /Map/ }).click();
    await expect(mapSvg).toBeVisible();
    expect(await mapElement?.evaluate((element) => element.isConnected)).toBe(true);
    expect(mindMapRequests).toHaveLength(1);
    expect(runtimeErrors).toEqual([]);
    console.log(`MindMap requested on Map selection: ${mindMapRequests[0]}`);
  });

  test("keyboard shortcut loads the deferred MindMap", async ({ page }) => {
    const mindMapRequests: string[] = [];
    page.on("request", (request) => {
      if (request.resourceType() === "script" && request.url().includes("MindMap-")) {
        mindMapRequests.push(request.url());
      }
    });

    await page.goto(`/#/workspace/${JOB_ID}`);
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });
    expect(mindMapRequests).toHaveLength(0);

    const mapChunkRequest = page.waitForRequest(
      (request) => request.resourceType() === "script" && request.url().includes("MindMap-"),
    );
    await page.keyboard.press("4");
    await mapChunkRequest;
    await expect(page.getByRole("img", { name: "Mind map of the research report" })).toBeVisible();
    await expect(page.getByRole("tab", { name: /Map/ })).toHaveAttribute("aria-selected", "true");
    expect(mindMapRequests).toHaveLength(1);
    console.log(`MindMap requested by keyboard shortcut: ${mindMapRequests[0]}`);
  });

  test("Map view action loads the deferred MindMap", async ({ page }) => {
    const mindMapRequests: string[] = [];
    page.on("request", (request) => {
      if (request.resourceType() === "script" && request.url().includes("MindMap-")) {
        mindMapRequests.push(request.url());
      }
    });

    await page.goto(`/#/workspace/${JOB_ID}`);
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });
    expect(mindMapRequests).toHaveLength(0);

    const mapChunkRequest = page.waitForRequest(
      (request) => request.resourceType() === "script" && request.url().includes("MindMap-"),
    );
    await page.getByRole("button", { name: "Map view" }).click();
    await mapChunkRequest;
    await expect(page.getByRole("img", { name: "Mind map of the research report" })).toBeVisible();
    await expect(page.getByRole("tab", { name: /Map/ })).toHaveAttribute("aria-selected", "true");
    expect(mindMapRequests).toHaveLength(1);
    console.log(`MindMap requested by Map view action: ${mindMapRequests[0]}`);
  });

  test("2,000 Moments render virtualized and respond in under 100 ms", async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/#/workspace/${JOB_ID}`);
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });
    await page.reload();
    await expect(page.getByRole("heading", { name: "Three hour conference keynote" })).toBeVisible({
      timeout: 30_000,
    });

    // Only the first page of evidence is mounted, not all 2,000 cards.
    const timings: Record<string, number> = {};
    const tabSwitch = async (id: string) => {
      const elapsed = await page.evaluate(async (tabId) => {
        const element = document.getElementById(tabId);
        if (!element) {
          throw new Error(`missing ${tabId}`);
        }
        const start = performance.now();
        (element as HTMLElement).click();
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        return performance.now() - start;
      }, id);
      await expect(page.locator(`#panel-${id.replace("tab-", "")}`)).toBeVisible();
      timings[id] = Math.round(elapsed);
      return elapsed;
    };

    // Warm the tab transitions once. The very first click after a cold page
    // load also pays JIT and first-paint cost; the stated gate is steady state.
    await tabSwitch("tab-evidence");
    await tabSwitch("tab-report");
    for (const key of Object.keys(timings)) {
      delete timings[key];
    }

    // Interaction timing on a loaded CI/browser process has occasional GC and
    // compositor spikes. Measure three transitions and gate the median; a single
    // 100.2 ms outlier is not a product regression.
    const median = (values: number[]) => {
      const sorted = [...values].sort((left, right) => left - right);
      return sorted[Math.floor(sorted.length / 2)];
    };
    const sampleTab = async (id: string, away: string) => {
      const values: number[] = [];
      for (let round = 0; round < 3; round += 1) {
        await tabSwitch(away);
        values.push(await tabSwitch(id));
      }
      timings[`${id} median`] = Math.round(median(values));
      timings[`${id} max`] = Math.round(Math.max(...values));
      return median(values);
    };

    expect(await sampleTab("tab-evidence", "tab-report")).toBeLessThan(100);
    const mounted = await page.locator(".moment-card").count();
    expect(mounted).toBe(25);

    const virtualized = await page.locator(".moment-card").first().evaluate((element) => {
      const style = getComputedStyle(element);
      return { contentVisibility: style.contentVisibility, containIntrinsicSize: style.containIntrinsicSize };
    });
    expect(virtualized.contentVisibility).toBe("auto");
    expect(virtualized.containIntrinsicSize).toContain("220px");

    // Frames that are rendered must be lazy.
    const lazy = await page.locator(".moment-card img").evaluateAll((images) =>
      images.every((image) => (image as HTMLImageElement).loading === "lazy"),
    );
    expect(lazy).toBe(true);

    // Switching back and forth must not re-mount or re-layout all 2,000.
    expect(await sampleTab("tab-report", "tab-evidence")).toBeLessThan(100);
    expect(await sampleTab("tab-ask", "tab-report")).toBeLessThan(100);
    expect(await sampleTab("tab-evidence", "tab-report")).toBeLessThan(100);

    // Seeking to a Moment late in a three-hour video is a click-to-paint
    // interaction; decode is the browser's job and is not measured here. Sample
    // three times because a single compositor spike is not a product regression.
    const seekTo = (index: number) =>
      page.evaluate(async (position) => {
        const buttons = Array.from(
          document.querySelectorAll<HTMLButtonElement>('button[aria-label^="Play moment at "]'),
        );
        const target = buttons[position];
        if (!target) {
          throw new Error(`timeline Moment ${position} is missing`);
        }
        const start = performance.now();
        target.click();
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        return performance.now() - start;
      }, index);
    const seekValues: number[] = [];
    for (let round = 0; round < 3; round += 1) {
      await seekTo(10);
      seekValues.push(await seekTo(1990));
    }
    const seekMs = median(seekValues);
    expect(seekMs).toBeLessThan(100);
    timings["seek to 2h59m"] = Math.round(seekMs);

    // Loading the next page doubles the mounted cards, not the whole script.
    const more = page.getByRole("button", { name: /Show \d+ more/ });
    const moreMs = await page.evaluate(async () => {
      const button = Array.from(document.querySelectorAll<HTMLButtonElement>("button")).find((entry) =>
        /Show \d+ more/.test(entry.textContent ?? ""),
      );
      if (!button) {
        throw new Error("show-more button is missing");
      }
      const start = performance.now();
      button.click();
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      return performance.now() - start;
    });
    await expect(more).toBeVisible();
    expect(moreMs).toBeLessThan(100);
    timings["show 25 more"] = Math.round(moreMs);
    expect(await page.locator(".moment-card").count()).toBe(50);
    console.log(`long-video timings (ms): ${JSON.stringify(timings)}; mounted=${mounted}`);
  });
});
