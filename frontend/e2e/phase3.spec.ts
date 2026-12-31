import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { E2E_PASSWORD, E2E_USER } from "../playwright.config";

const TYPED = "best crm for small teams";

async function seriousViolations(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations
    .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
    .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(" | ")}`);
}

// With E2E_SHOTS set to a directory, the screens are saved there for a person to look at.
async function shot(page: Page, name: string) {
  if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${name}.png`, fullPage: true });
}

// Phase 3 on scripted engines. Runs after phase1.spec.ts and uses the project it left behind:
// "Acme", with one question observed fifteen times.
test("a person reviews what discover proposes", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(E2E_USER);
  await page.locator("#password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Acme" }).first().click();
  await expect(page.getByRole("heading", { name: "Acme", level: 1 })).toBeVisible();

  // The scripted Perplexity ran a second search in each of its five runs. A search is not proposed
  // as a candidate.
  await expect(page.getByRole("link", { name: /engines ran/ })).toHaveCount(0);

  await page.getByRole("link", { name: "Discover", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Discover", level: 1 })).toBeVisible();
  const candidates = page.getByRole("region", { name: "Candidates" });
  const list = candidates.getByRole("list", { name: "Candidate questions" });
  await expect(candidates.getByRole("heading", { name: "Candidates (0)" })).toBeVisible();
  const needs = page.getByRole("region", { name: "Customer needs", exact: true });
  await expect(needs.getByRole("heading", { name: "Customer needs (0)" })).toBeVisible();
  await expect(needs.getByText("No needs yet. They are worked out from what you sell, so add an offering first.")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // Say what the business sells: suggested from the site, then one added by hand and removed again.
  const selling = page.getByRole("region", { name: "What you sell" });
  await expect(selling.getByText("1 model call", { exact: true })).toBeVisible();
  await selling.getByRole("button", { name: "Suggest from my site" }).click();
  const finding = page.getByRole("region", { name: "Find questions and needs" });
  await expect(finding.getByText("Last run: 2 offerings suggested.")).toBeVisible({ timeout: 60_000 });
  await expect(selling.getByText("Workshop widgets")).toBeVisible();
  await expect(selling.getByText("service plan")).toBeVisible();
  await selling.getByRole("button", { name: "Add offering" }).click();
  const form = page.getByRole("dialog", { name: "Add offering" });
  await form.getByLabel("Name").fill("Spare parts");
  await form.getByLabel("What customers call this kind of thing, separated by commas").fill("spare part");
  await form.getByRole("button", { name: "Add offering" }).click();
  await expect(selling.getByText("Spare parts")).toBeVisible();
  await selling.getByRole("button", { name: "Remove offering: Spare parts" }).click();
  await expect(selling.getByText("Spare parts")).toHaveCount(0);

  // Generate: the number of model calls is shown before the click, and the result says what they made.
  await expect(finding.getByText("4 model calls", { exact: true })).toBeVisible();
  await finding.getByRole("button", { name: "Find questions and needs" }).hover();
  await expect(page.getByRole("tooltip")).toContainText(
    "On chat-latest: one call for your site, one per offering, and one to say which need each of your site's questions expresses.");
  await finding.getByRole("button", { name: "Find questions and needs" }).click();
  await expect(finding.getByText(/Last run: 9 candidates proposed \(4 from your site, 5 from 3 new needs\)\. 4 model calls/)).toBeVisible({ timeout: 60_000 });
  await expect(candidates.getByRole("heading", { name: "Candidates (9)" })).toBeVisible();
  await expect(list.getByRole("listitem")).toHaveCount(9);
  // The needs it worked out are listed, each with its offering and how many of its questions wait for review.
  await expect(needs.getByRole("heading", { name: "Customer needs (3)" })).toBeVisible();
  await expect(needs.getByRole("row")).toHaveCount(4);
  const weekends = needs.getByRole("row", { name: /Losing weekends to small repairs/ });
  await expect(weekends.getByRole("cell")).toHaveText(["Workshop widgets", "0", "2"]);
  await expect(needs.getByRole("row", { name: /Not knowing when equipment is about to fail/ }).getByRole("cell").first()).toHaveText("Care plan");
  expect(await seriousViolations(page)).toEqual([]);
  await list.focus();
  await shot(page, "discover");

  // A question read off the site was not written for a need: the model proposes one, shown beside it until it is accepted.
  const fromSite = list.getByRole("listitem").filter({ hasText: "What is the best widget for a small workshop?" });
  await expect(fromSite.getByText("Suggested need: Setting up a first workshop on a budget")).toBeVisible();
  await expect(needs.getByRole("row", { name: /Setting up a first workshop on a budget/ }).getByRole("cell")).toHaveText(["Workshop widgets", "0", "1"]);

  // Need-based candidates name neither the brand nor what it sells.
  await candidates.getByRole("button", { name: "From a need 5" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(5);
  const indirect = list.getByRole("listitem").filter({ hasText: "How do I stop small repairs from eating my weekends?" });
  await expect(indirect.getByText("Indirect")).toBeVisible();
  await expect(indirect.getByText("Need: Losing weekends to small repairs")).toBeVisible();

  // Review by keyboard: with the list focused, A accepts the current row, J moves on, R rejects.
  await list.focus();
  await page.keyboard.press("a");
  await expect(list.getByRole("listitem")).toHaveCount(4);
  await expect(weekends.getByRole("cell")).toHaveText(["Workshop widgets", "1", "1"]);
  await page.keyboard.press("j");
  await page.keyboard.press("r");
  await expect(list.getByRole("listitem")).toHaveCount(3);
  await expect(candidates.getByText("Rejected (1)")).toBeVisible();
  // A rejected candidate can be put back.
  await candidates.getByText("Rejected (1)").click();
  await candidates.getByRole("button", { name: /^Put back:/ }).click();
  await expect(list.getByRole("listitem")).toHaveCount(4);

  // The accepted question is now tracked, with where it came from and how direct it is.
  await page.getByRole("link", { name: "Questions", exact: true }).click();
  const table = page.getByRole("region", { name: "Questions" });
  await expect(table.getByRole("row")).toHaveCount(7);          // a header, five typed, one accepted
  await expect(table.getByRole("row", { name: /How do I stop small repairs/ }).getByText("Need: Losing weekends to small repairs")).toBeVisible();
  await expect(page.getByRole("link", { name: "8 candidate questions to review" })).toBeVisible();
  await shot(page, "questions-after-review");

  // Removing a question can be undone.
  await table.getByRole("button", { name: `Remove: ${TYPED}` }).click();
  await expect(table.getByRole("row")).toHaveCount(6);
  await page.getByText("Removed (1)").click();
  expect(await seriousViolations(page)).toEqual([]);
  await page.getByRole("button", { name: `Put back: ${TYPED}` }).click();
  await expect(table.getByRole("row")).toHaveCount(7);
  await expect(page.getByText(/^Removed \(/)).toHaveCount(0);

  // What is left from one source can be rejected in one go, after a second click, and put back later.
  await page.getByRole("link", { name: "8 candidate questions to review" }).click();
  await candidates.getByRole("button", { name: "From your site 4" }).click();
  await candidates.getByRole("button", { name: "Reject all 4 shown" }).click();
  await candidates.getByRole("button", { name: "Yes, reject 4" }).click();
  await expect(candidates.getByText("No candidates from this source.")).toBeVisible();
  await expect(candidates.getByRole("heading", { name: "Candidates (4)" })).toBeVisible();
  await expect(candidates.getByText("Rejected (4)")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
});
