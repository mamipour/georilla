# How GeoRilla works

## 1. Adding a project

You give a name, a website and, if you like, a description.

1. The project is saved under your account.
2. An empty description is filled in with your home page's title.
3. An empty default world is created: "the web as it is". Questions asked later use it unless
   you test a change.
4. The project's home page opens. It shows your site's icon and suggests adding questions or
   using Discover.

No model is called, the site is not crawled, no questions are created and nothing is scheduled.
Only your home page is fetched, for its title and icon.

### Defaults

| Setting | Value |
| --- | --- |
| Runs per question, per engine, per observation | 5 |
| Daily observation schedule | off |
| Observation runs allowed per day | 200 |

### What counts as "you"

An answer mentions you when it uses your brand name or one of your other names. A citation is
yours when it points at your website or one of your other domains. Other names and domains are
added under **Settings → Brand**. Changing them measures stored observations again. The website
itself cannot be changed from the app.

### Code

- `backend/app/api/projects.py`: create and update
- `backend/app/services/site_info.py`: the title and icon
- `frontend/src/features/projects/ProjectSettings.tsx`: brand names and domains

## 2. What you sell (Discover page)

You list your offerings: the products or services you sell.

There are two ways to add them:

- **Suggest from my site:** one model call, made only when you click. The app reads the text of
  your home page (that page only, up to 8,000 characters) and your description, and proposes up
  to 8 offerings.
- **Add offering:** you type one yourself.

### What an offering holds

| Field | Meaning |
| --- | --- |
| Name | What you call it |
| Summary | One sentence on what it is and who it is for |
| Customer words | Everyday names for this kind of thing, such as "bread flour" |
| Pages | Pages on your site about it |

### Worth knowing

- Suggestions go straight into the list, with no accept step. Edit or remove wrong ones: later
  steps are built on them.
- A suggestion whose name is already in the list is skipped.
- Suggested offerings have no pages. Add them yourself: it affects whether a pathway later says
  "No page" or "Not found".
- Customer words sort questions into three kinds: **direct** (names you), **adjacent** (names
  your kind of product) and **indirect** (names neither). This is a rule, not a model's
  judgement. It is worked out again when your names or the words change, and left blank while
  no offering has words.
- The suggestion fails if the home page cannot be read and the description is empty.

### Code

- `backend/app/discover/generate.py`: the model call and reading the home page
- `backend/app/discover/jobs.py`: saving what it proposes
- `frontend/src/features/discover/DiscoverPage.tsx`: the screen

## 3. Finding questions and needs (Discover page)

You click **Find questions and needs**. It runs in the background worker and usually takes a minute or two.

### What it does

1. Writes 12 questions from your home page, description and offerings. At most two may name you.
   One model call.
2. For each offering (up to 8), works out 3 customer needs: the problem a person has before they
   know your kind of product is the answer. One model call per offering.
3. Writes 2 questions for each need. These name neither you nor your kind of product.
4. Says which need each question from step 1 expresses, or that none fits. One model call. Those
   questions were read off your site, not written for a need, so without this step they would
   sit in no pathway. The need is a proposal: it is shown beside the candidate as
   **Suggested need** and counts for nothing yet.
5. Skips repeats. A question close in meaning to one the project already has is left out,
   including ones you rejected earlier.

For a bread flour seller, a need might be "my homemade bread comes out dense", with the question
"Why doesn't my bread rise properly?"

### What you get

- Questions marked as **candidates**. None is tracked until you accept it.
- **Needs**, each linked to the offering it came from. Pathways are built on this link later.
  They are listed under **Customer needs** on the same page, each with its offering and how many
  of its questions you accepted and how many wait for review.

### Worth knowing

- With one offering it takes 3 model calls; with 8, it takes 10.
- With no offerings you get only the 12 general questions and no needs, so no pathways.
- Two questions are the same when their text matches once case, spacing and the last
  punctuation mark are ignored, or when they are at least 0.9 alike in meaning
  (`DISCOVER_DUPLICATE_SIMILARITY`). Needs are merged the same way.
- One generation runs at a time for a project. A job whose worker died is marked failed after
  fifteen minutes and can be started again.
- The result records the tokens used and, where a price is set, the cost.

### Engine searches are not candidates

The searches a real engine runs while answering are stored and listed on each question's page.
They are the engine's own wording for a lookup, so they are not proposed as questions. To track
one, type it on the Questions page. Candidates that earlier versions made from searches are still
stored but no longer listed.

### Code

