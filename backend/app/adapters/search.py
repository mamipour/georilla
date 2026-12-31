"""Live web search behind one interface."""
from __future__ import annotations

import re
import textwrap
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.app.adapters import fetch as fetch_adapter
from backend.app.adapters.fetch import FetchError
from backend.app.config import settings
from backend.app.measure.identity import host_of, normalize_url
from backend.app.observe.extract import search_age, search_snippet


class SearchError(Exception):
    """The search provider failed after its retries."""


class SearchProvider(Protocol):
    def search(self, query: str) -> list[dict]: ...


_RETRY_DELAYS = (0.5, 1.5)


class TavilySearch:
    name = "tavily"
    cache_source = "live"       # what a cached result of this provider is marked with

    def search(self, query: str) -> list[dict]:
        import httpx

        last: Exception | None = None
        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                response = httpx.post(
                    "https://api.tavily.com/search",
                    json={"api_key": settings.search_api_key.strip(), "query": query, "max_results": 8},
                    timeout=15,
                )
                response.raise_for_status()
                return [
                    {
                        "url": row.get("url", ""),
                        "title": row.get("title", ""),
                        "snippet": row.get("content", row.get("snippet", "")),
                    }
                    for row in response.json().get("results", [])
                    if row.get("url")
                ]
            except Exception as exc:  # network error, bad status or bad JSON
                last = exc
                if attempt < len(_RETRY_DELAYS):
                    time.sleep(_RETRY_DELAYS[attempt])
        raise SearchError(f"{type(last).__name__}") from last


# ── OpenAI's own web search ───────────────────────────────────────────────────

SEARCH_PROMPT = (
    "Run one web search for exactly this query, word for word, and no other search:\n\n{query}\n\n"
    "After the search, reply with only the word: done"
)
# What a search call is asked to report: the addresses it listed, and the title and snippet it
# gave the model for each.
SEARCH_INCLUDE = ["web_search_call.action.sources", "web_search_call.results"]
MIN_PAGE_TEXT = 200         # characters; less than this is a page that needs a browser, or a block page
PASSAGES = 3
PASSAGE_LENGTH = 450
_WORD = re.compile(r"[a-z0-9]+")
_SENTENCE = re.compile(r"[a-z][.!?](\s|$)")
_COMMON = frozenset("the a an and or of to for in on with my your how what where can is are do does i me".split())


def clean_url(url: str) -> str:
    """A result's address without the tracking the search added. Of a fragment only "#page=12"
    is kept: it says where in a PDF the search pointed.

    Rules for a page match on its normalised URL, which keeps the query string, so a rule
    for "https://you.com/page" would miss "https://you.com/page?utm_source=openai".
    """
    parts = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_")])
    page = re.fullmatch(r"page=\d{1,5}", parts.fragment)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, page.group(0) if page else ""))


def listed_urls(body: dict) -> list[str]:
    """The addresses a Responses body lists for its searches, in the order given, each once."""
    seen: dict[str, str] = {}
    for item in body.get("output") or []:
        if item.get("type") != "web_search_call":
            continue
        for source in (item.get("action") or {}).get("sources") or []:
            url = clean_url(str(source.get("url") or ""))
            if url.startswith(("http://", "https://")):
                seen.setdefault(normalize_url(url), url)
    return list(seen.values())


def listed_results(body: dict) -> list[dict]:
    """The pages a Responses body lists for its searches, each once, with the title and snippet
    the search gave, and the age it gave the page as `published`. A page listed by address
    alone has none of them.

    The order is the one the addresses are listed in, as it was before the results were asked
    for. The results come in another order of their own; a page only they name comes last.
    """
    seen: dict[str, dict] = {
        normalize_url(url): {"url": url, "title": "", "snippet": "", "published": ""} for url in listed_urls(body)
    }
    for item in body.get("output") or []:
        if item.get("type") != "web_search_call":
            continue
        for result in item.get("results") or []:
            url = clean_url(str(result.get("url") or ""))
            if result.get("type", "text_result") != "text_result" or not url.startswith(("http://", "https://")):
                continue
            row = seen.setdefault(normalize_url(url), {"url": url, "title": "", "snippet": "", "published": ""})
            row["title"] = row["title"] or " ".join(str(result.get("title") or "").split())     # a PDF's title can run over lines
            if not row["snippet"]:
                row["snippet"], row["published"] = search_snippet(result.get("snippet")), search_age(result.get("snippet"))
    return list(seen.values())


def with_results(create: Callable[..., Any], **request: Any) -> Any:
    """A Responses call that also asks for each search's results. A request that is refused
    is made once more for the addresses alone: a model that cannot report its results then
    answers as it did before, and a request that is wrong for another reason is refused again.
    """
    import openai

    try:
        return create(include=SEARCH_INCLUDE, **request)
    except openai.BadRequestError:
        return create(include=SEARCH_INCLUDE[:1], **request)


