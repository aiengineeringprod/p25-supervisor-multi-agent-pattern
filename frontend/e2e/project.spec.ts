import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshotDirectory = process.env.P25_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

/** Waits until the selected run shows the expected outcome line. */
async function expectOutcome(page: Page, text: string) {
  await expect(page.locator(".outcome-line").first()).toContainText(text, { timeout: 25000 });
}

test("routes a task through the supervisor, shows gates, loops and outputs, and documents the system", async ({ page }) => {
  const key = process.env.P25_OPERATOR_KEY;
  if (!key) throw new Error("P25_OPERATOR_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();

  // Happy path: researcher, then writer, with a cited answer and an animated graph.
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectOutcome(page, "Completed");
  await expect(page.locator(".supervisor-graph")).toBeVisible();
  await expect(page.locator('[data-testid="route-path"]')).toContainText("researcher");
  await expect(page.locator('[data-testid="route-path"]')).toContainText("writer");
  await expect(page.locator(".answer-box")).toContainText("Answer from the evidence");
  await expect(page.locator(".event-row")).toHaveCount(10);
  await page.screenshot({ path: join(screenshotDirectory, "run-lab.png"), fullPage: true });

  // Loop: the guard stops the third identical handoff.
  await page.getByLabel("Scenario").selectOption("ping-pong-loop");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectOutcome(page, "Loop detected");
  await expect(page.locator('[data-meter="handoffs"]')).toContainText("4 of 5");
  await expect(page.locator(".event-trail")).toContainText("LOOP_DETECTED");
  await page.screenshot({ path: join(screenshotDirectory, "loop-guard.png"), fullPage: true });

  // Transient worker failure is retried within the limit.
  await page.getByLabel("Scenario").selectOption("transient-worker-retry");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectOutcome(page, "Completed");
  await expect(page.locator('[data-meter="retries"]')).toContainText("1 of");
  await page.screenshot({ path: join(screenshotDirectory, "budgets-and-retries.png"), fullPage: true });

  // A side effect with a key is delivered once, after the writer drafts.
  await page.getByLabel("Scenario").selectOption("dispatch-with-key");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectOutcome(page, "Completed");
  await expect(page.locator('[data-testid="route-path"]')).toContainText("dispatcher");
  await page.screenshot({ path: join(screenshotDirectory, "dispatch.png"), fullPage: true });

  // Runs history and the ordered trail.
  await page.getByRole("button", { name: "Runs", exact: true }).click();
  await page.locator(".history-table tbody tr").first().getByRole("button").first().click();
  await expect(page.locator(".event-trail")).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "runs-trace.png"), fullPage: true });

  // Operations: percentiles, reasons, loop counts and the worker roles.
  await page.getByRole("button", { name: "Operations", exact: true }).click();
  await expect(page.getByText("P95 LATENCY")).toBeVisible();
  await expect(page.locator(".reasons-card")).toContainText("Loop detected");
  await page.screenshot({ path: join(screenshotDirectory, "operations.png"), fullPage: true });

  // Knowledge Base pages.
  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: /One supervisor/ })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-base.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("def build_graph", { timeout: 10000 });
  await page.screenshot({ path: join(screenshotDirectory, "code-explained.png"), fullPage: true });
  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/runs", { timeout: 10000 });
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  // Check My Understanding at the bottom of the left menu.
  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  await expect(page.locator("article.question")).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await page.locator("article.question").nth(index).getByRole("button").first().click();
  }
  await page.getByRole("button", { name: "Check all 7 answers" }).click();
  await expect(page.locator(".quiz-score[role='status']")).toContainText("/ 7 correct");
  await page.screenshot({ path: join(screenshotDirectory, "understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});

test("stays usable at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByLabel("API key", { exact: true })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "mobile.png"), fullPage: true });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
