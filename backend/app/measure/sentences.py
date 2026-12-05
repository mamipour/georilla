"""Rule-based sentence splitter.

The visibility share weights a citation by the position of its sentence, so the
split must be deterministic and versioned: SPLITTER_VERSION is stored with every
run, and a change to the rules below must bump it.
"""
from __future__ import annotations

import re

SPLITTER_VERSION = "2"     # 2: a piece made only of markers joins the sentence before it

_ABBREVIATIONS = frozenset({
    "e.g", "i.e", "etc", "vs", "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st",
    "inc", "ltd", "co", "corp", "no", "fig", "approx", "est", "u.s", "u.k",
})

# Sentence-ending punctuation, optional closing quotes or brackets, optional
# citation markers that belong to the sentence just ended, then whitespace.
_BOUNDARY = re.compile(r"""[.!?]+["')\]”’]*(?:\s*\[\d+(?:\s*,\s*\d+)*\])*\s+""")
_TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
_ONLY_MARKERS = re.compile(r"^(?:\[\d+(?:\s*,\s*\d+)*\]\s*)+$")
_LAST_TOKEN = re.compile(r"(\S+?)[.!?]+[\"')\]”’]*(?:\s*\[\d+(?:\s*,\s*\d+)*\])*\s+$")


def split_sentences(text: str) -> list[str]:
    """Split an answer into sentences. Every non-empty line is its own block,
    so headings, list items and table rows never merge with their neighbours."""
    sentences: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or _TABLE_RULE.match(line):
            continue
        sentences.extend(_split_block(line))
    return sentences


def _split_block(block: str) -> list[str]:
    out: list[str] = []
    start = 0
    for match in _BOUNDARY.finditer(block):
        end = match.end()
        if end >= len(block):
            break
        if not _is_boundary(block[start:end], block[end]):
            continue
        piece = block[start:end].strip()
        if piece:
            out.append(piece)
        start = end
    tail = block[start:].strip()
    if tail:
        out.append(tail)
    # Markers written after the final full stop ("... choose. [2]") cite the
    # sentence they follow; they are not a sentence of their own.
    merged: list[str] = []
    for piece in out:
        if merged and _ONLY_MARKERS.match(piece):
            merged[-1] = f"{merged[-1]} {piece}"
        else:
            merged.append(piece)
    return merged


def _is_boundary(before: str, next_char: str) -> bool:
    if next_char.islower():
        return False
    token = _LAST_TOKEN.search(before)
    if token is None:
        return True
    word = token.group(1).lower().lstrip("(\"'[")
    if word in _ABBREVIATIONS:
        return False
    # A single capital letter followed by a full stop is an initial ("J. Smith").
    if len(word) == 1 and word.isalpha() and before.rstrip().endswith("."):
        return False
    return True
