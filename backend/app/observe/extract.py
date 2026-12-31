"""Turning a provider's raw response into what GeoRilla measures.

Each engine target has one parser. A parser is pure: raw body in, `Extracted`
out. Every derived field can therefore be recomputed from the stored raw body,
and EXTRACTOR_VERSION is stored beside it so history can be re-derived when a
parser changes.

All parsers produce the same answer form: text with `[n]` markers and a source
registry, the form the simulated engine writes. One measurement path and one
citation renderer then serve both live and simulated runs.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.app.measure.identity import normalize_url

EXTRACTOR_VERSION = "3"     # 3: ChatGPT sources carry the title and snippet its search gave them

_INLINE_LINK = re.compile(r"^\s*\(?\s*(?:\[[^\]]*\]\([^)]*\)\s*,?\s*)+\)?\s*$")
_BARE_MARKER = re.compile(r"^\s*(?:\[\d+\]\s*)+$")
# What OpenAI's search puts in a snippet for the model alone: a citation token wrapped in
# private-use characters, a word limit, and when the page was published and crawled.
_CITE_TOKEN = re.compile("\ue200cite\ue202.*?\ue201\\s*")
_WORD_LIMIT = re.compile(r"\[wordlim:\s*\d+\]\s*", re.IGNORECASE)
_CRAWL_NOTE = re.compile(r"^(?:(?:Published|Crawled):[^;]*;\s*)+", re.IGNORECASE)
_PUBLISHED = re.compile(r"^(?:Crawled:[^;]*;\s*)*Published:\s*([^;]+);", re.IGNORECASE)
_PRIVATE_USE = re.compile("[\ue000-\uf8ff]")


class ExtractionError(ValueError):
    """The raw body does not have the shape this parser expects."""


@dataclass
class Source:
    number: int
    url: str
    title: str = ""
    snippet: str = ""                   # the search's own extract of the page, when the engine reports one
    retrieved_by: str | None = None     # the engine query that returned it; None when only cited
    retrieved: bool = False
    cited: bool = False


@dataclass
class Extracted:
    text: str = ""                                          # the answer, citations as [n] markers
    queries: list[str] = field(default_factory=list)        # in the order the engine issued them
    sources: list[Source] = field(default_factory=list)     # numbered in order of first appearance
    search_calls: int = 0
    failed_searches: int = 0
    usage: dict[str, int] = field(default_factory=dict)     # prompt_tokens, completion_tokens
    provider_cost: float | None = None                      # when the provider reports it
    model: str = ""                                         # the model that served the answer
    status: str = "completed"                               # completed | refused | incomplete | failed

    @property
    def searched(self) -> bool:
        return self.search_calls > 0

    def registry(self) -> dict[int, str]:
        return {source.number: source.url for source in self.sources}


def clean_url(url: str) -> str:
    """Drop tracking parameters engines append to the URLs they cite."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def search_snippet(text: object) -> str:
    """A snippet as OpenAI's search gave it, without what the search adds for the model alone.

    The dates go too: a snippet is kept and shown, and used as the "now" side of a rewording.
    The page's age is read apart, by `search_age`.
    """
    text = _WORD_LIMIT.sub("", _CITE_TOKEN.sub("", str(text or ""))).lstrip()
    return _PRIVATE_USE.sub("", _CRAWL_NOTE.sub("", text)).strip()


def search_age(text: object) -> str:
    """How old OpenAI's search says a page is, as it tells the model ("6.7 years ago"), read
    from the start of the snippet it gave. Empty when it does not say."""
    text = _WORD_LIMIT.sub("", _CITE_TOKEN.sub("", str(text or ""))).lstrip()
    found = _PUBLISHED.match(text)
    return _PRIVATE_USE.sub("", found.group(1)).strip() if found else ""


