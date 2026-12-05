# GeoRilla

GeoRilla tests whether a change to your content would get you cited by AI search engines,
before you ship the change. You ask the same customer questions in two "worlds" — the web as it
is, and the web with your change — and it reports whether your share of the answer moved.

This repository holds phase 1 of the product: the simulated engine, worlds and their rules,
hand-entered questions, and experiments with a measured result.

## Parts

| Part | Where | What it does |
| --- | --- | --- |
| API | `backend/app` | FastAPI on Postgres with pgvector |
| Worker | `backend/app/jobs/worker.py` | Runs queued questions through the model |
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
3. **Worlds**: copy the default world and add the one change to test — an injected search
   result, a rewritten listing, a patched page or a mock page.
4. **Experiments**: pick the questions and the two worlds, save, then start. The result shows
   the difference in visibility share with a 95% interval and a verdict.
5. **Explore**: ask a single question in a world and inspect every search and page it used.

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

## Development

```bash
uv run ruff check backend
TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_test uv run pytest
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
E2E_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/georilla_e2e_test npm run e2e
```

`npm run e2e` starts the API, a worker and the web app in fixture mode on their own ports and
drives the phase 1 flow in a browser: questions, a treatment world, an experiment, its verdict.
It rebuilds `georilla_e2e_test` every time.

Tests refuse to run against a database whose name does not end in `_test`, and build their
schema by migrating an empty database, so they also prove a clean install works. They never
call a model or search provider.

Other commands:

```bash
uv run python -m backend.app.cli set-password NAME     # reset a password; signs the user out everywhere
uv run python -m backend.app.cli same-world-check ID   # test the interval method on a same-world experiment
uv run alembic revision --autogenerate -m "message"    # after changing backend/app/models.py
```

## Configuration

Everything is read from the environment or `.env`; see `.env.example`. Set
`ENVIRONMENT=production` on a real deployment: the API and the worker then refuse to start with
a default `SECRET_KEY`, the default database password or an insecure session cookie.
