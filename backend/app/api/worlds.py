"""World and all world-scoped rules: injections, overrides, page-patches, mock-pages, cache."""

import uuid

from fastapi import APIRouter

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.models import (
    ListingOverride,
    MockPage,
    PagePatch,
    QueryInjection,
    World,
    WorldSearchCache,
)
from backend.app.schemas import (
    CacheEntryIn,
    CacheEntryOut,
    ChangeOut,
    Deleted,
    GoalIn,
    GoalRemoveIn,
    ListingOverrideIn,
    ListingOverrideOut,
    ListingOverridePatch,
    MockPageIn,
    MockPageOut,
    MockPagePatch,
    PagePatchIn,
    PagePatchOut,
    PagePatchPatch,
    QueryInjectionIn,
    QueryInjectionOut,
    QueryInjectionPatch,
    WorldCopyIn,
    WorldIn,
    WorldOut,
    WorldPatch,
)
from backend.app.services import goals
from backend.app.services import worlds as svc

router = APIRouter(tags=["worlds"])


# ── Serialisers ───────────────────────────────────────────────────────────────

def _world(w: World) -> WorldOut:
    return WorldOut(
        id=w.id, project_id=w.project_id, name=w.name, is_default=w.is_default,
        archived_at=w.archived_at, created_at=w.created_at,
    )


def _injection(r: QueryInjection) -> QueryInjectionOut:
    return QueryInjectionOut(
        id=r.id, world_id=r.world_id, topic=r.topic, url=r.url,
        title=r.title, snippet=r.snippet, position=r.position,
        question_id=r.question_id, on_both_sides=r.on_both_sides,
        replaces_id=r.replaces_id, retired_at=r.retired_at, created_at=r.created_at,
    )


def _override(r: ListingOverride) -> ListingOverrideOut:
    return ListingOverrideOut(
        id=r.id, world_id=r.world_id, url=r.url, title=r.title, snippet=r.snippet,
        replaces_id=r.replaces_id, retired_at=r.retired_at, created_at=r.created_at,
    )


def _patch(r: PagePatch) -> PagePatchOut:
    return PagePatchOut(
        id=r.id, world_id=r.world_id, url=r.url, prompt=r.prompt,
        replaces_id=r.replaces_id, retired_at=r.retired_at, created_at=r.created_at,
    )


def _mock(r: MockPage) -> MockPageOut:
    return MockPageOut(
        id=r.id, world_id=r.world_id, url=r.url, title=r.title, content=r.content,
        replaces_id=r.replaces_id, retired_at=r.retired_at, created_at=r.created_at,
    )


def _cache(r: WorldSearchCache) -> CacheEntryOut:
    return CacheEntryOut(
        id=r.id, world_id=r.world_id, query=r.query,
        results=r.results, source=r.source, created_at=r.created_at,
    )


# ── Worlds ────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/worlds")
def list_worlds(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[WorldOut]]:
    return {"worlds": [_world(w) for w in svc.list_worlds(db, user, project_id)]}


@router.get("/projects/{project_id}/changes")
def list_changes(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[ChangeOut]]:
    """Every world but the default, as the change it holds. Archived ones are included, marked."""
    return {"changes": [ChangeOut(**row) for row in svc.list_changes(db, user, project_id)]}


@router.post("/projects/{project_id}/worlds", status_code=201)
def create_world(project_id: uuid.UUID, body: WorldIn, user: AuthedUser, db: DB) -> WorldOut:
    return _world(svc.create_world(db, user, project_id, body.name))


@router.post("/worlds/{world_id}/copy", status_code=201)
def copy_world(world_id: uuid.UUID, body: WorldCopyIn, user: AuthedUser, db: DB) -> WorldOut:
    """A new world with a copy of every live rule — the starting point for a treatment world."""
    return _world(svc.copy_world(db, user, world_id, body.name))


@router.get("/worlds/{world_id}")
def get_world(world_id: uuid.UUID, user: CurrentUser, db: DB) -> WorldOut:
    return _world(svc.get_world(db, user, world_id))


@router.patch("/worlds/{world_id}")
def update_world(world_id: uuid.UUID, body: WorldPatch, user: AuthedUser, db: DB) -> WorldOut:
    return _world(svc.update_world(db, user, world_id, body.model_dump(exclude_unset=True)))


