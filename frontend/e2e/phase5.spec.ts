import { execSync } from "node:child_process";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { E2E_PASSWORD, E2E_USER } from "../playwright.config";

const PROJECT = "Validate demo";
const EXPERIMENT = "Sizing guide answers the fit questions";
const PAGE_URL = "https://fellfoot.example/guides/sizing";
const database = process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://postgres:postgres@localhost:5432/georilla_e2e_test";

const daysAgo = (count: number) => new Date(Date.now() - count * 86_400_000).toISOString().slice(0, 10);

async function seriousViolations(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations
    .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
    .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(" | ")}`);
}

async function shot(page: Page, name: string) {
  if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${name}.png`, fullPage: true });
}

// Phase 5 needs weeks of daily answers around a shipped change, which no test can wait for. The seed
// command writes them with past dates: a supported experiment that finished 40 days ago and answers
// from two engines on each of the last 36 days. ChatGPT starts citing the project 12 days ago; Claude
// never changes. Nothing here is a measurement of a real engine.
test.beforeAll(() => {
  execSync(`${process.env.E2E_PYTHON ?? "uv run python"} -m backend.app.devtools.seed_validate --user ${E2E_USER}`, {
    cwd: "..",
    env: { ...process.env, DATABASE_URL: database, FIXTURE_MODE: "true", ENVIRONMENT: "test", SECRET_KEY: "e2e-secret" },
    stdio: "pipe",
  });
});

