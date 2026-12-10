import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.discover import directness
from backend.app.models import Project, World
from backend.app.schemas import Deleted, ProjectIn, ProjectOut, ProjectPatch
from backend.app.services import observe, site_info
from backend.app.services.ownership import owned_project

router = APIRouter(prefix="/projects", tags=["projects"])


def _clean(values: list[str]) -> list[str]:
    """Trim, drop blanks and duplicates, keep order."""
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))


def _out(p: Project) -> ProjectOut:
    return ProjectOut(
        id=p.id, name=p.name, website_url=p.website_url,
        description=p.description, aliases=list(p.aliases or []),
        extra_domains=list(p.extra_domains or []),
        engine_targets=list(p.engine_targets or []), observe_k=p.observe_k,
        schedule_enabled=p.schedule_enabled, daily_run_cap=p.daily_run_cap,
        observe_force_search=p.observe_force_search,
        next_observation_at=p.next_observation_at,
        archived_at=p.archived_at, created_at=p.created_at,
    )


@router.get("")
def list_projects(
    user: CurrentUser, db: DB,
    include_archived: bool = Query(False),
) -> dict[str, list[ProjectOut]]:
    stmt = select(Project).where(Project.owner_id == user.id)
    if not include_archived:
        stmt = stmt.where(Project.archived_at.is_(None))
    rows = list(db.scalars(stmt.order_by(Project.created_at.desc())))
    return {"projects": [_out(p) for p in rows]}


@router.post("", status_code=201)
def create_project(body: ProjectIn, user: AuthedUser, db: DB) -> ProjectOut:
    project = Project(
        owner_id=user.id,
        name=body.name,
        website_url=body.website_url,
        # With no description given, the site's own page title stands in for one.
        description=body.description.strip() or (site_info.site_info(body.website_url).title or ""),
        aliases=_clean(body.aliases), extra_domains=_clean(body.extra_domains),
    )
    db.add(project)
    db.flush()
    # Every project gets a default World so Conversation.world_id is never null.
    db.add(World(project_id=project.id, name="Default", is_default=True))
    db.flush()
    return _out(project)


@router.get("/{project_id}")
def get_project(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ProjectOut:
    # Archived projects stay readable so the UI can show and restore them.
    return _out(owned_project(db, project_id, user, include_archived=True))


@router.get("/{project_id}/site")
def project_site(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, str | None]:
    """The title and icon of the project's website, read from its home page."""
    project = owned_project(db, project_id, user, include_archived=True)
    info = site_info.site_info(project.website_url)
    return {"title": info.title, "icon": info.icon}


@router.patch("/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectPatch, user: AuthedUser, db: DB) -> ProjectOut:
    """Edit fields, or set ``archived`` to true/false to archive/restore."""
    project = owned_project(db, project_id, user, include_archived=True)
    identity = (project.name, project.website_url, list(project.aliases or []), list(project.extra_domains or []))
    if body.name is not None:
        project.name = body.name
    if body.website_url is not None:
        project.website_url = body.website_url
    if body.description is not None:
        project.description = body.description
    if body.aliases is not None:
        project.aliases = _clean(body.aliases)
    if body.extra_domains is not None:
        project.extra_domains = _clean(body.extra_domains)
    if body.engine_targets is not None:
        project.engine_targets = observe.check_targets(body.engine_targets)
    if body.observe_k is not None:
        if not 1 <= body.observe_k <= observe.MAX_K:
            raise HTTPException(422, "k_out_of_range")
        project.observe_k = body.observe_k
    if body.daily_run_cap is not None:
        if not 0 <= body.daily_run_cap <= 5000:
            raise HTTPException(422, "daily_run_cap_out_of_range")
        project.daily_run_cap = body.daily_run_cap
    if body.observe_force_search is not None:
        project.observe_force_search = body.observe_force_search
    if body.schedule_enabled is not None:
        project.schedule_enabled = body.schedule_enabled
        if not body.schedule_enabled:
            project.next_observation_at = None
    if body.archived is not None:
        project.archived_at = datetime.now(UTC) if body.archived else None
    db.flush()
    if identity != (project.name, project.website_url, list(project.aliases or []), list(project.extra_domains or [])):
        # Who counts as "you" changed, so stored observations are measured again,
        # and so is which Questions name the brand.
        observe.remeasure_project(db, project.id)
        directness.recompute(db, project)
    return _out(project)


@router.delete("/{project_id}")
def archive_project(project_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    """Soft-delete — sets archived_at, data is preserved."""
    project = owned_project(db, project_id, user)
    project.archived_at = datetime.now(UTC)
    db.flush()
    return Deleted(id=project.id)
