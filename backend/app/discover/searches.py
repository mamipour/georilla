"""The searches real engines run while answering.

A search is stored with its run and read from there: by the Question's page, where a person
can add one as a Question, and by Bridge. It is never proposed as a candidate on its own.
An engine's search is its own wording for a lookup, not something a customer asked.
"""
from __future__ import annotations

import re

from sqlalchemy import or_

from backend.app.models import Question

MAX_QUERY_LENGTH = 300      # longer than any search an engine issues; guards the Question list

# What an engine adds to steer its search rather than to say what it looks for: "site:example.com"
# and its kin, and the quotes around an exact phrase. A candidate is proposed without them, so the
# same words searched with and without an operator are one candidate.
_OPERATOR = re.compile(
    r"(?<!\S)-?(?:site|intitle|allintitle|inurl|allinurl|intext|filetype|related|cache|before|after):\S*", re.IGNORECASE,
)
_QUOTES = str.maketrans("", "", '"\u201c\u201d')


def searched_for(query: str) -> str:
    """The words of a search, without the operators and quotes an engine put around them."""
    return " ".join(_OPERATOR.sub(" ", query).translate(_QUOTES).split())[:MAX_QUERY_LENGTH].strip()


def offered():
    """Filter for Questions that review and repeat checks may see. Earlier versions made a
    candidate out of every search; those rows are kept, and left out unless a person accepted one."""
    return or_(Question.origin != "mined", Question.status == "accepted")