test("a supported experiment is followed on real engines, graded, and shared read-only", async ({ page, browser }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: PROJECT }).first().click();

  // Home says what is waiting: no change is on record yet, and nothing is being collected.
  const waiting = page.getByRole("region", { name: "Waiting for you" });
  await expect(waiting.getByRole("link", { name: "Record the shipped change" })).toBeVisible();
  await expect(page.getByText("Outcomes awaiting a grade")).toBeVisible();

  // With no change on record, checkpoints count from the day the experiment finished. No answers were
  // collected in the two weeks before that, so nothing can be judged, and the page says so.
  await page.getByRole("link", { name: "Outcomes", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Outcomes", level: 1 })).toBeVisible();
  const table = page.getByRole("region", { name: "Outcomes" });
  await expect(table.getByText("Not recorded")).toBeVisible();
  await expect(table.getByText("Unobservable").first()).toBeVisible();
  await expect(page.getByText(/The daily schedule is off, so no new live answers are being collected/)).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Record the change that shipped. Before saving, the form says whether the days before it can be graded against.
  // It opens in a dialog over the table, so the list stays where it was.
  await table.getByRole("link", { name: "Record shipped change" }).click();
  const dialog = page.getByRole("dialog", { name: "Record the shipped change" });
  const form = dialog.getByRole("form", { name: "Record shipped change" });
  await form.getByLabel("Page that changed").fill(PAGE_URL);
  await form.getByLabel("Day it went live (UTC)").fill(daysAgo(12));
  await expect(form.getByText("ChatGPT: 210 answers on 14 of the 14 days before: enough to grade against.")).toBeVisible();
  await form.getByRole("button", { name: "Record shipped change" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(table.getByText(PAGE_URL)).toBeVisible();
  await table.getByRole("link", { name: EXPERIMENT }).click();
  await expect(page.getByRole("heading", { name: EXPERIMENT, level: 1 })).toBeVisible();

  // Day 7 has passed and is graded from the stored answers. The later checkpoints say when they fall.
  const chatgpt = page.getByRole("region", { name: "ChatGPT live results" });
  const claude = page.getByRole("region", { name: "Claude live results" });
  await expect(chatgpt.getByRole("row", { name: /Day 7/ }).getByText("Verified")).toBeVisible();
  await expect(claude.getByRole("row", { name: /Day 7/ }).getByText("Unchanged")).toBeVisible();
  await expect(chatgpt.getByRole("row", { name: /Day 14/ }).getByText("Checkpoint in 2 days")).toBeVisible();
  await expect(chatgpt.getByRole("row", { name: /Day 28/ }).getByText("Checkpoint in 16 days")).toBeVisible();
  await chatgpt.getByRole("button", { name: "About the ChatGPT grades" }).click();
  await expect(page.getByRole("dialog").getByText(/these grades count toward the hit rate/)).toBeVisible();
  await page.keyboard.press("Escape");

  // The trend: live answers per day, with the simulated level marked as simulated, and the same figures as a table.
  const chart = chatgpt.getByRole("img", { name: /ChatGPT: visibility share per day/ });
  await expect(chart).toBeVisible();
  await expect(chatgpt.getByText("Level before plus the simulated effect")).toBeVisible();
  await chart.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(chatgpt.getByRole("status").filter({ hasText: /15 answers/ })).toBeVisible();
  await chart.hover({ position: { x: 420, y: 120 } });
  await expect(chatgpt.getByRole("status").filter({ hasText: /15 answers/ })).toBeVisible();
  if (process.env.E2E_SHOTS) await chatgpt.screenshot({ path: `${process.env.E2E_SHOTS}/chart-hover.png` });
  await chatgpt.getByRole("button", { name: "Table" }).click();
  await expect(chatgpt.getByRole("row", { name: /15/ }).first()).toBeVisible();
  const history = page.getByRole("region", { name: "History" });
  await expect(history.getByText("In force", { exact: true })).toBeVisible();
  await expect(history.getByText("Grades made against an earlier record. They no longer count.")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "outcome");
  await page.emulateMedia({ colorScheme: "dark" });
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "outcome-dark");
  await page.emulateMedia({ colorScheme: "light" });

  // The summary: the grade per engine, and a hit rate that waits for day 28.
  await page.getByRole("link", { name: "Outcomes", exact: true }).first().click();
  const row = table.getByRole("row", { name: new RegExp(EXPERIMENT) });
  await expect(row.getByText(PAGE_URL)).toBeVisible();
  await expect(row.getByText("Verified")).toBeVisible();
  await expect(row.getByRole("img", { name: /ChatGPT, visibility share per day: .*% before .*% since/ })).toBeVisible();
  const rates = page.getByRole("region", { name: "Simulator hit rate" });
  await expect(rates.getByText("No 28-day grade yet").first()).toBeVisible();
  await expect(rates.getByText("1 waiting for day 28").first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "outcomes");

  // A read-only link is shown once. Someone with no account opens it and sees results, and nothing else.
  const share = page.getByRole("region", { name: "Share" });
  await share.getByRole("button", { name: "Make a read-only link" }).click();
  const link = await share.getByLabel("Read-only link").inputValue();
  expect(link).toMatch(/\/shared#[\w-]{40,}$/);

  const outside = await browser.newContext();
  const reader = await outside.newPage();
  const asked: string[] = [];
  reader.on("request", (request) => asked.push(request.url()));
  await reader.goto(link);
  await expect(reader.getByRole("heading", { name: `${PROJECT}: outcomes`, level: 1 })).toBeVisible();
  await expect(reader.getByRole("row", { name: new RegExp(EXPERIMENT) }).getByText("Verified")).toBeVisible();
  // The reader is told what the signed-in pages say: on this server the answers are scripted.
  await expect(reader.getByText("Fixture mode. Answers on this server are scripted test data, not model output.")).toBeVisible();
  await expect(reader.getByRole("navigation")).toHaveCount(0);
  await expect(reader.getByRole("link")).toHaveCount(0);
  // The token rides after the # and in a header: it is in no address the browser asked for.
  const token = link.split("#")[1];
  expect(asked.some((url) => url.includes(token))).toBe(false);
  expect(await seriousViolations(reader)).toEqual([]);
  if (process.env.E2E_SHOTS) await reader.screenshot({ path: `${process.env.E2E_SHOTS}/shared.png`, fullPage: true });
  // Without the token the same address gives nothing, and the app's pages still ask for a sign-in.
  expect((await outside.request.get("/api/v1/shared")).status()).toBe(404);
  expect((await outside.request.get("/api/v1/projects")).status()).toBe(401);

  // The experiment's own result can be shared the same way, and offers the next step.
  await row.getByRole("link", { name: EXPERIMENT }).click();
  await page.getByRole("link", { name: "Simulated result" }).click();
  await expect(page.getByRole("region", { name: "Next step" }).getByRole("link", { name: "Record shipped change" })).toBeVisible();
  const shareResult = page.getByRole("region", { name: "Share" });
  await shareResult.getByRole("button", { name: "Make a read-only link" }).click();
  const resultLink = await shareResult.getByLabel("Read-only link").inputValue();
  await reader.goto("about:blank");
  await reader.goto(resultLink);
  await expect(reader.getByRole("heading", { name: EXPERIMENT, level: 1 })).toBeVisible();
  await expect(reader.getByText("Simulated", { exact: true })).toBeVisible();
  expect(await seriousViolations(reader)).toEqual([]);

  // Settings lists every link. A revoked one stops working at once.
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const links = page.getByRole("region", { name: "Share links" });
  await expect(links.getByText(/opened 1 time/)).toHaveCount(2);
  await links.getByRole("button", { name: "Revoke the link to the outcomes summary" }).click();
  await expect(links.getByText("Revoked", { exact: true })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await reader.goto("about:blank");
  await reader.goto(link);
  await expect(reader.getByRole("heading", { name: "This link is not available" })).toBeVisible();
  await outside.close();
});
