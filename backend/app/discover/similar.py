"""Recognising a question the project already has, in the same or in other words.

Two texts are the same question when they are equal once case, spacing and the
final punctuation mark are ignored, or when their embeddings are at least
``settings.discover_duplicate_similarity`` alike. Every Question of the project
counts, whatever its status: a rejected or removed one is not proposed again.

An engine's search is held to a lower bar against the one Question it was issued
for (``settings.discover_rewording_similarity``): engines mostly search for what
they were asked in fewer words, and that is not a new question.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from itertools import count

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Question
from backend.app.services import embeddings


def lock_project(db: Session, project_id) -> None:
    """Let one transaction at a time propose Questions for a project. Two observations that
    finish together would otherwise each read the same searches and propose the same candidate.
    Held until the transaction ends; taking it again in the same transaction is harmless."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"discover:{project_id}"})


def ordered_times():
    """Creation times for rows written in one transaction, a microsecond apart, so they keep
    the order they were written in (the database's now() is the same for the whole transaction)."""
    base = datetime.now(UTC)
    for step in count():
        yield base + timedelta(microseconds=step)


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip("?.!").strip().casefold()


class QuestionIndex:
    """Every Question of one project, held in memory for one pass of mining or generation."""

    def __init__(self, db: Session, project_id) -> None:
        self.questions: list[Question] = []
        self._by_text: dict[str, Question] = {}
        self._vectors: list[np.ndarray] = []
        self._by_id: dict[object, np.ndarray] = {}
        self._matrix: np.ndarray | None = None
        rows = db.scalars(select(Question).where(Question.project_id == project_id).order_by(Question.created_at, Question.id))
        for question in rows:
            if question.embedding is None:
                question.embedding = embeddings.embed(question.text)
            self.add(question)

    def add(self, question: Question) -> None:
        self.questions.append(question)
        self._by_text.setdefault(normalise(question.text), question)
        self._vectors.append(np.asarray(question.embedding, dtype=np.float32))
        self._by_id[question.id] = self._vectors[-1]
        self._matrix = None

    def rewords(self, vector: list[float], question_id) -> Question | None:
        """The Question with this id, if `vector` is a search that only puts it in other words."""
        own = self._by_id.get(question_id)
        if own is None or float(own @ np.asarray(vector, dtype=np.float32)) < settings.discover_rewording_similarity:
            return None
        return next(q for q in self.questions if q.id == question_id)

    def match(self, text: str) -> tuple[Question | None, list[float]]:
        """The Question `text` repeats, if any, and the embedding of `text`."""
        vector = embeddings.embed(text)
        same = self._by_text.get(normalise(text))
        if same is not None:
            return same, vector
        if not self._vectors:
            return None, vector
        if self._matrix is None:
            self._matrix = np.stack(self._vectors)
        scores = self._matrix @ np.asarray(vector, dtype=np.float32)
        best = int(scores.argmax())
        if float(scores[best]) >= settings.discover_duplicate_similarity:
            return self.questions[best], vector
        return None, vector


class TextIndex:
    """Short texts (Needs) compared the same way as Questions: equal once normalised, or alike enough."""

    def __init__(self) -> None:
        self._items: list[object] = []
        self._by_text: dict[str, object] = {}
        self._vectors: list[np.ndarray] = []

    def add(self, text: str, item: object) -> None:
        self._items.append(item)
        self._by_text.setdefault(normalise(text), item)
        self._vectors.append(np.asarray(embeddings.embed(text), dtype=np.float32))

    def match(self, text: str) -> object | None:
        same = self._by_text.get(normalise(text))
        if same is not None or not self._vectors:
            return same
        scores = np.stack(self._vectors) @ np.asarray(embeddings.embed(text), dtype=np.float32)
        best = int(scores.argmax())
        return self._items[best] if float(scores[best]) >= settings.discover_duplicate_similarity else None
