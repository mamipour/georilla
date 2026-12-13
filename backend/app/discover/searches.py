"""The searches real engines run while answering.

A search is stored with its run and read from there: by the Question's page and by Bridge.
It is never proposed as a candidate. An engine's search is its own wording for a lookup,
not something a customer asked.
"""
from __future__ import annotations

from sqlalchemy import or_

from backend.app.models import Question


def offered():
    """Filter for Questions that review and repeat checks may see. Earlier versions made a
    candidate out of every search; those rows are kept, and left out unless a person accepted one."""
    return or_(Question.origin != "mined", Question.status == "accepted")