- `backend/app/discover/generate.py`: the model calls
- `backend/app/discover/jobs.py`: saving questions and needs
- `backend/app/discover/similar.py`: recognising repeats
- `backend/app/discover/searches.py`: engine searches

## 4. Reviewing the candidates (Discover page)

You decide which questions to track, under **Candidates**. No model is called.

Each candidate shows the question, where it came from, how direct it is and, if it was written
for a need, that need. One read off your site shows the need a model proposed for it.

| You do | What happens |
| --- | --- |
| **Accept** | It moves to **Questions**, keeps its need, and can be observed and used in experiments. A suggested need shown beside it is accepted with it |
| **Reject** | It goes to **Rejected** and is not proposed again, even reworded |
| **Put back** | A rejected question returns to the candidates |

Click the list to use the keyboard: J and K move, A accepts, R rejects. **Reject all shown**
clears a whole group after a second click. The page has no "accept all".

### Worth knowing

- Accepting asks nothing. No engine is called until you observe or switch on the daily schedule.
- Each accepted question costs money every time it is observed. With 5 runs on 3 engines,
  10 questions make 150 runs, against a daily limit of 200.
- An experiment needs at least five questions for a verdict.

### After accepting (Questions page)

- **Edit:** earlier answers stay counted under the new wording.
- **Remove:** one click, no confirmation. The question and its answers are kept, and it can be
  brought back with **Put back** under **Removed**, below the table. Putting back is refused if
  the same question has been added again.

### Code

- `backend/app/services/discover.py`: accept, reject and put back
- `backend/app/services/experiments.py`: edit, remove and restore
- `frontend/src/features/discover/DiscoverPage.tsx`: the review screen
- `frontend/src/features/experiments/QuestionsPage.tsx`: the question list

## 5. Observing (asking the real engines)

GeoRilla asks real AI engines your accepted questions. You start it in one of three ways:

| How | Where | What is asked |
| --- | --- | --- |
| **Observe all** | Questions page | Every accepted question |
| **Observe now** | A question's own page: click its text on the Questions page | That question |
| Daily schedule (off unless you switch it on) | Settings → AI engines and the daily schedule | Every accepted question, every 24 hours |

### What happens

1. Runs are queued: questions × engines × runs per question (5 unless you change it). The engines
   are the ones you ticked, or every engine that has an API key on the server.
2. The background worker takes them one at a time. It sends the question to the engine with web
   search available, and tells it nothing about you.
3. The raw answer is saved, with its searches and sources, and then read.

| Result | Meaning |
| --- | --- |
| **Searched the web** | The engine searched before answering |
| **Named you** | Your brand name, or one of your other names, is in the answer |
| **Cited you** | It cites a page on one of your domains |
| **Open ground** | No competitor is named or cited. Empty until you add one |

When a name could also be an ordinary word, one extra small model call checks what it meant.

### Worth knowing

- Every run is a paid call. The two buttons start at once, with no confirmation.
- **Daily limit:** 200 runs per project per day (UTC). If what you start does not fit in what is
  left, nothing is queued. The schedule queues as many as fit. Failed runs count too.
- Answers to the same question vary, which is why each is asked several times.
- **Search:** normally the engine decides, and may answer from memory. A setting can force it:
  ChatGPT must then search, Claude is only asked to, and Perplexity cannot be forced. Runs made
  under the other setting are kept but not counted.
- These are answers from the engines' APIs. The ChatGPT or Claude apps may answer differently.

### Code

- `backend/app/services/observe.py`: queueing, the limit and the schedule
- `backend/app/observe/targets.py`: the engines
- `backend/app/observe/runner.py`: one run and how its answer is read
- `backend/app/jobs/worker.py`: the background worker

## 6. Reading the results

Once runs finish, you read them in four places. No model is called.

| Where | What it tells you |
| --- | --- |
| **Home** | How many questions have been observed, how many are on open ground, what is waiting for you, and today's runs against the limit |
| **Questions** | One row per question: how often you were named and cited, and open ground. Each engine's column is how often it cited you |
| **A question's page** | Per engine: the rates, your share of the cited text, what it searched for, the sources, the answers, and a chart by day once there are two days |
| **Sources** | Across all questions: which domains and pages were retrieved and cited, and whether each is yours, a competitor's or someone else's. For someone else's site it says whether you could get a mention there |

### Retrieved and cited

- **Retrieved:** the engine found the page in a search.
- **Cited:** it used the page in its answer.

### What to look for

