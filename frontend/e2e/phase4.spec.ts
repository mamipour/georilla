import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { E2E_PASSWORD, E2E_USER } from "../playwright.config";

const NEED = "Losing weekends to small repairs";
const OBSERVED = "best crm for startups";

async function seriousViolations(page: Page) {
  // A dialog still fading in reads as low contrast, so the page is checked once it has stopped moving.
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => null))));
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations
    .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
    .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(" | ")}`);
}

async function shot(page: Page, name: string) {
  if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${name}.png`, fullPage: true });
}

// Phase 4 on scripted engines. Runs after phase3.spec.ts and uses what it left in "Acme": one typed
// question observed fifteen times without the project being cited, three needs, and two offerings.
test("a need an engine answered without the project becomes a pathway and opens in Simulate", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Acme" }).first().click();
  await page.getByRole("link", { name: "Pathways", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pathways", level: 1 })).toBeVisible();

  // The question that has a need was never observed, and the observed one has no need: no pathway yet.
  const list = page.getByRole("region", { name: "Pathways" });
  await expect(list.getByText(/No pathways in the last 30 days/)).toBeVisible();
  const loose = page.getByRole("region", { name: "Questions with no need" });
  await expect(loose.getByRole("heading", { name: "Questions with no need (5)" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Say which need the observed question expresses.
  await loose.getByRole("combobox", { name: `Need for: ${OBSERVED}`, exact: true }).click();
  await page.getByRole("option", { name: NEED }).click();
  await expect(loose.getByRole("heading", { name: "Questions with no need (4)" })).toBeVisible();
  const row = list.getByRole("row", { name: new RegExp(NEED) });
  await expect(row.getByText("No page")).toBeVisible();
  await expect(row.getByText("1 question, 15 answers on ChatGPT, Claude and Perplexity")).toBeVisible();
  await expect(row.getByText("Not yet")).toBeVisible();
  await shot(page, "pathways");

  // The pathway shows what each engine did, and every claim rests on stored answers.
  await row.getByRole("link", { name: NEED }).click();
  await expect(page.getByRole("heading", { name: NEED, level: 1 })).toBeVisible();
  const did = page.getByRole("region", { name: "What the engines did" });
  await expect(did.getByText("Claude cited you in 0 of 5 answers.")).toBeVisible();
  await expect(did.getByText("You set this need")).toBeVisible();
  await expect(did.getByText(`“${OBSERVED}”`).first()).toBeVisible();
  await did.getByText("It cited 2 other sources").first().click();
  await expect(did.getByRole("link", { name: "Example Reviews" }).first()).toBeVisible();
  await expect(page.getByLabel("Scores")).toContainText("Openness");
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "pathway");
  // Each engine's answers are one click away, and open beside the evidence without leaving the page.
  await expect(did.getByRole("link", { name: /^Answer \d+$/ })).toHaveCount(15);
  await did.getByRole("link", { name: "Answer 5" }).first().click();
  const sheet = page.getByRole("dialog", { name: /: answer 5$/ });
  await expect(sheet.getByText(`Asked: ${OBSERVED}`)).toBeVisible();
  await expect(page).toHaveURL(/[?&]answer=/);
  expect(await seriousViolations(page)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(page.getByRole("heading", { name: NEED, level: 1 })).toBeVisible();

  // One action opens it in Simulate: the change drafted, and the experiment form filled in.
  const testIt = page.getByRole("region", { name: "Test it" });
  await expect(testIt.getByText("A new page on your site, put in front of the engine for each question.")).toBeVisible();
  await testIt.getByRole("button", { name: "Open in Simulate" }).click();
  await expect(page.getByRole("heading", { name: "New experiment", level: 1 })).toBeVisible();
  const from = page.getByRole("region", { name: "From a pathway" });
  await expect(from.getByText(/A new page at https:\/\/acme\.com\/answers\/losing-weekends-to-small-repairs\. It is an outline/)).toBeVisible();
  await expect(from.getByText(new RegExp(`first in results for "${OBSERVED}"`))).toBeVisible();
  await expect(page.getByLabel("Name")).toHaveValue(NEED);
  await expect(page.getByRole("heading", { name: "Questions (1 of 6)" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("heading", { name: NEED, level: 1 })).toBeVisible();

  // The owner says which page is about the offering. The gap is then that the engines did not find it.
  await page.getByRole("link", { name: "Discover", exact: true }).click();
  const selling = page.getByRole("region", { name: "What you sell" });
  await selling.getByRole("button", { name: "Edit offering: Workshop widgets" }).click();
  const editing = page.getByRole("dialog", { name: "Edit offering" });
  await editing.getByLabel("Pages on your site about it, one URL per line (optional)").fill("https://acme.com/widgets");
  await editing.getByRole("button", { name: "Save offering" }).click();
  await expect(selling.getByText("Pages: https://acme.com/widgets")).toBeVisible();

  // The pathway lists the experiment that tests it.
  await page.getByRole("link", { name: "Pathways", exact: true }).click();
  await expect(list.getByRole("row", { name: new RegExp(NEED) }).getByText("Not found")).toBeVisible();
  await expect(list.getByRole("row", { name: new RegExp(NEED) }).getByText("1 experiment")).toBeVisible();
  await list.getByRole("link", { name: NEED }).click();
  await expect(page.getByRole("region", { name: "Test it" }).getByRole("link", { name: NEED })).toBeVisible();

  // A rewrite of the page is drafted with one model call, and kept because it adds and loses nothing.
  const drafting = page.getByRole("group", { name: "Draft a rewrite" });
  await expect(drafting.getByText(/Rewrites https:\/\/acme\.com\/widgets/)).toBeVisible();
  await expect(drafting.getByText("1 model call", { exact: true })).toBeVisible();
  await drafting.getByRole("button", { name: "Draft a rewrite" }).hover();
  await expect(page.getByRole("tooltip")).toContainText("One model call on chat-latest.");
  await drafting.getByRole("button", { name: "Draft a rewrite" }).click();
  await expect(drafting.getByText(/The rewrite kept every number and link and added none/)).toBeVisible({ timeout: 30_000 });
  await expect(drafting.getByRole("link", { name: "Read it in the change" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // A pathway can be set aside.
  await page.getByRole("button", { name: "Dismiss" }).click();
  await expect(page.getByRole("button", { name: "Reopen" })).toBeVisible();
  await page.getByRole("link", { name: "All pathways" }).click();
  await expect(list.getByRole("heading", { name: "Open (0)" })).toBeVisible();
  await list.getByRole("button", { name: "Dismissed 1" }).click();
  await expect(list.getByRole("row", { name: new RegExp(NEED) })).toBeVisible();

  // A need can be typed by hand for an offering.
  await loose.getByRole("button", { name: "Add a need" }).click();
  const form = loose.getByRole("form", { name: "Add a need" });
  await form.getByLabel("The need, in the customer's words").fill("Choosing a first CRM");
  await form.locator("#need-offering").click();
  await page.getByRole("option", { name: "Care plan" }).click();
  await form.getByRole("button", { name: "Add need" }).click();
  await expect(form).toHaveCount(0);
  await loose.getByRole("combobox", { name: "Need for: best crm for small teams", exact: true }).click();
  await expect(page.getByRole("option", { name: "Choosing a first CRM" })).toBeVisible();
});
