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
  // No site the engines cited instead is known to take a mention yet: none has been sorted.
  await expect(list.getByRole("columnheader", { name: "Other sites" })).toBeVisible();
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
  // The draft is one row for its page. Editing it keeps the search it was drafted for, as the question it is.
  const drafted = page.getByRole("region", { name: "The change" });
  await drafted.getByRole("button", { name: /^Edit new page:/ }).click();
  const editingDraft = page.getByRole("dialog", { name: "Edit: publish a new page" });
  await expect(editingDraft.getByText(new RegExp(`It is shown now for searches about “${OBSERVED}”`))).toBeVisible();
  await expect(editingDraft.getByRole("checkbox", { name: OBSERVED })).toBeChecked();
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "draft-edit");
  await editingDraft.getByRole("button", { name: "Cancel" }).click();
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

  // A mention on a page the engines cited is a fourth thing to test. Nothing is drafted for it: the form opens for the page.
  const others = page.getByRole("region", { name: "Other sites the engines cited" });
  await expect(others.getByRole("link", { name: "Example Guide" })).toBeVisible();
  const testing = page.getByRole("region", { name: "Test it" });
  await testing.getByRole("combobox", { name: "Gap to test" }).click();
  await page.getByRole("option", { name: "Get mentioned on a page they cite" }).click();
  await expect(testing.getByText(/Nothing is drafted: you write what the page would say/)).toBeVisible();
  await expect(testing.getByRole("combobox", { name: "Page to get the mention on" })).toContainText("Example");
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "pathway-mention");
  await testing.getByRole("button", { name: "Open in Simulate" }).click();
  const mention = page.getByRole("dialog", { name: "Get mentioned on another site" });
  await expect(mention.getByRole("radio", { checked: true })).toHaveCount(1);
  // An earlier experiment's search returned this page, so it need not be added: the new wording applies wherever it appears.
  await expect(mention.getByRole("group", { name: "How it reads now" })).toContainText("as the test's search lists it");
  await expect(mention.getByLabel("Add it to the results")).not.toBeChecked();
  await expect(mention.getByText(/The test's own search already returns this page/)).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "mention-form");
  await mention.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("region", { name: "From a pathway" }).getByText(/Nothing is drafted for a mention/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Questions (1 of 6)" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: NEED, level: 1 })).toBeVisible();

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
  await page.keyboard.press("Escape");

  // A question typed by hand can be given its need as it is added.
  await page.getByRole("link", { name: "Questions", exact: true }).click();
  const adding = page.getByRole("form", { name: "Add questions" });
  await adding.getByLabel("Add questions, one per line").fill("How do I stop losing weekends to repairs?");
  await adding.locator("#new-questions-need").click();
  await page.getByRole("option", { name: "Losing weekends to small repairs" }).click();
  await adding.getByRole("button", { name: "Add question" }).click();
  const tracked = page.getByRole("region", { name: "Questions" });
  await expect(tracked.getByRole("row", { name: /How do I stop losing weekends to repairs/ }).getByText("Need: Losing weekends to small repairs")).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  // A need that turns out wrong is changed by editing the question.
  await tracked.getByRole("button", { name: "Edit: How do I stop losing weekends to repairs?" }).click();
  await tracked.getByRole("combobox", { name: "Need for: How do I stop losing weekends to repairs?" }).click();
  await page.getByRole("option", { name: "Not knowing when equipment is about to fail" }).click();
  await tracked.getByRole("button", { name: "Save" }).click();
  await expect(tracked.getByRole("row", { name: /How do I stop losing weekends to repairs/ }).getByText("Need: Not knowing when equipment is about to fail")).toBeVisible();
  // One added with no need is in no pathway: Home says so, and a model proposes its need for a person to accept.
  await adding.getByLabel("Add questions, one per line").fill("What does a workshop on a small budget cost?");
  await adding.getByRole("button", { name: "Add question" }).click();
  await expect(tracked.getByRole("row", { name: /What does a workshop on a small budget cost/ })).toBeVisible();
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await page.getByRole("link", { name: "Choose the need for 5 questions" }).click();
  await expect(loose.getByRole("heading", { name: "Questions with no need (5)" })).toBeVisible();
  const suggesting = loose.getByRole("group", { name: "Suggest needs" });
  await expect(suggesting.getByText("5 questions have no need proposed yet")).toBeVisible();
  await expect(suggesting.getByText("1 model call on chat-latest")).toBeVisible();
  await suggesting.getByRole("button", { name: "Suggest needs" }).click();
  const proposed = loose.getByRole("listitem").filter({ hasText: "What does a workshop on a small budget cost?" });
  await expect(proposed.getByText("Suggested need: Setting up a first workshop on a budget")).toBeVisible({ timeout: 30_000 });
  await expect(loose.getByText(/The model found no need that fits\./).first()).toBeVisible();
  // A proposal is not a need yet: the question is still listed, and still in no pathway.
  await expect(loose.getByRole("heading", { name: "Questions with no need (5)" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await shot(page, "needs-suggested");
  await proposed.getByRole("button", { name: /^Accept the suggested need for:/ }).click();
  await expect(loose.getByRole("heading", { name: "Questions with no need (4)" })).toBeVisible();
  // Saying a question expresses no need settles it: it is not asked about again, and can still be changed.
  await loose.getByRole("combobox", { name: "Need for: best crm for small teams", exact: true }).click();
  await page.getByRole("option", { name: "It expresses no need" }).click();
  await expect(loose.getByRole("heading", { name: "Questions with no need (3)" })).toBeVisible();
  await expect(loose.getByRole("heading", { name: "You said these express no need (1)" })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);

  // One click makes a rival's site a competitor's own: the stored answers are counted again, with no new run.
  await page.getByRole("link", { name: "Sources", exact: true }).click();
  const guideAgain = page.getByRole("region", { name: "Domains" }).getByRole("row", { name: /guide\.example\.net/ });
  await guideAgain.getByRole("combobox", { name: "Can you get a mention on guide.example.net?" }).click();
  await page.getByRole("option", { name: "Sells a rival product" }).click();
  await page.getByRole("region", { name: "Sort other sites" }).getByRole("button", { name: "Add it as a competitor" }).click();
  await expect(guideAgain.getByText("Competitor", { exact: true })).toBeVisible();
  await expect(guideAgain.getByRole("combobox")).toHaveCount(0);
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  // The whole site's address is what was added, so its other addresses count as the competitor's too.
  await expect(page.getByRole("list", { name: "Competitor list" }).getByText(/(^|[^.\w])example\.net/).first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
});
