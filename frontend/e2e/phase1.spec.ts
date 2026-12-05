import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { E2E_PASSWORD, E2E_USER } from "../playwright.config";

const QUESTIONS = [
  "best crm for startups",
  "best crm for small teams",
  "best crm for agencies",
  "best crm with email sync",
  "best crm pipeline tool",
];

async function seriousViolations(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations
    .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
    .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(" | ")}`);
}

// Phases 1 and 2 on scripted engines: questions in, live observations, two worlds, a measured verdict out.
test("a question is observed on real engines and an experiment measures a treatment world", async ({ page }) => {
  // Sign in and create a project.
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  await page.getByLabel("Name").fill("Acme");
  await page.getByLabel("Website").fill("acme.com");
  await page.getByRole("button", { name: "Create project" }).click();
  // A new project opens on its Home, which says what to do first.
  await expect(page.getByRole("heading", { name: "Acme", level: 1 })).toBeVisible();
  await expect(page.getByText("Fixture mode.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Waiting for you" }).getByRole("link", { name: "Add questions" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  const projectUrl = page.url().replace(/\/$/, "");

  // Five questions, entered by hand.
  await page.goto(`${projectUrl}/questions`);
  await page.getByLabel("Add questions, one per line").fill(QUESTIONS.join("\n"));
  await page.getByRole("button", { name: "Add 5 questions" }).click();
  await expect(page.getByRole("list", { name: "Questions" }).getByRole("listitem")).toHaveCount(5);

  // Observe one question on the real engines (scripted in fixture mode): three targets, five runs each.
  await page.getByRole("link", { name: QUESTIONS[0] }).click();
  await expect(page.getByText("This question has not been observed yet.")).toBeVisible();
  await page.getByRole("button", { name: "Observe now" }).click();
  await expect(page.getByText("Queued 15 runs on 3 engines.")).toBeVisible();
  const chatgpt = page.getByRole("region", { name: "ChatGPT (OpenAI API with web search)" });
  await expect(chatgpt.getByText("5 completed")).toBeVisible({ timeout: 60_000 });
  await expect(chatgpt.getByText("100% (5 of 5)").first()).toBeVisible();     // searched the web in every run
  await expect(chatgpt.getByText(QUESTIONS[0]).first()).toBeVisible();        // the engine's own search query
  await expect(chatgpt.getByRole("link", { name: "Example Reviews" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Claude (Anthropic API with web search)" }).getByText("5 completed")).toBeVisible({ timeout: 60_000 });
  expect(await seriousViolations(page)).toEqual([]);
  await chatgpt.getByRole("link", { name: "Answer 1" }).click();
  await expect(page.getByText("This answer is one observation of a real AI engine")).toBeVisible();
  await expect(page.locator("a.cite-chip").first()).toHaveAttribute("href", "https://reviews.example.org/roundup");
  await page.goto(`${projectUrl}/questions`);
  await expect(page.getByText(/Live: named you 0% \(0 of 15\)/)).toBeVisible();

  // Sources adds the observations up by domain and page; Home counts what has been observed.
  await page.getByRole("link", { name: "Sources" }).click();
  await expect(page.getByText("From 15 completed runs.")).toBeVisible();
  const domains = page.getByRole("region", { name: "Domains" });
  await expect(domains.getByRole("row", { name: /reviews\.example\.org/ })).toContainText("15 of 15 runs");
  await expect(domains.getByRole("link", { name: QUESTIONS[0] }).first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("button", { name: "Pages" }).click();
  await expect(page.getByRole("region", { name: "Pages" }).getByRole("link", { name: "Example Reviews" })).toBeVisible();
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page.getByText("1 observed on real engines")).toBeVisible();
  await expect(page.getByRole("link", { name: "Observe 4 questions" })).toBeVisible();
  await expect(page.getByText("15 of 200 runs used today")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // A treatment world with one rule: the project's page injected first.
  await page.goto(`${projectUrl}/worlds`);
  await page.getByLabel("New world name").fill("Acme listed first");
  await page.getByRole("button", { name: "New world" }).click();
  await page.getByRole("link", { name: "Acme listed first" }).click();
  await page.getByRole("button", { name: "Add" }).click();
  await page.getByLabel("Topic (the kind of search this applies to)").fill("best crm for");
  await page.getByLabel("URL").fill("https://acme.com/crm");
  await page.getByLabel("Title").fill("Acme CRM");
  await page.getByLabel("Snippet").fill("Acme keeps email and pipeline together");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Has not fired yet in this version.")).toBeVisible();

  // Set up the experiment: default world against the treatment world.
  await page.goto(`${projectUrl}/experiments/new`);
  await page.getByLabel("Name").fill("List Acme first");
  await page.getByLabel("Hypothesis").fill("If Acme is the first result, the engine cites it.");
  await page.locator("#treatment-world").click();
  await page.getByRole("option", { name: "Acme listed first" }).click();
  await expect(page.getByText("Adds injected result")).toBeVisible();
  await page.getByLabel("Runs per question, per world").fill("2");
  await expect(page.getByText("This experiment will make 20 runs")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("button", { name: "Save draft" }).click();

  // Start it and wait for the verdict.
  await page.getByRole("button", { name: "Start experiment" }).click();
  await expect(page.getByText("Supported: ship it")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("20 of 20 runs completed.")).toBeVisible();
  await expect(page.getByText("A rule fired in 10 of 10 treatment runs.")).toBeVisible();
  // The one observed question lets the simulated baseline be compared with the real engines.
  await expect(page.getByText(/Simulated baseline against live answers, on 1 of 5 questions/)).toBeVisible();
  const primary = page.getByRole("row", { name: /Visibility share \(primary\)/ });
  await expect(primary.getByRole("cell").first()).toHaveText("0.0%");
  expect(await seriousViolations(page)).toEqual([]);

  // A treatment answer is a read-only record that cites the injected page.
  await page.getByRole("link", { name: "Treatment answer 1" }).first().click();
  await expect(page.getByText("This answer is one run of an experiment.")).toBeVisible();
  await expect(page.locator("a.cite-chip").first()).toHaveAttribute("href", "https://acme.com/crm");
  await expect(page.getByLabel("Question")).toHaveCount(0);

  // The rule now shows that it fired.
  await page.goto(`${projectUrl}/worlds`);
  await page.getByRole("link", { name: "Acme listed first" }).click();
  await expect(page.getByText(/Fired in 10 runs/)).toBeVisible();
});
