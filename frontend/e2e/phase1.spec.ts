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

// The phase 1 gate, on a scripted model: questions in, two worlds, a measured verdict out.
test("an experiment measures what a treatment world changes", async ({ page }) => {
  // Sign in and create a project.
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  await page.getByLabel("Name").fill("Acme");
  await page.getByLabel("Website").fill("acme.com");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Experiments" })).toBeVisible();
  await expect(page.getByText("Fixture mode.")).toBeVisible();
  const projectUrl = page.url().replace(/\/experiments$/, "");

  // Five questions, entered by hand.
  await page.goto(`${projectUrl}/questions`);
  await page.getByLabel("Add questions, one per line").fill(QUESTIONS.join("\n"));
  await page.getByRole("button", { name: "Add 5 questions" }).click();
  await expect(page.getByRole("list", { name: "Questions" }).getByRole("listitem")).toHaveCount(5);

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
