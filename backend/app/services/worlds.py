"""World and world-scoped rule CRUD.

Rule lifecycle (QueryInjection, ListingOverride, PagePatch, MockPage):
  create  → insert row with retired_at=NULL
  update  → retire old row (set retired_at), insert new row with replaces_id
  delete  → retire row (set retired_at), never hard-delete
A rule is *live* when retired_at IS NULL.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    ListingOverride,
    MockPage,
    PagePatch,
    PagePatchOutput,
    QueryInjection,
    Snapshot,
    World,
    WorldEffect,
    WorldSearchCache,
)
from backend.app.services import embeddings as emb
from backend.app.services.ownership import owned_project, owned_world

# ── Worlds ────────────────────────────────────────────────────────────────────

def list_worlds(db: Session, user, project_id: uuid.UUID) -> list[World]:
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(World)
        .where(World.project_id == project_id, World.archived_at.is_(None))
        .order_by(World.created_at)
    ))


def create_world(db: Session, user, project_id: uuid.UUID, name: str) -> World:
    owned_project(db, project_id, user)
    name = " ".join(name.split())
    if not name:
        count = db.scalar(select(func.count(World.id)).where(World.project_id == project_id)) or 0
        name = f"World {count + 1}"
    world = World(project_id=project_id, name=name[:200])
    db.add(world)
    db.flush()
    return world


def copy_world(db: Session, user, world_id: uuid.UUID, name: str) -> World:
    """A new world holding a copy of every live rule of an existing one — the
    starting point for a treatment world."""
    source = owned_world(db, world_id, user)
    copy = create_world(db, user, source.project_id, name or f"{source.name} (treatment)")
    for rule in list_injections(db, user, source.id):
        db.add(QueryInjection(
            world_id=copy.id, topic=rule.topic, topic_embedding=rule.topic_embedding, url=rule.url,
            title=rule.title, snippet=rule.snippet, position=rule.position,
        ))
    for rule in list_overrides(db, user, source.id):
        db.add(ListingOverride(world_id=copy.id, url=rule.url, title=rule.title, snippet=rule.snippet))
    for rule in list_page_patches(db, user, source.id):
        db.add(PagePatch(world_id=copy.id, url=rule.url, prompt=rule.prompt))
    for rule in list_mock_pages(db, user, source.id):
        db.add(MockPage(world_id=copy.id, url=rule.url, title=rule.title, content=rule.content))
    for entry in list_cache(db, user, source.id):
        db.add(WorldSearchCache(world_id=copy.id, query=entry.query, results=entry.results, source=entry.source))
    db.flush()
    return copy


def get_world(db: Session, user, world_id: uuid.UUID) -> World:
    return owned_world(db, world_id, user)


def update_world(db: Session, user, world_id: uuid.UUID, patch: dict) -> World:
    world = owned_world(db, world_id, user)
    if patch.get("name") is not None:
        world.name = patch["name"]
    db.flush()
    return world


def archive_world(db: Session, user, world_id: uuid.UUID) -> uuid.UUID:
    """Soft-delete. Refuses to archive the project's last live world, since every
    conversation needs one."""
    world = owned_world(db, world_id, user)
    if world.is_default:
        raise HTTPException(409, "default_world")
    live_count = db.scalar(
        select(func.count(World.id)).where(
            World.project_id == world.project_id, World.archived_at.is_(None),
        )
    ) or 0
    if live_count <= 1:
        raise HTTPException(409, "last_world")
    world.archived_at = datetime.now(UTC)
    db.flush()
    return world.id


# ── QueryInjection ────────────────────────────────────────────────────────────

def list_injections(db: Session, user, world_id: uuid.UUID) -> list[QueryInjection]:
    owned_world(db, world_id, user)
    return list(db.scalars(
        select(QueryInjection)
        .where(QueryInjection.world_id == world_id, QueryInjection.retired_at.is_(None))
        .order_by(QueryInjection.created_at)
    ))


def create_injection(
    db: Session, user, world_id: uuid.UUID,
    topic: str, url: str, title: str, snippet: str, position: int,
) -> QueryInjection:
    owned_world(db, world_id, user)
    row = QueryInjection(
        world_id=world_id,
        topic=topic,
        topic_embedding=emb.embed(topic),
        url=url, title=title, snippet=snippet, position=position,
    )
    db.add(row)
    db.flush()
    return row


def update_injection(
    db: Session, user, world_id: uuid.UUID, injection_id: uuid.UUID, patch: dict,
) -> QueryInjection:
    old = _owned_live_rule(db, QueryInjection, injection_id, world_id, user)
    new_topic = patch.get("topic", old.topic)
    new_embedding = emb.embed(new_topic) if "topic" in patch else old.topic_embedding
    _retire(db, old)
    new = QueryInjection(
        world_id=world_id,
        topic=new_topic,
        topic_embedding=new_embedding,
        url=patch.get("url", old.url),
        title=patch.get("title", old.title),
        snippet=patch.get("snippet", old.snippet),
        position=patch.get("position", old.position),
        replaces_id=old.id,
    )
    db.add(new)
    db.flush()
    return new


def retire_injection(db: Session, user, world_id: uuid.UUID, injection_id: uuid.UUID) -> uuid.UUID:
    row = _owned_live_rule(db, QueryInjection, injection_id, world_id, user)
    _retire(db, row)
    return row.id


# ── ListingOverride ───────────────────────────────────────────────────────────

def list_overrides(db: Session, user, world_id: uuid.UUID) -> list[ListingOverride]:
    owned_world(db, world_id, user)
    return list(db.scalars(
        select(ListingOverride)
        .where(ListingOverride.world_id == world_id, ListingOverride.retired_at.is_(None))
        .order_by(ListingOverride.created_at)
    ))


def create_override(
    db: Session, user, world_id: uuid.UUID, url: str, title: str, snippet: str,
) -> ListingOverride:
    owned_world(db, world_id, user)
    row = ListingOverride(world_id=world_id, url=url, title=title, snippet=snippet)
    db.add(row)
    db.flush()
    return row


def update_override(
    db: Session, user, world_id: uuid.UUID, override_id: uuid.UUID, patch: dict,
) -> ListingOverride:
    old = _owned_live_rule(db, ListingOverride, override_id, world_id, user)
    _retire(db, old)
    new = ListingOverride(
        world_id=world_id,
        url=old.url,
        title=patch.get("title", old.title),
        snippet=patch.get("snippet", old.snippet),
        replaces_id=old.id,
    )
    db.add(new)
    db.flush()
    return new


def retire_override(db: Session, user, world_id: uuid.UUID, override_id: uuid.UUID) -> uuid.UUID:
    row = _owned_live_rule(db, ListingOverride, override_id, world_id, user)
    _retire(db, row)
    return row.id


# ── PagePatch ─────────────────────────────────────────────────────────────────

def list_page_patches(db: Session, user, world_id: uuid.UUID) -> list[PagePatch]:
    owned_world(db, world_id, user)
    return list(db.scalars(
        select(PagePatch)
        .where(PagePatch.world_id == world_id, PagePatch.retired_at.is_(None))
        .order_by(PagePatch.created_at)
    ))


def create_page_patch(db: Session, user, world_id: uuid.UUID, url: str, prompt: str) -> PagePatch:
    owned_world(db, world_id, user)
    row = PagePatch(world_id=world_id, url=url, prompt=prompt)
    db.add(row)
    db.flush()
    return row


def update_page_patch(
    db: Session, user, world_id: uuid.UUID, patch_id: uuid.UUID, patch: dict,
) -> PagePatch:
    old = _owned_live_rule(db, PagePatch, patch_id, world_id, user)
    _retire(db, old)
    new = PagePatch(
        world_id=world_id,
        url=old.url,
        prompt=patch.get("prompt", old.prompt),
        replaces_id=old.id,
    )
    db.add(new)
    db.flush()
    return new


def retire_page_patch(db: Session, user, world_id: uuid.UUID, patch_id: uuid.UUID) -> uuid.UUID:
    row = _owned_live_rule(db, PagePatch, patch_id, world_id, user)
    _retire(db, row)
    return row.id


# ── MockPage ──────────────────────────────────────────────────────────────────

def list_mock_pages(db: Session, user, world_id: uuid.UUID) -> list[MockPage]:
    owned_world(db, world_id, user)
    return list(db.scalars(
        select(MockPage)
        .where(MockPage.world_id == world_id, MockPage.retired_at.is_(None))
        .order_by(MockPage.created_at)
    ))


def create_mock_page(
    db: Session, user, world_id: uuid.UUID, url: str, title: str, content: str,
) -> MockPage:
    owned_world(db, world_id, user)
    row = MockPage(world_id=world_id, url=url, title=title, content=content)
    db.add(row)
    db.flush()
    return row


def update_mock_page(
    db: Session, user, world_id: uuid.UUID, page_id: uuid.UUID, patch: dict,
) -> MockPage:
    old = _owned_live_rule(db, MockPage, page_id, world_id, user)
    _retire(db, old)
    new = MockPage(
        world_id=world_id,
        url=old.url,
        title=patch.get("title", old.title),
        content=patch.get("content", old.content),
        replaces_id=old.id,
    )
    db.add(new)
    db.flush()
    return new


def retire_mock_page(db: Session, user, world_id: uuid.UUID, page_id: uuid.UUID) -> uuid.UUID:
    row = _owned_live_rule(db, MockPage, page_id, world_id, user)
    _retire(db, row)
    return row.id


# ── WorldSearchCache ──────────────────────────────────────────────────────────

def list_cache(db: Session, user, world_id: uuid.UUID) -> list[WorldSearchCache]:
    owned_world(db, world_id, user)
    return list(db.scalars(
        select(WorldSearchCache)
        .where(WorldSearchCache.world_id == world_id)
        .order_by(WorldSearchCache.created_at)
    ))


def seed_cache(
    db: Session, user, world_id: uuid.UUID, query: str, results: list[dict],
) -> WorldSearchCache:
    owned_world(db, world_id, user)
    row = WorldSearchCache(world_id=world_id, query=query, results=results, source="manual")
    db.add(row)
    db.flush()
    return row


def delete_cache_entry(
    db: Session, user, world_id: uuid.UUID, entry_id: uuid.UUID,
) -> uuid.UUID:
    owned_world(db, world_id, user)
    row = db.get(WorldSearchCache, entry_id)
    if row is None or row.world_id != world_id:
        raise HTTPException(404, "not_found")
    db.delete(row)
    db.flush()
    return entry_id


# ── What the rules did ─────────────────────────────────────────────────────────

def rule_activity(db: Session, user, world_id: uuid.UUID) -> dict[str, dict]:
    """For each live rule of the world: in how many runs this version fired, and when last.

    Editing a rule creates a new version, so a rule that was just edited starts at zero.
    """
    owned_world(db, world_id, user)
    live: list[uuid.UUID] = []
    for model in (QueryInjection, ListingOverride, PagePatch, MockPage):
        live += list(db.scalars(select(model.id).where(model.world_id == world_id, model.retired_at.is_(None))))
    if not live:
        return {}
    rows = db.execute(
        select(
            WorldEffect.rule_id,
            func.count(func.distinct(WorldEffect.run_id)),
            func.max(WorldEffect.created_at),
        ).where(WorldEffect.rule_id.in_(live)).group_by(WorldEffect.rule_id)
    ).all()
    return {str(rule_id): {"runs": runs, "last_fired_at": last} for rule_id, runs, last in rows}


def page_patch_result(db: Session, user, world_id: uuid.UUID, patch_id: uuid.UUID) -> dict | None:
    """The latest text this patch produced, with the page text it was applied to
    when that is still stored. None when no run has opened the page yet."""
    patch = _owned_live_rule(db, PagePatch, patch_id, world_id, user)
    output = db.scalar(
        select(PagePatchOutput).where(PagePatchOutput.patch_id == patch.id)
        .order_by(PagePatchOutput.created_at.desc())
    )
    if output is None:
        return None
    # The source is matched by content, never by URL: a later fetch may have replaced the page.
    world = db.get(World, world_id)
    before = db.scalar(
        select(Snapshot.text).where(
            Snapshot.project_id == world.project_id, Snapshot.content_hash == output.content_hash,
        ).limit(1)
    )
    return {"after": output.text, "before": before, "created_at": output.created_at}


# ── Internals ─────────────────────────────────────────────────────────────────

def _owned_live_rule(db: Session, cls, row_id: uuid.UUID, world_id: uuid.UUID, user) -> object:
    """Load a live (not retired) rule row, verifying world ownership."""
    row = db.get(cls, row_id)
    if row is None or row.world_id != world_id or row.retired_at is not None:
        raise HTTPException(404, "not_found")
    owned_world(db, world_id, user)
    return row


def _retire(db: Session, row) -> None:
    row.retired_at = datetime.now(UTC)
    db.flush()
