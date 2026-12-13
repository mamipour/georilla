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
  // A dialog still fading in reads as low contrast, so the page is checked once it has stopped moving.
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => null))));
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations
    .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
    .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(" | ")}`);
}

// Phases 1 and 2 on scripted engines: questions in, live observations, one change, a measured verdict out.
test("a question is observed on real engines and an experiment measures a change", async ({ page }) => {
  // Sign in and create a project.
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  await page.getByRole("button", { name: "New project" }).click();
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
  const questionTable = page.getByRole("region", { name: "Questions" });
  await expect(questionTable.getByRole("row")).toHaveCount(6);        // a header row and five questions
  await expect(questionTable.getByText("Not observed on a real engine yet")).toHaveCount(5);

  // A competitor, so that answers can be checked for it and open ground can be measured.
  await page.goto(`${projectUrl}/settings`);
  const competitorForm = page.getByRole("form", { name: "Add competitor" });
  await competitorForm.locator("#competitor-name").fill("Example Reviews");
  await competitorForm.locator("#competitor-domains").fill("reviews.example.org");
  await competitorForm.getByRole("button", { name: "Add" }).click();
  const competitorList = page.getByRole("list", { name: "Competitor list" });
  await expect(competitorList.getByText("Example Reviews")).toBeVisible();
  // A competitor can be corrected in place: another name it goes by is added without removing it.
  await competitorList.getByRole("button", { name: "Edit Example Reviews" }).click();
  const competitorEdit = page.getByRole("form", { name: "Edit Example Reviews" });
  await competitorEdit.getByLabel("Other names, comma separated").fill("ExRev");
  await competitorEdit.getByRole("button", { name: "Save" }).click();
  await expect(competitorList.getByText("Also: ExRev · reviews.example.org")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Search finds a question by its words, not only the pages.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog").filter({ has: page.getByRole("combobox") });
  await palette.getByRole("combobox").fill("small teams");
  await expect(palette.getByRole("option", { name: /best crm for small teams/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: QUESTIONS[1], level: 1 })).toBeVisible();
  await page.goto(`${projectUrl}/questions`);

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
  // An answer opens in a side panel beside the figures, and the address names it.
  await chatgpt.getByRole("link", { name: "Answer 1" }).click();
  const sheet = page.getByRole("dialog", { name: /: answer 1$/ });
  await expect(page).toHaveURL(/[?&]answer=/);
  await expect(sheet.locator("a.cite-chip").first()).toHaveAttribute("href", "https://reviews.example.org/roundup");
  // The answer names the competitor: highlighted in the text and listed beside what the engine searched and cited.
  await expect(sheet.locator("mark.mention-competitor").first()).toHaveText("Example Reviews");
  const about = sheet.getByRole("region", { name: "About this answer" });
  await expect(about.getByText("competitor, named first")).toBeVisible();
  await expect(about.getByText(QUESTIONS[0])).toBeVisible();
  await expect(about.getByText("Cited (2)")).toBeVisible();
  await about.getByText("Raw response from the engine").click();
  await expect(about.getByLabel("Raw response")).toContainText("resp_fixture");
  expect(await seriousViolations(page)).toEqual([]);
  // Escape closes the panel and leaves the address as it was.
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(page).not.toHaveURL(/[?&]answer=/);
  // The full conversation is one more click away.
  await chatgpt.getByRole("link", { name: "Answer 1" }).click();
  await sheet.getByRole("link", { name: "Open the full conversation" }).click();
  await expect(page.getByText("This answer is one observation of a real AI engine")).toBeVisible();
  await expect(page.getByRole("article", { name: "Assistant answer" }).locator("mark.mention-competitor").first()).toHaveText("Example Reviews");
  await page.goto(`${projectUrl}/questions`);
  // The list sorts open ground first; this question has none, because a competitor is cited in every answer.
  const observedRow = page.getByRole("row", { name: new RegExp(QUESTIONS[0]) });
  await expect(observedRow.getByRole("cell").nth(0)).toHaveText("0% (0 of 15)");      // named you
  await expect(observedRow.getByRole("cell").nth(2)).toHaveText("0% (0 of 15)");      // open ground
  await expect(page.getByRole("columnheader", { name: "ChatGPT" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Open ground" })).toHaveAttribute("aria-sort", "descending");
  expect(await seriousViolations(page)).toEqual([]);

  // Sources adds the observations up by domain and page; Home counts what has been observed.
  await page.getByRole("link", { name: "Sources" }).click();
  await expect(page.getByText("From 15 completed runs.")).toBeVisible();
  const domains = page.getByRole("region", { name: "Domains" });
  await expect(domains.getByRole("row", { name: /reviews\.example\.org/ })).toContainText("15 of 15 runs");
  await expect(domains.getByRole("link", { name: QUESTIONS[0] }).first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("group", { name: "Group by" }).getByRole("button", { name: "Pages" }).click();
  await expect(page.getByRole("region", { name: "Pages" }).getByRole("link", { name: "Example Reviews" })).toBeVisible();
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page.getByText("1 observed on real engines")).toBeVisible();
  await expect(page.getByRole("link", { name: "Observe 4 questions" })).toBeVisible();
  await expect(page.getByText("15 of 200 runs used today")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Set up the experiment and add the one change inside it: the project's page listed first.
  await page.goto(`${projectUrl}/experiments/new`);
  await page.getByLabel("Name").fill("List Acme first");
  await page.getByLabel("Hypothesis").fill("If Acme is the first result, the engine cites it.");
  const change = page.getByRole("region", { name: "The change" });
  await expect(change.getByText(/Nothing is changed yet, so both sides would see the same web/)).toBeVisible();
  await expect(change.getByText("the web as it is today", { exact: true })).toBeVisible();
  await change.getByRole("button", { name: "Put a page in search results" }).click();
  const rule = page.getByRole("dialog", { name: "Put a page in search results" });
  await rule.getByLabel("Topic (the kind of search this applies to)").fill("best crm for");
  await rule.getByLabel("URL").fill("https://acme.com/crm");
  await rule.getByLabel("Title").fill("Acme CRM");
  await rule.getByLabel("Snippet").fill("Acme keeps email and pipeline together");
  expect(await seriousViolations(page)).toEqual([]);
  await rule.getByRole("button", { name: "Save" }).click();
  await expect(change.getByText("Shown at position 1 when an engine searches for “best crm for”")).toBeVisible();
  await expect(change.getByText(/Nothing is changed yet/)).toHaveCount(0);
  // Saving the change did not save the experiment: this is still the setup form.
  await expect(page.getByRole("heading", { name: "New experiment", level: 1 })).toBeVisible();
  await page.getByLabel("Runs per question, per side").fill("2");
  await expect(page.getByText("This experiment will make 20 runs")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("heading", { name: "List Acme first", level: 1 })).toBeVisible();
  await expect(page.getByText("Adds search result")).toBeVisible();

  // Start it and wait for the verdict.
  await page.getByRole("button", { name: "Start experiment" }).click();
  await expect(page.getByText("Supported: ship it")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("20 of 20 runs completed.")).toBeVisible();
  await expect(page.getByText("The change took effect in 10 of 10 treatment runs.")).toBeVisible();
  // The one observed question lets the simulated baseline be compared with the real engines.
  await expect(page.getByText(/Simulated baseline against live answers, on 1 of 5 questions/)).toBeVisible();
  const primary = page.getByRole("row", { name: /Visibility share \(primary\)/ });
  await expect(primary.getByRole("cell").first()).toHaveText("0.0%");
  expect(await seriousViolations(page)).toEqual([]);

  // A treatment answer is a read-only record that cites the injected page.
  await page.getByRole("link", { name: "Treatment answer 1" }).first().click();
  const answer = page.getByRole("dialog", { name: /^Treatment answer 1$/ });
  await expect(answer.getByText("Simulated", { exact: true })).toBeVisible();
  await expect(answer.locator("a.cite-chip").first()).toHaveAttribute("href", "https://acme.com/crm");
  // → steps to the next answer in the table.
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("dialog", { name: /^Treatment answer 2$/ })).toBeVisible();
  await page.getByRole("dialog").getByRole("link", { name: "Open the full conversation" }).click();
  await expect(page.getByText("This answer is one run of an experiment.")).toBeVisible();
  await expect(page.getByLabel("Question")).toHaveCount(0);

  // The list says what the experiment changed, and the change shows that it fired.
  await page.goto(`${projectUrl}/experiments`);
  const listed = page.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /List Acme first/ });
  await expect(listed).toContainText("Adds 1 search result");
  await expect(page.getByRole("region", { name: "Changes not tested yet" })).toHaveCount(0);
  await listed.click();
  await page.getByRole("link", { name: "the change", exact: true }).click();
  await expect(page.getByRole("heading", { name: "List Acme first", level: 1 })).toBeVisible();
  await expect(page.getByText(/Fired in 10 runs/)).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Explore asks on the web as it is unless a change is chosen. The old Worlds address leads to Experiments.
  await page.getByRole("link", { name: "Try in Explore" }).click();
  await expect(page.getByRole("button", { name: "With a change" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("The engine will see the web with this change: adds 1 search result.")).toBeVisible();
  await page.getByRole("button", { name: "The web as it is" }).click();
  await expect(page.getByText("The engine searches the real web and reads the real pages. Nothing is changed.")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.goto(`${projectUrl}/worlds`);
  await expect(page.getByRole("heading", { name: "Experiments", level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: "Worlds" })).toHaveCount(0);
});
