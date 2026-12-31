# GeoRilla

[![CI](https://github.com/mamipour/georilla/actions/workflows/ci.yml/badge.svg)](https://github.com/mamipour/georilla/actions/workflows/ci.yml)

GeoRilla shows where AI search engines answer your customers' questions without citing you, and
lets you test a fix before you ship it.

It asks real engines (ChatGPT, Claude and Perplexity) the questions your customers ask and
stores what each one searched for, found and cited. Where you are missing, it says why. You can
then try a change, such as a rewritten page, a new page or a mention on someone else's site, on
a simulated engine and see whether your share of the answer moves. After you ship the change, it
checks the real engines again.

You run it on your own machine or server, with your own API keys.

## What it does

The app follows one loop. Each step is a page in the app.

| Page | What you do there |
| --- | --- |
| **Discover** | List what you sell. GeoRilla proposes the customer needs behind it and questions people would ask. You accept or reject each one |
| **Questions** | Ask the accepted questions on real engines, several times each, and see how often you were named and cited |
| **Sources** | See every site and page the engines found and cited, whose each one is, and where you could get a mention |
| **Pathways** | See the needs where an engine answered without citing you, and why: no page, page not found, or page found but not cited |
| **Experiments** | Test one change. The same questions are asked on the web as it is and on the web with your change, on a simulated engine |
| **Outcomes** | After you ship a change that an experiment supported, see whether the real engines moved |
| **Explore** | Ask one question on the simulated engine and inspect every search and page it used |

[How GeoRilla works](docs/how-it-works.md) walks through the loop step by step, from adding a
project to setting up an experiment.

## How it treats evidence

- **You decide what is tracked.** A question a model proposes is a candidate. It is not asked on
  any engine or used in a test until you accept it. Offerings and site labels a model suggests
  are applied as guesses for you to correct, and a label you set is never replaced by a model's.
- **Every figure comes from a stored answer.** Each engine's response is saved as it arrived.
  Rates are worked out from those, and are rebuilt when you change your names or competitors.
- **Answers vary, so questions are asked several times.** Five times per engine by default. An
  experiment gives a verdict only with at least five questions, and says "no verdict" otherwise.
- **Model calls are counted for you.** A button that makes model calls says how many before you
  press it, and an experiment shows an estimate of its cost. Observation buttons start paid runs
  at once, within a daily limit.

## Status

GeoRilla is early software. Things to know before you rely on it:

- **It reads engines through their APIs.** An API with web search is not the consumer app, and
  a signed-in person may see a different answer.
- **Three engines.** ChatGPT and Claude are checked against live answers. Perplexity is built
  from its documentation and has not been checked the same way.
- **No location setting.** Questions are sent without a country or language, and the checks
  that read answers were written for English.
- **No sign-up page.** Users are created from the command line.
- **No export.** Tables cannot be downloaded. Read-only share links cover experiment results
  and outcomes.
- **Outcomes follows citations.** An experiment judged on how often you are named, such as a
  mention on another site, is not graded on the real engines yet.

## Try it without keys

Fixture mode replaces the model, the search provider and the embedding model with scripted
answers, so the whole loop works offline and costs nothing. The answers are not real. For that
reason it only starts on a database whose name ends in `_demo` or `_test`, and the app shows a
banner.

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22+ and Postgres 16 with the
[pgvector](https://github.com/pgvector/pgvector) extension. One way to get the database:

```bash
docker run -d --name georilla-db -e POSTGRES_PASSWORD=postgres -p 5432:5432 pgvector/pgvector:pg16
```

Then:

```bash
uv sync --extra backend              # a large install: the embedding library brings PyTorch
cd frontend && npm install && cd ..

export FIXTURE_MODE=true SESSION_COOKIE_SECURE=false
export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/georilla_demo
uv run python -m backend.app.devtools.reset_demo --user demo --password "a long password"   # creates or erases georilla_demo
uv run uvicorn backend.app.main:app --port 8001 &
uv run python -m backend.app.jobs.worker &
./frontend.sh                        # web app on http://127.0.0.1:5174
```

Sign in as `demo` with the password you gave.

Outcomes needs weeks of daily answers around a shipped change. To see it without waiting, add a
project of invented, back-dated observations to the same demo database:

```bash
uv run python -m backend.app.devtools.seed_validate --user demo   # refuses any database not named *_demo or *_test
```

Open "Validate demo", then Outcomes, and record a shipped change dated 12 days ago.

## Run it on real engines

Install, and create an empty database:

```bash
cp .env.example .env
uv sync --extra backend
cd frontend && npm install && cd ..
createdb georilla                    # with the Docker database above: docker exec georilla-db createdb -U postgres georilla
```

Set these in `.env`:

| Setting | What it is for |
| --- | --- |
| `DATABASE_URL` | Your Postgres database |
| `SECRET_KEY` | Signs sessions. Use a long random value |
| `SESSION_COOKIE_SECURE` | Set it to `false` to sign in over plain http on your own machine. Keep it `true` behind https |
| `OPENAI_API_KEY` | The simulated engine, Discover's proposals, and observing ChatGPT |
| `SEARCH_API_KEY` | A [Tavily](https://tavily.com) key: the simulated engine's web search |
| `ANTHROPIC_API_KEY` | Optional. Observing Claude |
| `PERPLEXITY_API_KEY` | Optional. Observing Perplexity |
| `MODEL_PRICES` | Optional. Prices per million tokens, so runs can report their cost |

Create the tables and a user. The password is asked for, and needs at least 12 characters:

```bash
uv run alembic upgrade head          # creates the tables; enables the vector extension
uv run python -m backend.app.cli create-user YOUR_NAME
```

Then start the three processes, each in its own terminal:

```bash
./backend.sh      # API on http://127.0.0.1:8001
./worker.sh       # runs queued questions; start several to run an experiment faster
./frontend.sh     # web app on http://127.0.0.1:5174
```

The first start downloads a small embedding model (`all-MiniLM-L6-v2`) from Hugging Face. To
use a copy you already have, point `EMBEDDING_MODEL_DIR` at it.

### What it costs

Every observation and every experiment run is a paid call to a model provider.

- With 5 runs on 3 engines, 10 questions make 150 observation runs. A project may queue 200 a
  day unless you change the limit.
- An experiment makes questions × 2 sides × runs per question, and at most 400 runs.
- The daily observation schedule is off until you switch it on. Once on, it asks every accepted
  question every day.

### What leaves your machine

- Your questions go to each engine you observe, and to OpenAI for simulated runs.
- The simulated engine's searches go to Tavily, or to OpenAI with `SEARCH_PROVIDER=openai`.
- Proposals are OpenAI calls. Discover sends your home page's text, your description and your
  offerings. "Suggest needs" sends your questions and needs. Sorting sites on Sources sends
  what you sell and, for each cited site, its home page's title and opening lines and the titles
  of its cited pages. A rewrite sends the page's text.
- A brand name that could be an ordinary word sends the answer it was found in to OpenAI.
- GeoRilla fetches pages itself: your home page, the home pages of cited sites when you sort
  them, and the pages the simulated engine opens. The embedding model is downloaded from
  Hugging Face.
- GeoRilla has no telemetry of its own. Sentry is off unless you set `SENTRY_DSN`.

### Searching with OpenAI instead of Tavily

`SEARCH_PROVIDER=openai` makes the simulated engine search with OpenAI's own web search, the one
ChatGPT observations run on. In a test on 23 stored searches it delivered 16 of the 27 sites
ChatGPT had cited, against Tavily's 7. It is on trial:

- Each result is listed with the title and snippet the search itself wrote for the model,
  less its marks (a citation token, a word limit), and with the page's age as the search
  states it ("6.7 years ago"), which the simulated engine is given too. Where the
  search gives an address and no snippet, GeoRilla fetches the page for its title and a
  snippet; such a page it cannot read (one that needs a browser, a site that refuses the
  fetcher, a scanned PDF) is left out and the next result takes its place.
  ChatGPT observations keep the same title and snippet for each page the engine was shown.
- Every search is a model call. Its tokens are recorded with the run (`search_usage` in the
  run's metrics), added to the run's cost, and counted in the estimate shown before an
  experiment starts. Each run also records which provider it used (`search_provider`).
- Results cached by one provider are not reused by the other.

## A first session

1. **Add a project** with your name and website. Under **Settings**, add the other names and
   domains that count as you, and your competitors.
2. **Discover**: add what you sell, or let "Suggest from my site" propose it. "Find questions
   and needs" then writes candidate questions. Accept the ones worth tracking.
3. **Questions**: "Observe all" asks every accepted question on the real engines.
4. **Sources** and **Pathways**: read where you are cited, where you are not, and why.
5. **Experiments**: open a pathway in Simulate, or start a new experiment. Describe the one
   change to test, pick at least five questions, save, then start. The result shows the
   difference with a 95% interval and a verdict.
6. **Outcomes**: after a supported experiment, ship the change, record it, and see whether the
   real engines moved.

## Observing real engines

Observation asks a question on a real AI engine through that provider's own API and stores the
response exactly as it arrived.

| Engine | Key in `.env` | Status |
| --- | --- | --- |
| ChatGPT (OpenAI Responses API with web search) | `OPENAI_API_KEY` | Checked against live answers |
| Claude (Anthropic Messages API with web search) | `ANTHROPIC_API_KEY` | Checked against live answers |
| Perplexity (Agent API with web search) | `PERPLEXITY_API_KEY` | Built from the documentation; not yet checked against live answers |

Things to know:

- **The daily limit counts runs, not money.** A batch asked for by hand is refused whole if it
  does not fit; a scheduled batch is cut at the limit.
- **Engines often do not search.** Asked a how-to question with search left optional, ChatGPT's
  model answered from memory in our live checks, so there were no searches or sources to study.
  "Make every observation search the web" in Settings changes that. It shows what the engine
  finds, but no longer whether it would have searched on its own, so runs made under the two
  settings are reported separately. OpenAI's API enforces the search; Claude is asked to search
  and can decline; Perplexity always decides for itself.
- **Claude requests allow a server-side fallback.** If the model declines a request, Anthropic
  answers with another model, and the stored response records which model served.
- **Names that could be ordinary words get a second opinion.** A match is checked when the only
  name found is a single plain word (a brand called "Orbit", say), the answer never uses it as a
  proper noun in mid-sentence, and it neither cites nor writes the brand's domain. One small
  OpenAI call (`MENTION_CHECK_MODEL`) then decides whether it meant the brand; its tokens and
  cost are recorded on the run, and it does not count towards the daily limit. A rejected match
  is not counted; one that could not be checked is counted and flagged.
- **Changing your names, domains or competitors re-measures what is stored.** Mentions, owner
  classes and rates are rebuilt from the saved responses; nothing is asked again.
- **Being named is not always being found.** When the only thing an answer says about you is
  that it could not find you, the run still counts as naming you, and the question page says in
  how many runs that was the case.
- **Cost needs a price.** A run's cost is worked out from `MODEL_PRICES` (see `.env.example`).
  Without a price for a model its runs record tokens and no cost; Settings says which models
  have none. Perplexity reports its own cost.

Discover, Sources, Pathways and experiments are described in
[How GeoRilla works](docs/how-it-works.md).

## Checking outcomes

Simulate predicts; Outcomes checks the prediction on the real engines. Every finished experiment
whose effect on visibility share or citation rate was supported is followed, and graded from the
daily observations. Grading reads stored answers and calls no model.

- **It needs the daily schedule.** A grade compares live answers before and after a date, so the
  questions of the experiment must be observed every day, starting at least two weeks before the
  change ships. The schedule is off until you turn it on in Settings. Once on, it asks every
  accepted question of the project, not only the experiment's: questions × engines × runs per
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

## Parts

| Part | Where | What it does |
| --- | --- | --- |
| API | `backend/app` | FastAPI on Postgres with pgvector |
| Worker | `backend/app/jobs/worker.py` | Runs queued questions through the simulated engine or a real one, and the background jobs that propose things |
| Web app | `frontend` | React and Vite |

## Development

```bash
uv run ruff check backend
TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_test uv run pytest
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
E2E_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_e2e_test npm run e2e
```

`npm run e2e` starts the API, a worker and the web app in fixture mode on their own ports and
drives the loop in a browser: observing on scripted engines, an experiment and its verdict,
reviewing what Discover proposes, a pathway opened in Simulate, and a graded outcome with a
share link. It rebuilds `georilla_e2e_test` every time.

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
uv run python -m backend.app.cli same-world-check ID   # test the interval method on an experiment with nothing changed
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

## Licence

GeoRilla is released under the [MIT licence](LICENSE).
