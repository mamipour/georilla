"""Lazy-loaded sentence-transformer embedding computation.

The model is loaded on the first call and reused for the lifetime of the
process.  Using a local model (all-MiniLM-L6-v2) keeps embeddings
deterministic and offline — no API key required.

Download the model once with:
    python -c "from sentence_transformers import SentenceTransformer; \\
               SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
or point EMBEDDING_MODEL_DIR at a local path.
"""
from __future__ import annotations

import logging

from fastapi import HTTPException

_model = None


def _load():
    global _model
    if _model is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise HTTPException(503, "sentence_transformers not installed") from exc

    from backend.app.config import settings
    try:
        # Prefer the pre-downloaded local directory
        _model = SentenceTransformer(settings.embedding_model_dir, local_files_only=True)
    except Exception:
        # Fall back to downloading from HuggingFace Hub
        _model = SentenceTransformer(settings.embedding_model)
    return _model


def warm() -> bool:
    """Load the model ahead of the first request. Returns False (and logs) on failure
    instead of raising, so a missing model never blocks app startup."""
    from backend.app.config import settings

    if settings.fixture_mode:
        return True
    try:
        _load()
        return True
    except Exception as exc:  # noqa: BLE001 — startup must not fail on this
        logging.getLogger(__name__).warning("embedding model not loaded: %s", exc)
        return False


def embed(text: str) -> list[float]:
    """Return a 384-dimensional L2-normalised float list for `text`.

    Loads the model on first call (~500 ms).  Subsequent calls are fast (~5 ms).
    Raises HTTP 503 when sentence-transformers is unavailable.
    """
    from backend.app.config import settings

    if settings.fixture_mode:
        from backend.app.adapters import fixture

        return fixture.embed(text)
    model = _load()
    # No progress bar: it would be written to the log stream once per text.
    return model.encode(text, normalize_embeddings=True, show_progress_bar=False).tolist()