class _Registry:
    def __init__(self) -> None:
        self.by_key: dict[str, Source] = {}

    def add(self, url: str, title: str = "", *, snippet: str = "", query: str | None = None,
            retrieved: bool = False, cited: bool = False) -> Source:
        url = clean_url(url)
        key = normalize_url(url)
        source = self.by_key.get(key)
        if source is None:
            source = Source(number=len(self.by_key) + 1, url=url)
            self.by_key[key] = source
        source.title = source.title or (title or "")
        source.snippet = source.snippet or snippet
        if retrieved:
            source.retrieved = True
            source.retrieved_by = source.retrieved_by or query
        source.cited = source.cited or cited
        return source

    def sources(self) -> list[Source]:
        return sorted(self.by_key.values(), key=lambda s: s.number)


def _with_markers(text: str, annotations: list[dict], registry: _Registry) -> str:
    """Rewrite offset-based citations as [n] markers.

    A citation whose span is itself a link or a marker is replaced by its
    marker. A citation that spans a passage keeps the passage and gets the
    marker after it. Working from the end keeps earlier offsets valid.
    """
    spans = []
    for annotation in annotations:
        if annotation.get("type") != "url_citation" or not annotation.get("url"):
            continue
        start, end = annotation.get("start_index"), annotation.get("end_index")
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end <= len(text):
            continue
        source = registry.add(annotation["url"], annotation.get("title") or "", cited=True)
        spans.append((start, end, source.number))
    for start, end, number in sorted(spans, reverse=True):
        span = text[start:end]
        marker = f"[{number}]"
        if _INLINE_LINK.match(span) or _BARE_MARKER.match(span):
            text = text[:start] + marker + text[end:]
        else:
            text = text[:end] + marker + text[end:]
    return text


# ── ChatGPT through the OpenAI Responses API ──────────────────────────────────

def extract_openai(raw: dict) -> Extracted:
    if not isinstance(raw.get("output"), list):
        raise ExtractionError("no output list")
    out, registry, parts = Extracted(model=str(raw.get("model") or "")), _Registry(), []
    for item in raw["output"]:
        kind = item.get("type")
        if kind == "web_search_call":
            action = item.get("action") or {}
            if action.get("type") == "search":
                out.search_calls += 1
                queries = [q for q in (action.get("queries") or [action.get("query")]) if q]
                out.queries.extend(queries)
                asked = queries[0] if queries else None
                for source in action.get("sources") or []:
                    if source.get("url"):
                        registry.add(source["url"], query=asked, retrieved=True)
                # The search's own title and snippet for each page. They come after the addresses,
                # so every source keeps the number it had before these were asked for.
                for result in item.get("results") or []:
                    if result.get("url") and result.get("type", "text_result") == "text_result":
                        registry.add(result["url"], " ".join(str(result.get("title") or "").split()),
                                     snippet=search_snippet(result.get("snippet")), query=asked, retrieved=True)
            elif action.get("type") == "open_page" and action.get("url"):
                registry.add(action["url"], retrieved=True)
            if item.get("status") == "failed":
                out.failed_searches += 1
        elif kind == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    parts.append(_with_markers(part.get("text") or "", part.get("annotations") or [], registry))
                elif part.get("type") == "refusal":
                    out.status = "refused"
    out.text = "".join(parts)
    out.sources = registry.sources()
    usage = raw.get("usage") or {}
    out.usage = {
        "prompt_tokens": int(usage.get("input_tokens") or 0),
        "completion_tokens": int(usage.get("output_tokens") or 0),
    }
    if raw.get("status") == "incomplete" and out.status == "completed":
        out.status = "incomplete"
    elif raw.get("status") == "failed":
        out.status = "failed"
    return out


# ── Claude through the Anthropic Messages API ─────────────────────────────────

_SEARCH_BLOCKS = ("server_tool_use", "web_search_tool_result")


