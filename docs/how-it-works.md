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
  your kind of product) and **indirect** (names neither).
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
4. Skips repeats. A question close in meaning to one the project already has is left out,
   including ones you rejected earlier.

For a bread flour seller, a need might be "my homemade bread comes out dense", with the question
"Why doesn't my bread rise properly?"

### What you get

- Questions marked as **candidates**. None is tracked until you accept it.
- **Needs**, each linked to the offering it came from. Pathways are built on this link later.
  They are listed under **Customer needs** on the same page, each with its offering and how many
  of its questions you accepted and how many wait for review.

### Worth knowing

- With one offering it takes 2 model calls; with 8, it takes 9.
- With no offerings you get only the 12 general questions and no needs, so no pathways.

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
for a need, that need.

| You do | What happens |
| --- | --- |
| **Accept** | It moves to **Questions**, keeps its need, and can be observed and used in experiments |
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
| **Sources** | Across all questions: which domains and pages were retrieved and cited, and whether each is yours, a competitor's or a third party's |

### Retrieved and cited

- **Retrieved:** the engine found the page in a search.
- **Cited:** it used the page in its answer.

### What to look for

- **Named but not cited:** the engine mentions you, but does not cite your site.
- **Your page retrieved but not cited:** it was found, and something else was used.
- **Third-party pages cited often:** they shape the answers to your questions.
- **High open ground:** no competitor shows up there yet.

### Worth knowing

- With fewer than five runs, a rate is a first look, not a measurement.
- Figures only count runs made under the current search setting.
- The rates show what happened, not why. Testing a change is what experiments are for.

### Code

- `backend/app/services/observe.py`: the rates per question
- `backend/app/services/overview.py`: the Home and Sources figures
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

### A pathway's page

Click a need to see the evidence. For each question and engine: how often you were cited, your
page if one is known, what the engine searched for, and the sources it cited instead.

Each engine's box also links its latest five answers. A link opens the chat in a panel beside
the evidence. An answer has the same number here as on the question's page, and a note says
when it named you or said it could not find you.

### Worth knowing

- A question joins a pathway only through its need. Questions you typed have none, so they wait
  under **Questions with no need** until you choose one. You can also add a need there and say
  which offering answers it.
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
- `frontend/src/features/bridge/`: the Pathways screens

## 8. Testing a pathway in Simulate

A pathway says where you are missing and why. The **Test it in Simulate** panel at the bottom of
its page turns that into a draft fix you can test. No model is called.

### What you choose

**Gap to test** starts on the gap the evidence shows. You can pick another. "Not found" and
"Found, not cited" are offered only when an engine has shown a page of yours.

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

Nothing runs until you start the experiment.

### Worth knowing

- A draft is a starting point. Read it before you start, and write the answer into an outline
  page before reading much into a result.
- Every click makes a new change, so opening the same pathway twice leaves two drafts.
- The button is off when the latest answers no longer support the pathway.
- Experiments run on a pathway are listed on its page. A draft you have not tested yet is on
  the Experiments page.
- Once a pathway has been opened and has a page, the panel also offers **Draft a rewrite of
  your page**. That is one model call.

### Code

- `backend/app/services/bridge.py`: `simulate` copies the world and hands over to the experiment
- `backend/app/bridge/drafts.py`: the drafted rules for each gap
- `frontend/src/features/bridge/PathwayPage.tsx`: the panel
- `frontend/src/features/experiments/ExperimentSetup.tsx`: the experiment page it opens