@router.delete("/worlds/{world_id}")
def archive_world(world_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    """Soft-delete. 409 ``default_world`` for the project's default world, ``last_world`` for its only one."""
    return Deleted(id=svc.archive_world(db, user, world_id))


@router.get("/worlds/{world_id}/rule-activity")
def rule_activity(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Per live rule: the number of runs in which this version of the rule fired."""
    return {"rules": svc.rule_activity(db, user, world_id)}


# ── QueryInjection ────────────────────────────────────────────────────────────

@router.get("/worlds/{world_id}/injections")
def list_injections(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[QueryInjectionOut]]:
    """Return only live (non-retired) injections."""
    return {"injections": [_injection(r) for r in svc.list_injections(db, user, world_id)]}


@router.post("/worlds/{world_id}/injections", status_code=201)
def create_injection(world_id: uuid.UUID, body: QueryInjectionIn, user: AuthedUser, db: DB) -> QueryInjectionOut:
    """Insert and synchronously compute topic_embedding (~5 ms with a warm model)."""
    return _injection(svc.create_injection(
        db, user, world_id,
        topic=body.topic, url=body.url,
        title=body.title, snippet=body.snippet, position=body.position,
    ))


@router.patch("/worlds/{world_id}/injections/{injection_id}")
def update_injection(
    world_id: uuid.UUID, injection_id: uuid.UUID,
    body: QueryInjectionPatch, user: AuthedUser, db: DB,
) -> QueryInjectionOut:
    """Retire current row, insert replacement with replaces_id set."""
    return _injection(svc.update_injection(
        db, user, world_id, injection_id, body.model_dump(exclude_unset=True),
    ))


@router.delete("/worlds/{world_id}/injections/{injection_id}")
def retire_injection(world_id: uuid.UUID, injection_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    """Set retired_at. Row is preserved for audit history."""
    return Deleted(id=svc.retire_injection(db, user, world_id, injection_id))


# ── ListingOverride ───────────────────────────────────────────────────────────

@router.get("/worlds/{world_id}/overrides")
def list_overrides(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[ListingOverrideOut]]:
    return {"overrides": [_override(r) for r in svc.list_overrides(db, user, world_id)]}


@router.post("/worlds/{world_id}/overrides", status_code=201)
def create_override(world_id: uuid.UUID, body: ListingOverrideIn, user: AuthedUser, db: DB) -> ListingOverrideOut:
    return _override(svc.create_override(db, user, world_id, body.url, body.title, body.snippet))


@router.patch("/worlds/{world_id}/overrides/{override_id}")
def update_override(
    world_id: uuid.UUID, override_id: uuid.UUID,
    body: ListingOverridePatch, user: AuthedUser, db: DB,
) -> ListingOverrideOut:
    return _override(svc.update_override(
        db, user, world_id, override_id, body.model_dump(exclude_unset=True),
    ))


@router.delete("/worlds/{world_id}/overrides/{override_id}")
def retire_override(world_id: uuid.UUID, override_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.retire_override(db, user, world_id, override_id))


# ── PagePatch ─────────────────────────────────────────────────────────────────

@router.get("/worlds/{world_id}/page-patches")
def list_page_patches(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[PagePatchOut]]:
    return {"page_patches": [_patch(r) for r in svc.list_page_patches(db, user, world_id)]}


@router.post("/worlds/{world_id}/page-patches", status_code=201)
def create_page_patch(world_id: uuid.UUID, body: PagePatchIn, user: AuthedUser, db: DB) -> PagePatchOut:
    return _patch(svc.create_page_patch(db, user, world_id, body.url, body.prompt))


@router.get("/worlds/{world_id}/page-patches/{patch_id}/result")
def page_patch_result(world_id: uuid.UUID, patch_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """The latest page text this patch produced, and the text it started from when still stored."""
    return {"result": svc.page_patch_result(db, user, world_id, patch_id)}


@router.patch("/worlds/{world_id}/page-patches/{patch_id}")
def update_page_patch(
    world_id: uuid.UUID, patch_id: uuid.UUID,
    body: PagePatchPatch, user: AuthedUser, db: DB,
) -> PagePatchOut:
    return _patch(svc.update_page_patch(
        db, user, world_id, patch_id, body.model_dump(exclude_unset=True),
    ))


@router.delete("/worlds/{world_id}/page-patches/{patch_id}")
def retire_page_patch(world_id: uuid.UUID, patch_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.retire_page_patch(db, user, world_id, patch_id))


# ── MockPage ──────────────────────────────────────────────────────────────────

@router.get("/worlds/{world_id}/mock-pages")
def list_mock_pages(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[MockPageOut]]:
    return {"mock_pages": [_mock(r) for r in svc.list_mock_pages(db, user, world_id)]}


@router.post("/worlds/{world_id}/mock-pages", status_code=201)
def create_mock_page(world_id: uuid.UUID, body: MockPageIn, user: AuthedUser, db: DB) -> MockPageOut:
    return _mock(svc.create_mock_page(db, user, world_id, body.url, body.title, body.content))


@router.patch("/worlds/{world_id}/mock-pages/{page_id}")
def update_mock_page(
    world_id: uuid.UUID, page_id: uuid.UUID,
    body: MockPagePatch, user: AuthedUser, db: DB,
) -> MockPageOut:
    return _mock(svc.update_mock_page(
        db, user, world_id, page_id, body.model_dump(exclude_unset=True),
    ))


@router.delete("/worlds/{world_id}/mock-pages/{page_id}")
def retire_mock_page(world_id: uuid.UUID, page_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.retire_mock_page(db, user, world_id, page_id))


# ── WorldSearchCache ──────────────────────────────────────────────────────────

@router.get("/worlds/{world_id}/search-cache")
def list_cache(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[CacheEntryOut]]:
    return {"entries": [_cache(r) for r in svc.list_cache(db, user, world_id)]}


@router.post("/worlds/{world_id}/search-cache", status_code=201)
def seed_cache(world_id: uuid.UUID, body: CacheEntryIn, user: AuthedUser, db: DB) -> CacheEntryOut:
    """Manually seed search results for a query without hitting the search API."""
    results = [r.model_dump() for r in body.results]
    return _cache(svc.seed_cache(db, user, world_id, body.query, results))


@router.delete("/worlds/{world_id}/search-cache/{entry_id}")
def delete_cache_entry(world_id: uuid.UUID, entry_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.delete_cache_entry(db, user, world_id, entry_id))


# ── Goals: what a change does to one page, as one thing ───────────────────────

@router.get("/worlds/{world_id}/goals")
def list_goals(world_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return {"goals": goals.list_goals(db, user, world_id)}


@router.put("/worlds/{world_id}/goals")
def save_goal(world_id: uuid.UUID, body: GoalIn, user: AuthedUser, db: DB) -> dict:
    """Replace everything the change does to this page."""
    return goals.save_goal(db, user, world_id, body.model_dump())


@router.post("/worlds/{world_id}/goals/remove")
def remove_goal(world_id: uuid.UUID, body: GoalRemoveIn, user: AuthedUser, db: DB) -> dict:
    return {"removed": goals.remove_goal(db, user, world_id, body.url)}