def extract_anthropic(raw: dict) -> Extracted:
    """`raw` is {"messages": [...]}: one Message per request of the turn (more
    than one only when the API paused the turn and it was resumed).

    Claude writes short notes before and between its searches ("Nothing on that
    yet. Let me try another search."). They are working notes, not the answer:
    the answer is the text after the last search. When nothing follows the last
    search (the turn was cut off), all the text is kept so the run is not empty.
    """
    messages = raw.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ExtractionError("no messages")
    out, registry = Extracted(), _Registry()
    queries_by_call: dict[str, str] = {}
    prompt = completion = 0
    texts: list[tuple[int, dict]] = []      # (position among all blocks, text block)
    last_search = -1
    position = 0
    for message in messages:
        out.model = str(message.get("model") or out.model)
        usage = message.get("usage") or {}
        prompt += int(usage.get("input_tokens") or 0) + int(usage.get("cache_read_input_tokens") or 0) \
            + int(usage.get("cache_creation_input_tokens") or 0)
        completion += int(usage.get("output_tokens") or 0)
        for block in message.get("content") or []:
            position += 1
            kind = block.get("type")
            if kind in _SEARCH_BLOCKS:
                last_search = position
            if kind == "server_tool_use" and block.get("name") == "web_search":
                query = str((block.get("input") or {}).get("query") or "")
                queries_by_call[str(block.get("id"))] = query
                out.search_calls += 1
                if query:
                    out.queries.append(query)
            elif kind == "web_search_tool_result":
                content = block.get("content")
                if isinstance(content, list):
                    query = queries_by_call.get(str(block.get("tool_use_id")))
                    for result in content:
                        if result.get("type") == "web_search_result" and result.get("url"):
                            registry.add(result["url"], result.get("title") or "", query=query, retrieved=True)
                else:   # an error object, e.g. {"type": "web_search_tool_result_error", "error_code": ...}
                    out.failed_searches += 1
            elif kind == "text":
                texts.append((position, block))
    answer = [block for at, block in texts if at > last_search]
    if not "".join(block.get("text") or "" for block in answer).strip():
        answer = [block for _, block in texts]
    parts = []
    for block in answer:
        numbers: list[int] = []
        for citation in block.get("citations") or []:
            if citation.get("url"):
                number = registry.add(citation["url"], citation.get("title") or "", cited=True).number
                if number not in numbers:
                    numbers.append(number)
        parts.append((block.get("text") or "") + "".join(f"[{n}]" for n in numbers))
    out.text = "".join(parts).lstrip()
    out.sources = registry.sources()
    out.usage = {"prompt_tokens": prompt, "completion_tokens": completion}
    stop = messages[-1].get("stop_reason")
    if stop == "refusal":
        out.status = "refused"
    elif stop in ("max_tokens", "pause_turn"):
        out.status = "incomplete"
    return out


# ── Perplexity through its Agent API ──────────────────────────────────────────

def extract_perplexity(raw: dict) -> Extracted:
    if not isinstance(raw.get("output"), list):
        raise ExtractionError("no output list")
    out, registry, parts = Extracted(model=str(raw.get("model") or "")), _Registry(), []
    for item in raw["output"]:
        kind = item.get("type")
        if kind == "search_results":
            out.search_calls += 1
            queries = [q for q in item.get("queries") or [] if q]
            out.queries.extend(queries)
            for result in item.get("results") or []:
                if result.get("url"):
                    # One item can carry several queries; the first is recorded as the retriever.
                    registry.add(result["url"], result.get("title") or "", query=queries[0] if queries else None, retrieved=True)
        elif kind == "fetch_url_results":
            for content in item.get("contents") or []:
                if content.get("url"):
                    registry.add(content["url"], content.get("title") or "", retrieved=True)
        elif kind == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    parts.append(_with_markers(part.get("text") or "", part.get("annotations") or [], registry))
    out.text = "".join(parts)
    out.sources = registry.sources()
    usage = raw.get("usage") or {}
    out.usage = {
        "prompt_tokens": int(usage.get("input_tokens") or 0),
        "completion_tokens": int(usage.get("output_tokens") or 0),
    }
    cost = (usage.get("cost") or {}).get("total_cost")
    out.provider_cost = float(cost) if isinstance(cost, int | float) else None
    status = raw.get("status")
    if status in ("failed", "cancelled"):
        out.status = "failed"
    elif status == "incomplete":
        out.status = "incomplete"
    return out


PARSERS = {
    "openai-api": extract_openai,
    "anthropic-api": extract_anthropic,
    "perplexity-api": extract_perplexity,
}


def extract(provider: str, raw: dict) -> Extracted:
    parser = PARSERS.get(provider)
    if parser is None:
        raise ExtractionError(f"no parser for provider {provider!r}")
    return parser(raw)