- **Named but not cited:** the engine mentions you, but does not cite your site.
- **Your page retrieved but not cited:** it was found, and something else was used.
- **Third-party pages cited often:** they shape the answers to your questions.
- **High open ground:** no competitor shows up there yet.

### Where you could get a mention

On Sources, the **Whose** column labels every site that is not yours or a competitor's:

| Label | What it means |
| --- | --- |
| **Can post yourself** | Anyone can write there: a forum, a question and answer site, a social network |
| **Can ask** | A person or a small team runs it and could be asked: a blog, a reviewer, a trade site |
| **Out of reach** | A mention cannot be asked for: government, encyclopedias, large publishers and brands |
| **Sells a rival product** | It sells what you sell, even if it also writes guides and comparisons. Not a place to ask |
| **Not sorted** | Nothing has labelled it yet |

- Well-known sites are labelled by their name, with no model call.
- **Sort sites** labels the rest of the cited sites. It is a model call, and the page says how
  many before you click. For each site the model is given:
  - the home page's title and opening lines. Each site's home page is fetched once;
  - the titles of up to three of its cited pages;
  - how many stored answers name the site as a product. A reviewer is cited; a maker is also
    recommended by name.
- The **ⓘ** beside a label says what it rests on, with the model's reason.
- Sites sorted before home pages were read can be sorted again with **Check again**. The page
  says how many model calls first.
- A label is a guess. Change one that is wrong: yours is kept, and sorting never replaces it.

#### Sites that belong to a competitor

- A site labelled **Sells a rival product** has an **Add as competitor** button. One click makes
  it a competitor, and the stored answers are counted again. No engine or model is called.
- The panel above the table lists every cited site that sells a rival product and is not yet
  among your competitors, with one button to add them all. A site that carries a competitor's
  name (brightbooks.example for "BrightBooks") joins that competitor. Any other becomes a new
  competitor named after the site, and the list shows that name first.
- What is added is the whole site's address: brightbooks.example for blog.brightbooks.example, so the site's
  other addresses count as the competitor's too.
- Either can be undone under Settings, Competitors.

- In the **Pages** view, **Test a mention** opens a new experiment for that page (step 9).

### Worth knowing

- With fewer than five runs, a rate is a first look, not a measurement.
- Figures only count runs made under the current search setting.
- The rates show what happened, not why. Testing a change is what experiments are for.

### Code

- `backend/app/services/observe.py`: the rates per question
- `backend/app/services/overview.py`: the Home and Sources figures
- `backend/app/services/sites.py`: the labels on other sites, and the job that sorts them
- `frontend/src/features/observe/`: the Home, question and Sources screens
- `frontend/src/features/experiments/QuestionsPage.tsx`: the question list

## 7. Pathways (where you are missing, and why)

The Pathways page turns the figures from step 6 into a list of things to fix. No model is called.

### What a pathway is

A pathway joins three things:

1. A **need**: the customer's problem, in their words (step 3).
2. An **offering** of yours that answers it.
3. At least one accepted question about that need, where an engine cited you in none of its
   answers over the last 30 days.

A need is only the problem. It becomes a pathway when an engine answers one of its questions
without citing you. A need where every engine cites you, or whose questions were never observed,
is not a pathway.

Engines are judged one at a time. If ChatGPT always cites you for a question and Claude never
does, it is a pathway on Claude.

### The gap

Each pathway says where you fell out of the answer:

| Gap | What happened |
| --- | --- |
| **Found, not cited** | Your page was in the engine's search results, and it cited others |
| **Not found** | You have a page, and this engine's search did not bring it back |
| **No page** | No engine has shown a page of yours, and the offering lists none |

"You have a page" means another engine found one for the same question, or you listed one on
the offering in Discover. When a pathway's questions and engines disagree, it takes the most
common gap.

### The three scores

The list is sorted by the first two multiplied by how much a fix could touch: the pathway's own
questions plus those under Reach, each counted once per engine.

- **Relevance:** how alike the need and the offering's description are.
- **Openness:** the share of those answers with no competitor named or cited. Empty until the
  project has a competitor.
- **Reach:** how many other questions, counted once per engine, ran the same searches or cited
  the same pages. A fix here may help those too. The pathway's own questions are not counted,
  so 0 means nothing is shared.

The **Other sites** column is not a score. It counts the sites the engines cited instead of
you where a mention could be asked for or posted (step 6). Sites not sorted yet are not counted.

### A pathway's page

Click a need to see the evidence. For each question and engine: how often you were cited, your
page if one is known, what the engine searched for, and the sources it cited instead.