def passages(text: str, query: str) -> str:
    """The parts of a page closest to the query, in page order, cut to the size a search
    snippet has. It stands in for the search's own snippet where the search gave none."""
    chunks: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Prose joins prose. A menu or a heading stays apart, so it cannot ride along with a paragraph.
        alike = bool(chunks) and bool(_SENTENCE.search(chunks[-1])) == bool(_SENTENCE.search(line))
        if alike and len(chunks[-1]) + len(line) + 1 <= PASSAGE_LENGTH:
            chunks[-1] = f"{chunks[-1]} {line}"
        else:
            chunks.extend(textwrap.wrap(line, PASSAGE_LENGTH))      # a long paragraph becomes several
    terms = set(_WORD.findall(query.lower())) - _COMMON

    def score(chunk: str) -> float:
        matched = len(terms & set(_WORD.findall(chunk.lower())))
        # A menu or a tag list holds many of the words and says nothing: prose counts for more.
        return matched if _SENTENCE.search(chunk) else matched / 4

    scored = [(score(chunk), -index) for index, chunk in enumerate(chunks)]
    best = sorted(range(len(chunks)), key=lambda index: scored[index], reverse=True)[:PASSAGES]
    if best and scored[best[0]][0] > 0:
        # A passage far weaker than the best one is left out, however few are left.
        best = [index for index in best if scored[index][0] * 2 >= scored[best[0]][0]]
    else:
        best = list(range(min(PASSAGES, len(chunks))))      # nothing matches: the page's opening
    return " [...] ".join(chunks[index] for index in sorted(best))


def _ask_openai(query: str) -> dict[str, Any]:
    import openai

    client = openai.OpenAI(api_key=settings.openai_api_key.strip(), timeout=180, max_retries=2)
    response = with_results(
        client.responses.create, model=settings.observe_openai_model, input=SEARCH_PROMPT.format(query=query),
        tools=[{"type": "web_search"}], tool_choice="required", max_tool_calls=1,
    )
    return response.model_dump(mode="json")


class OpenAISearch:
    """OpenAI's web search, asked for one query at a time.

    Each result is listed with the title and snippet the search itself wrote for the model,
    less its marks (a citation token, a word limit), and with the page's age as the search
    states it, kept apart as `published`: the simulated engine chooses what to read from what
    a real one is shown. Where the search gave an address
    and no snippet, the page is fetched here for its title and a snippet cut from it; such a
    page that cannot be read (one that needs a browser, a site that refuses the fetcher, a
    scanned PDF) is left out and the next result takes its place.

    One instance serves one run, so what it spent can be recorded with that run.
    """

    name = "openai"
    cache_source = "openai"

    def __init__(self, ask: Callable[[str], dict[str, Any]] | None = None) -> None:
        self._ask = ask or _ask_openai
        self.model = settings.observe_openai_model
        self.usage: dict[str, int] = {}
        self.calls = 0
        self.pages_tried = 0
        self.pages_unreadable = 0
        self.snippets_given = 0     # delivered with the search's own snippet
        self.snippets_cut = 0       # delivered with a snippet cut here from the page

    def search(self, query: str) -> list[dict]:
        try:
            body = self._ask(query)
        except Exception as exc:  # the provider failed after the client's own retries
            raise SearchError(type(exc).__name__) from exc
        self.calls += 1
        spent = body.get("usage") or {}
        for ours, theirs in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens")):
            self.usage[ours] = self.usage.get(ours, 0) + int(spent.get(theirs) or 0)

        wanted = settings.search_results_delivered
        found = listed_results(body)[: wanted + wanted // 2 + 1]      # spares for the pages that cannot be read
        bare = [row["url"] for row in found if not row["snippet"]]
        pages: dict[str, fetch_adapter.Page | None] = {}
        if bare:
            with ThreadPoolExecutor(max_workers=min(8, len(bare))) as pool:
                pages = dict(zip(bare, pool.map(self._read, bare), strict=True))
        rows, given = [], []
        for row in found:
            url, title, snippet = row["url"], row["title"], row["snippet"]
            if not snippet:
                self.pages_tried += 1
                page = pages[url]
                if page is None:
                    self.pages_unreadable += 1
                    continue
                title, snippet = title or page.title, passages(page.text, query)
            rows.append({"url": url, "title": title or host_of(url), "snippet": snippet,
                         **({"published": row["published"]} if row["published"] else {})})
            given.append(bool(row["snippet"]))
        self.snippets_given += sum(given[:wanted])
        self.snippets_cut += len(given[:wanted]) - sum(given[:wanted])
        return rows[:wanted]

    @staticmethod
    def _read(url: str) -> fetch_adapter.Page | None:
        try:
            page = fetch_adapter.fetch_document(url)
        except FetchError:
            return None
        return page if len(page.text) >= MIN_PAGE_TEXT else None


def run_stats(provider: SearchProvider | None) -> dict:
    """What a run's metrics say about its search: which provider, and what that provider spent."""
    stats: dict[str, Any] = {"search_provider": getattr(provider, "name", None)}
    if getattr(provider, "calls", 0):
        stats["search_model"] = provider.model
        stats["search_usage"] = dict(provider.usage)
        stats["search_pages"] = {"tried": provider.pages_tried, "unreadable": provider.pages_unreadable}
        stats["search_snippets"] = {"given": provider.snippets_given, "cut": provider.snippets_cut}
    return stats


def _default() -> SearchProvider | None:
    if settings.search_provider == "openai":
        return OpenAISearch() if settings.openai_api_key.strip() else None
    return TavilySearch() if settings.search_api_key.strip() else None


# Replaced in tests. Returns None when no live search is configured.
factory: Callable[[], SearchProvider | None] = _default


def get_search() -> SearchProvider | None:
    if settings.fixture_mode:
        from backend.app.adapters.fixture import FixtureSearch

        return FixtureSearch()
    return factory()


def configured() -> bool:
    return get_search() is not None


def cache_source() -> str:
    """The mark on cached results the current provider may reuse. Another provider's are skipped."""
    return getattr(get_search(), "cache_source", "live")
