"""Citation markers and the visibility share.

An answer cites sources with markers of the form ``[n]``. A marker belongs to
the sentence it appears in. The visibility share credits each cited source with
the words of the sentences that cite it, weighted towards the start of the
answer (AutoGEO's position-adjusted word count), and normalises across sources.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from backend.app.measure.sentences import split_sentences

_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_URL = re.compile(r"https?://\S+")
_WORD = re.compile(r"[^\W_]{3,}")


@dataclass(frozen=True)
class CitedSentence:
    index: int
    text: str
    words: int
    numbers: tuple[int, ...]


def parse_answer(answer: str) -> list[CitedSentence]:
    """Split the answer into sentences and read the markers in each one."""
    out: list[CitedSentence] = []
    for index, sentence in enumerate(split_sentences(answer)):
        numbers: list[int] = []
        for match in _MARKER.finditer(sentence):
            for part in match.group(1).split(","):
                number = int(part)
                if number not in numbers:
                    numbers.append(number)
        bare = _URL.sub(" ", _MARKER.sub(" ", sentence))
        out.append(CitedSentence(index, sentence, len(_WORD.findall(bare)), tuple(numbers)))
    return out


def source_shares(sentences: list[CitedSentence], known: set[int]) -> dict[int, float]:
    """Share of the answer's cited text credited to each source number.

    Sentence i of S (from 0) with w words citing c known sources credits each of
    them w * exp(-i / (S - 1)) / c. Markers that name no known source are
    ignored. An answer that cites nothing gives every source a share of 0.
    """
    total_sentences = len(sentences)
    credit: dict[int, float] = {}
    for sentence in sentences:
        cited = [n for n in sentence.numbers if n in known]
        if not cited:
            continue
        weight = math.exp(-sentence.index / (total_sentences - 1)) if total_sentences > 1 else 1.0
        each = sentence.words * weight / len(cited)
        for number in cited:
            credit[number] = credit.get(number, 0.0) + each
    total = sum(credit.values())
    if total <= 0:
        return {}
    return {number: value / total for number, value in credit.items()}


def visibility_share(
    answer: str, registry: dict[int, str], is_project: Callable[[str], bool],
) -> float:
    """The project's share of the answer's cited text, between 0 and 1."""
    shares = source_shares(parse_answer(answer), set(registry))
    return sum(share for number, share in shares.items() if is_project(registry[number]))


def cited_numbers(answer: str, registry: dict[int, str]) -> list[tuple[int, int]]:
    """(source number, sentence index) for every marker that names a known source."""
    return [
        (number, sentence.index)
        for sentence in parse_answer(answer)
        for number in sentence.numbers
        if number in registry
    ]