Each engine's box also links its latest five answers. A link opens the chat in a panel beside
the evidence. An answer has the same number here as on the question's page, and a note says
when it named you or said it could not find you.

**Other sites the engines cited** lists the pages of other sites that were cited where you were
not, with each site's label. The ones you could get a mention on come first.

### Worth knowing

- A question joins a pathway only through its need. One with none waits under **Questions with
  no need**, and Home says how many there are.
- **Suggest needs** has a model propose the need for each of them, or say that none fits. The
  page says how many model calls first. A proposal counts for nothing until you **Accept** it,
  one by one or all together, and you can choose another need instead.
- Each question's list of needs opens with the three closest in meaning. That is worked out
  with no model call, and it is a place to start: on stored data the first of the three was
  the right one about half the time.
- **It expresses no need** settles a question. It stays listed at the bottom and is not asked
  about again.
- On the Questions page you can choose the need as you type a question.
- You can also add a need under **Questions with no need** and say which offering answers it.
- A need whose offering was removed cannot be on a pathway. Discover shows it as "Offering
  removed". Adding the same need again with another offering links the existing one.
- A need linked to two offerings gives two pathways with the same name.
- The list is rebuilt from stored answers when you open the page, and by the worker when it is
  idle.
- A pathway that rests on one or two answers can change with the next observation. The Evidence
  column says how many it rests on.
- **Dismiss** hides a pathway, and it stays hidden after a rebuild.
- When the latest answers no longer support a pathway, it leaves the list. Its page still opens
  from an old link, says so, and cannot be opened in Simulate.

### Code

- `backend/app/bridge/graph.py`: building the pathways, the gap and the scores
- `backend/app/services/bridge.py`: the list, one pathway, and needs
- `backend/app/services/needs.py`: questions with no need, the needs proposed for them, and the job that proposes
- `frontend/src/features/bridge/`: the Pathways screens

## 8. Testing a pathway in Simulate

A pathway says where you are missing and why. The **Test it in Simulate** panel at the bottom of
its page turns that into a draft fix you can test. No model is called.

### What you choose

**Gap to test** starts on the gap the evidence shows. You can pick another. "Not found" and
"Found, not cited" are offered only when an engine has shown a page of yours.

When the engines cited other sites, there is a fourth choice: **Get mentioned on a page they
cite**. It is not a gap. It tests another way into the same answers, and you pick the page.

### What "Open in Simulate" does

1. It copies the project's default world ("the web as it is") into a new change named
   "Pathway: " and the need.
2. It drafts the fix into that change, depending on the gap:

| Gap | What is drafted |
| --- | --- |
| **No page** | A new page on your site at `/answers/` and the need, placed first in the search results for each question. The page is an outline: the need as its title, each question as a heading, and your offering's summary |
| **Not found** | Your existing page, placed first in the search results for each question. It is listed with the title and snippet a real engine was shown, or with your offering's name and summary when none was observed |
| **Found, not cited** | A new search listing for your page that says it answers the question, and an instruction to add a direct answer near the top of the page, using only what the page already says |

3. It opens the new experiment page with the name, a hypothesis, the new change and the
   pathway's questions filled in. A box at the top lists what was drafted.

For a mention nothing is drafted, because what the page would say about you is yours to write.
The change starts empty and the form for that page opens at once (step 9).

Nothing runs until you start the experiment.

### Worth knowing

- A draft is a starting point. Read it before you start, and write the answer into an outline
  page before reading much into a result.
- Every click makes a new change, so opening the same pathway twice leaves two drafts.
- The button is off when the latest answers no longer support the pathway.
- Experiments run on a pathway are listed on its page. A draft you have not tested yet is on
  the Experiments page.
- Once a pathway has been opened and has a page, the panel also offers **Draft a rewrite of
  your page**. That is one model call. The rewrite is saved only if every number and link on
  the page is still there and no number, link or name was added. That check cannot tell whether
  a sentence says something your page does not, so read the result.

### Code

- `backend/app/services/bridge.py`: `simulate` copies the world and hands over to the experiment
- `backend/app/bridge/drafts.py`: the drafted rules for each gap
- `frontend/src/features/bridge/PathwayPage.tsx`: the panel
- `frontend/src/features/experiments/ExperimentSetup.tsx`: the experiment page it opens

## 9. Setting up the experiment

"Open in Simulate" lands on the **New experiment** page. The page also opens empty from the
Experiments page. It defines a test and saves it as a draft. No model is called.

