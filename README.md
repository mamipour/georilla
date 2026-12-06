# GeoRilla

GeoRilla tests whether a change to your content would get you cited by AI search engines,
before you ship the change. You ask the same customer questions in two "worlds" — the web as it
is, and the web with your change — and it reports whether your share of the answer moved.

This repository holds the first three phases of the product:

- **Simulate** (phase 1): a simulated engine, worlds and their rules, hand-entered questions,
  and experiments with a measured result.
- **Observe** (phase 2): the same questions asked on real AI engines, with what each one
  searched for, retrieved and cited.
- **Discover** (phase 3): candidate questions from your site, from the customer needs behind
  what you sell, and from the searches real engines ran, for you to accept or reject.

## Parts

| Part | Where | What it does |
| --- | --- | --- |
| API | `backend/app` | FastAPI on Postgres with pgvector |
| Worker | `backend/app/jobs/worker.py` | Runs queued questions through the simulated engine or a real one, and Discover's generation jobs |
| Web app | `frontend` | React and Vite |

## First run

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22+ and Postgres 16 with the
[pgvector](https://github.com/pgvector/pgvector) extension available.

```bash
cp .env.example .env                 # then set DATABASE_URL, SECRET_KEY, OPENAI_API_KEY, SEARCH_API_KEY
uv sync --extra backend
uv run alembic upgrade head          # creates the tables; enables the vector extension
uv run python -m backend.app.cli create-user YOUR_NAME
cd frontend && npm install && cd ..
```

Then start the three processes, each in its own terminal:

```bash
./backend.sh      # API on http://127.0.0.1:8001
./worker.sh       # runs queued questions; start several to run an experiment faster
./frontend.sh     # web app on http://127.0.0.1:5174
```

`SEARCH_API_KEY` is a [Tavily](https://tavily.com) key. Without it the model answers from
search results you seed by hand in a world's search cache.

## Using it

1. **Settings**: add the names and domains that count as you.
2. **Questions**: add the customer questions you want to be the answer to. A verdict needs five.
   **Discover** can propose them; see below.
3. **Worlds**: copy the default world and add the one change to test — an injected search
   result, a rewritten listing, a patched page or a mock page.
4. **Experiments**: pick the questions and the two worlds, save, then start. The result shows
   the difference in visibility share with a 95% interval and a verdict.
5. **Explore**: ask a single question in a world and inspect every search and page it used.
   A new conversation starts in the default world unless you pick another.
6. **Outcomes**: after a supported experiment, ship the change, record it, and see whether the
   real engines moved. See "Checking outcomes" below.

## Observing real engines

Observation asks a question on a real AI engine through that provider's own API and stores the
response exactly as it arrived. Everything shown is derived from the stored response, so it can
be recomputed when the parsing improves.

| Engine | Key in `.env` | Status |
| --- | --- | --- |
| ChatGPT (OpenAI Responses API with web search) | `OPENAI_API_KEY` | Checked against live answers |
| Claude (Anthropic Messages API with web search) | `ANTHROPIC_API_KEY` | Built from the documentation; not yet run live |
| Perplexity (Agent API with web search) | `PERPLEXITY_API_KEY` | Built from the documentation; not yet run live |

1. **Settings → AI engines**: choose the engines, the runs per question (5 by default, because
   answers vary from run to run) and the project's daily limit of runs. Add competitors below.
2. **Questions**: "Observe all" asks every question; a question's own page has "Observe now".
   The list is a table of live rates with one column per engine, and sorts open ground first.
3. **Home** counts what has been observed and lists what is waiting for you; **Sources** adds
   every retrieved and cited domain and page up across questions.
4. The question's page shows, per engine: how often it searched, named you and cited you, your
   share of the cited text, how often no competitor appeared ("open ground"), the searches it
   ran, the sources it retrieved and cited, rates by day, and how far its cited domains match
   the simulator's. A search the engine ran can be kept as a question of its own.
5. Each answer opens with your and your competitors' names highlighted, the engine's searches,
   every source with its owner, and the provider's response exactly as stored.

Things to know:

- **Every run calls a paid API.** The daily limit counts runs, not money. A batch asked for by
  hand is refused whole if it does not fit; a scheduled batch is cut at the limit.
- **Engines often do not search.** Asked a how-to question with search left optional, ChatGPT's
  model answered from memory in our live checks, so there were no searches or sources to study.
  "Make every observation search the web" in Settings changes that. It shows what the engine
  finds, but no longer whether it would have searched on its own, so runs made under the two
  settings are reported separately. OpenAI's API enforces the search; Claude is asked to search
  and can decline; Perplexity always decides for itself.
- **The daily schedule is off by default.** When ticked, a running worker queues one batch per
  project per day.
- **Claude requests allow a server-side fallback**: if the model declines a request, Anthropic
  answers with another model, and the stored response records which model served.
- **Names that could be ordinary words get a second opinion.** A match is checked when the only
  name found is a single plain word ("Notion", "Linear"), the answer never uses it as a proper
  noun in mid-sentence, and it neither cites nor writes the brand's domain. One small OpenAI
  call (`MENTION_CHECK_MODEL`) then decides whether it meant the brand; its tokens and cost are
  recorded on the run, and it does not count towards the daily limit. A rejected match is not
  counted; one that could not be checked is counted and flagged.
- **Changing your names, domains or competitors re-measures what is stored.** Mentions, owner
  classes and rates are rebuilt from the saved responses; nothing is asked again. A competitor
  can be edited in place in Settings.
- **Being named is not always being found.** When the only thing an answer says about you is
  that it could not find you, the run still counts as naming you, and the question page says in
  how many runs that was the case.
- **Cost needs a price.** A run's cost is worked out from `MODEL_PRICES` (see `.env.example`),
  per million tokens for each model. Without a price for a model its runs record tokens and no
  cost; Settings says which models have none. Perplexity reports its own cost.
- An API with web search is not the consumer app. Results describe what the provider's API
  returns, which may differ from what a signed-in person sees.

## Discovering questions

Discover proposes questions; nothing it proposes is observed or used in an experiment until
you accept it.

1. **What you sell.** Add your offerings, each with the everyday words customers use for that
   kind of thing ("bread flour", "flour"). "Suggest from my site" reads your home page and
   proposes them in one model call. Edit or remove anything that is wrong.
2. **Find questions.** One model call writes questions from your home page and description;
   one more per offering works out the customer needs behind it and writes questions around
   each need that name neither you nor the product. The number of calls is shown before you
   click, and the result records the tokens and, where a price is configured, the cost.
3. **Engine searches.** Every search a real engine runs during an observation becomes a
   candidate, linked to the question that was being answered. This needs no model call and
   happens by itself after each observation.
4. **Review.** Accept or reject each candidate. With the list focused, A accepts, R rejects,
   and J and K move.

Things to know:

- **Directness is a rule, not a judgement.** A question is direct when it contains your name,
  an alias or a domain; adjacent when it contains one of your offerings' words; indirect when
  it contains neither. It is recomputed when names or words change, and left blank while no
  offering has words. A search like "King Arthur sourdough starter" counts as direct only if
  "King Arthur" is one of your aliases.
- **The same question is not proposed twice.** Two texts are one question when they match once
  case, spacing and the final punctuation mark are ignored, or when their embeddings are at
  least `DISCOVER_DUPLICATE_SIMILARITY` alike (0.9). Rejected and removed questions count, so
  a rejection sticks. Needs are merged the same way. An engine's search is held to a lower
  bar against the one question it was issued for (`DISCOVER_REWORDING_SIMILARITY`, 0.85):
  engines mostly search for what they were asked in fewer words, and that is counted on the
  question itself.
- **Only the home page is read.** One page, through the same guarded fetcher as the simulated
  engine, cut to `DISCOVER_SITE_TEXT_LIMIT` characters. The page text and your description are
  sent to the model provider.
- **A search is often not a question.** Mined candidates are kept as the engine wrote them
  ("sourdough bulk fermentation final proof overnight"), because that is what was searched;
  only search operators (`site:example.com`) and the quotes around a phrase are left out.
  They are listed after the questions written for the project, under "Engine searches", and
  Home counts them apart from the candidate questions.
- **One generation at a time per project.** It waits its turn behind runs in progress. A job
  whose worker died is marked failed after fifteen minutes and can be started again.
- **Several workers are safe.** Proposing questions for a project takes a lock on it, so two
  observations that finish together do not propose the same candidate.

## Finding pathways

A pathway is a customer need one of your offerings could answer, where a real engine answered a
question about it without citing you. The Pathways page lists them and says, for each, where you
fell out of the answer and what to test. Nothing on it calls a model except the optional rewrite.

- **A question joins a pathway through its need.** Questions written in Discover have one. For a
  question you typed, choose its need on the Pathways page, or add a need and the offering that
  answers it. A search mined from a question takes that question's need.
- **Only recent observations count.** A question is on a pathway when at least one engine cited
  you in none of its answers over the last `BRIDGE_WINDOW_DAYS` days (30), under the project's
  current search setting. Engines are judged one at a time: a question ChatGPT always cites you
  for can still be a pathway on Claude.
- **The gap is read from what each engine retrieved.** "Found, not cited": your page was in that
  engine's search results. "Not found": another engine found a page of yours for the same
  question, or the offering lists a page, and this engine did not bring it back. "No page":
  neither. Listing a page on an offering (Discover, edit the offering) is how you say one exists.
- **Three scores, shown separately.** Relevance is how alike the need and the offering's
  description are. Openness is the share of those answers with no competitor named or cited; it
  is empty until the project has a competitor. Reach counts the questions, once per engine, that
  issue the same searches or cite the same sources. Pathways are sorted by their product. A
  pathway shows how many answers it rests on; one or two answers can change with the next
  observation.
- **Open in Simulate** copies your default world, adds the rule that tests the gap, and opens a
  new experiment with the pathway's questions selected. The rule is drafted from what was
  observed, with no model call: your page is listed with the title and snippet a live engine
  was shown. For "No page" the new page is an outline you must write. Read a drafted rule
  before you start; nothing runs until you do.
- **Draft a rewrite** is one model call, started by you, for a world opened from the pathway. It
  rewrites your page to answer the questions directly and is saved in that world only if every
  number and link on the page is still there and no number, link or name was added. That check
  cannot tell whether a sentence says something your page does not, so read the result.
- **The list keeps itself current.** It is rebuilt from stored observations when you open the
  page and by an idle worker, never from a model. Dismissing a pathway survives a rebuild.

## Checking outcomes

Simulate predicts; Outcomes checks the prediction on the real engines. Every finished experiment
whose effect on visibility share or citation rate was supported is followed, and graded from the
daily observations. Grading reads stored answers and calls no model.

- **It needs the daily schedule.** A grade compares live answers before and after a date, so the
  questions of the experiment must be observed every day, starting at least two weeks before the
  change ships. The schedule is off until you turn it on in Settings. Once on, it asks every
  accepted question of the project, not only the experiment's: questions x engines x runs per
  question in paid runs each day. The Outcomes page shows both numbers, for the experiments'
  questions and for the whole project. The experiments' questions are asked first, so the daily
  limit cuts other questions before them.
- **Record the shipped change** on the experiment's outcome page: the page that changed and the
  day it went live. The form shows, per engine, whether the 14 days before that day hold enough
  answers to grade against.
- **Three checkpoints: 7, 14 and 28 days after the change.** Each compares the 7 days before the
  checkpoint with the 14 days before the change, per engine, on visibility share (citation rate
  for an engine that does not expose citation positions). Days are UTC. A checkpoint waits up to
  `VALIDATE_GRACE_HOURS` (6) for runs still in flight, then is graded without them.
- **Four grades.** *Verified*: the metric rose, the 95% interval of the rise lies above zero, and
  a shipped change is on record. *Resolved unattributed*: the same rise with no change on record;
  checkpoints then count from the day the experiment finished. *Unchanged*: the engine answered
  and the metric did not rise. *Unobservable*: a window holds too few answers, which means fewer
  than `VALIDATE_MIN_RUNS` (3) per question or answers on fewer than `VALIDATE_MIN_DAYS` (3) days.
  An unobservable checkpoint is never counted as a miss.
- **A grade is not proof of cause.** It says the metric moved on that engine after the change.
  Engines and the web change on their own, and nothing here rules that out. The interval
  resamples whole days and questions, because answers given on one day move together.
- **Only the tested pages count** when the experiment names target pages: live figures are
  recomputed from the stored answers for those pages alone. Answers collected under the other
  search setting are left out.
- **Nothing is edited.** Shipped changes and grades are append-only, enforced by the database. A
  correction or a withdrawal is a new record, the newest record is in force, and the checkpoints
  start again from its day. Earlier grades stay in the history.
- **Simulator hit rate**, per engine: of the experiments with a shipped change on record, how many
  were verified at day 28, counting only metrics the experiment itself found supported. It is
  shown as counts, with unobservable and waiting ones beside it.
- **Share links** open one experiment result or the outcomes summary, read-only, for someone
  without an account. A link is shown once; the server keeps only a digest of it. It lasts
  `SHARE_LINK_DEFAULT_DAYS` (30) and can be revoked in Settings. The secret part travels after
  the `#` of the address and in a request header, so it is not written to access logs.

## Trying it without keys

Fixture mode replaces the model, the search provider and the embedding model with
deterministic scripts, so the whole flow works offline. Its answers are not real, so it only
starts on a database whose name ends in `_demo` or `_test`, and the app shows a banner.

```bash
export FIXTURE_MODE=true SESSION_COOKIE_SECURE=false
export DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_demo
uv run python -m backend.app.devtools.reset_demo --user demo --password "a long password"   # erases georilla_demo
uv run uvicorn backend.app.main:app --port 8001 &
uv run python -m backend.app.jobs.worker &
./frontend.sh
```

Outcomes needs weeks of daily answers around a shipped change. To see it without waiting, add a
project of invented, back-dated observations to the same demo database:

```bash
uv run python -m backend.app.devtools.seed_validate --user demo   # refuses any database not named *_demo or *_test
```

Open "Validate demo", then Outcomes, and record a shipped change dated 12 days ago.

## Development

```bash
uv run ruff check backend
TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_test uv run pytest
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
E2E_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_e2e_test npm run e2e
```

`npm run e2e` starts the API, a worker and the web app in fixture mode on their own ports and
drives the flow in a browser: questions, an observation on scripted engines, a treatment world,
an experiment and its verdict.
It rebuilds `georilla_e2e_test` every time.

Tests refuse to run against a database whose name does not end in `_test`, and build their
schema by migrating an empty database, so they also prove a clean install works. They never
call a model or search provider.

The web app builds its screens from one small set of parts in `frontend/src/components`:

- `Select`, `Menu` and `Dialog` wrap Radix; the command palette (Ctrl K) uses cmdk. They bring the
  keyboard handling, focus trapping and placement, and are styled in `src/index.css`.
- Every chart is drawn with Recharts through `RateChart`, including the outcome trend and the
  small trend in the Outcomes table. A measured line is always solid and a simulated level always
  dashed, and each chart has a Table switch that shows the same figures. Pages import the chart
  from `charts.tsx`, which fetches Recharts the first time a chart is shown instead of with the app.
- `widgets.tsx` holds the figure tiles, the rate with its count and bar, and the share bar.
- Dates are written one way, "5 Dec 2026", by the helpers in `src/lib/dates.ts`. Calendar days
  from the server are shown as sent; moments are shown in the reader's own time zone.

Other commands:

```bash
uv run python -m backend.app.cli run-stats --hours 24  # recent runs by status, and failed runs by cause
uv run python -m backend.app.cli set-password NAME     # reset a password; signs the user out everywhere
uv run python -m backend.app.cli same-world-check ID   # test the interval method on a same-world experiment
uv run alembic revision --autogenerate -m "message"    # after changing backend/app/models.py
```

## Configuration

Everything is read from the environment or `.env`; see `.env.example`. Set
`ENVIRONMENT=production` on a real deployment: the API and the worker then refuse to start with
a default `SECRET_KEY`, the default database password or an insecure session cookie.

Logs and errors:

- `LOG_FORMAT=json` makes the API and the worker write one JSON object per line. Every request
  is logged with its status, duration and an id, which is also returned in the `X-Request-ID`
  header (an id sent by a proxy is kept). A request that crashes is logged once, with its
  traceback, and answers 500 with the same id in the header and the body. The server's access
  lines are switched off, since they would repeat the request log. The worker logs each run
  and, every five minutes, the last hour's runs by status and failures by cause.
- `SENTRY_DSN` sends unhandled errors and log lines at error level to Sentry. What is sent is the
  error's type and message, the stack trace with the source lines around it, and the run or
  request id. Request and response bodies, headers, cookies, query strings, the signed-in user,
  model prompts and replies, SQL parameters and local variables are not sent. An error message
  can still quote what a provider replied when it refused a request, so treat Sentry as holding
  fragments of provider error text, not as holding none of your data.
- `SENTRY_TRACES_SAMPLE_RATE` (0 to 1, default 0) also sends request timings for that share of
  requests: paths, durations and SQL statements without their values.