### What an experiment is

Every chosen question is asked several times on the web as it is today, and the same number of
times on the same web with your change. The simulated engine answers, not the real ones.
Nothing touches your real site.

### The form

1. **From the pathway** (only when you came from one): what was drafted, to read before you start.
2. **Name and hypothesis:** filled in from the pathway. Both can be edited.
3. **What are you changing?** The drafted change. You can edit it, remove parts or add to it.
4. **Questions:** the pathway's questions are ticked. Opened empty, every accepted question is
   ticked.
5. **Runs:** how often each question is asked per side (5 unless you change it, at most 20), the
   model, the effort, and optional target pages. With no target pages, every page on your
   domains counts.
6. **The cost line:** the number of runs (questions × 2 sides × runs per question), with a token
   and cost estimate from earlier runs on that model.

### Adding a change

**Add a change** offers three things you can do to a page. Each opens the same form:

| Button | What it tests |
| --- | --- |
| **Improve one of my pages** | Your page reading differently in search results, and its text changed if you like |
| **Get mentioned on another site** | A page the engines already cite saying something about you |
| **Publish a new page** | Your text at an address that does not exist yet |

The form follows the order an engine meets a page:

1. **Pick a page.** A short list of the pages real engines cited for the ticked questions, most
   cited first. For another site, tabs show the ones you **can ask** or **can post** on. "Show
   all" lists the rest with a filter, and an address can always be typed.
2. **What would it say about you?** (another site only) One sentence you would ask the owner to add.
3. **What the engine reads.** The title and snippet **now**, and **after** your change. An
   engine decides mostly from this listing and opens the page far less often. "Now" is the
   listing from the test's own search when it has the page, and the first lines of the page
   otherwise. "After" is your prediction: a real search engine writes its own snippet.
   **Also change the page text** adds an edit to the page itself.
4. **Where it shows in the results.** Whether to add the page to the results, for which of the
   ticked questions, and at which position. It is on by default unless the test's own search
   has returned the page for every ticked question, because the change might otherwise never
   be seen.

**It is in real search results today** decides what the test measures:

- **Ticked:** both sides are shown the page, as it reads today on one and with your wording on
  the other. The result measures the wording.
- **Not ticked:** only the changed side is shown the page. The result measures being found as
  well as the wording.

A saved change is one row per page. **Advanced: show every edit** shows the same change as the
separate edits it is stored as, and adds or edits them one at a time:

| Edit | What the simulated engine sees |
| --- | --- |
| **New page** | Your text at an address, in place of fetching the real page |
| **Rewrite a page** | The page's real text with the edit you describe applied |
| **Put a page in search results** | An added result for searches about a topic |
| **Reword a search listing** | Another title and snippet for a page in search results |

### Worth knowing

- **Save draft** starts nothing. The experiment is started from its own page.
- **Judged on** says which figure gives the verdict. A change to a page of yours is judged on
  visibility share. A change that touches only other sites' pages cannot make an engine cite
  yours, so it is judged on mention rate: how often the answer names you. Target pages keep the
  verdict on visibility share.
- A page added from the form is tied to its questions: it is shown while those questions are
  answered, whatever the engine searches for. A result added under Advanced matches by topic:
  it is shown for any search that means about the same.
- A rewrite only takes effect when the simulated engine opens the page. It reads search
  listings far more often than pages. It is made by one model call the first time a run opens
  the page, and is then reused.
- A mention that is supported has no outcome to record yet: Outcomes follows citations and
  visibility share on real engines, not being named.
- With fewer than five questions, the result shows the difference but gives no verdict.
- With nothing changed, both sides see the same web, so the experiment only measures
  run-to-run noise. The page says so.
- A change another experiment already tests is not reused. The page offers a copy, so that
  editing it here cannot alter the other experiment.
- An experiment makes at most 400 runs.

### Code

- `frontend/src/features/experiments/ExperimentSetup.tsx`: the form
- `frontend/src/features/changes/ChangeEditor.tsx`: the change, one row per page, and the edits under Advanced
- `frontend/src/features/changes/GoalDialog.tsx`: the form
- `backend/app/services/goals.py`: reads a change as one goal per page, saves the form as edits,
  and reads how a page is listed today
- `backend/app/services/overview.py`: `change_suggestions` lists the pages to pick from
- `backend/app/services/experiments.py`: `create_experiment` checks and saves the draft,
  `run_estimate` gives the token and cost estimate, `judged_on` picks the figure for the verdict
