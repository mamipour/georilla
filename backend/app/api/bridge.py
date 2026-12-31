"""Bridge: Pathways, the Needs behind them, and opening a Pathway in Simulate."""
import uuid

from fastapi import APIRouter

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.schemas import (
    NeedAcceptIn,
    NeedClosestIn,
    NeedIn,
    PathwayPatch,
    PathwayRewriteIn,
    PathwaySimulateIn,
)
from backend.app.services import bridge, needs
from backend.app.services.ownership import owned_project

router = APIRouter()


@router.get("/projects/{project_id}/pathways")
def list_pathways(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return bridge.overview(db, user, project_id)


@router.post("/projects/{project_id}/pathways/rebuild")
def rebuild_pathways(project_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    return bridge.rebuild(db, user, project_id)


@router.get("/pathways/{pathway_id}")
def get_pathway(pathway_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return bridge.get_pathway(db, user, pathway_id)


@router.patch("/pathways/{pathway_id}")
def update_pathway(pathway_id: uuid.UUID, body: PathwayPatch, user: AuthedUser, db: DB) -> dict:
    return bridge.set_status(db, user, pathway_id, body.status)


@router.post("/pathways/{pathway_id}/simulate", status_code=201)
def simulate_pathway(pathway_id: uuid.UUID, body: PathwaySimulateIn, user: AuthedUser, db: DB) -> dict:
    return bridge.simulate(db, user, pathway_id, body.intervention, body.url)


@router.post("/pathways/{pathway_id}/rewrites", status_code=202)
def start_rewrite(pathway_id: uuid.UUID, body: PathwayRewriteIn, user: AuthedUser, db: DB) -> dict:
    """Queue one model call that rewrites the Pathway's page. It is kept only if it passes the fidelity checks."""
    return bridge.start_rewrite(db, user, pathway_id, body.world_id)


@router.get("/projects/{project_id}/needs")
def list_needs(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return {"needs": bridge.list_needs(db, user, project_id)}


@router.post("/projects/{project_id}/needs/suggest", status_code=202)
def suggest_needs(project_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    """Queue the model calls that propose a Need for each Question that has none. Nothing is
    assigned: a proposal waits for a person to accept it."""
    return needs.start(db, user, project_id)


@router.get("/projects/{project_id}/needs/suggest")
def need_suggestions(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return needs.status(db, owned_project(db, project_id, user).id)


@router.post("/projects/{project_id}/needs/accept")
def accept_needs(project_id: uuid.UUID, body: NeedAcceptIn, user: AuthedUser, db: DB) -> dict:
    """Accept the Needs proposed for accepted Questions: the ones named, or all of them."""
    return needs.accept(db, user, project_id, body.question_ids)


@router.post("/projects/{project_id}/needs/closest")
def closest_needs(project_id: uuid.UUID, body: NeedClosestIn, user: CurrentUser, db: DB) -> dict:
    """The Needs nearest in meaning to a question being typed. No model is called."""
    return {"need_ids": needs.closest_for_text(db, user, project_id, body.text)}


@router.post("/projects/{project_id}/needs", status_code=201)
def create_need(project_id: uuid.UUID, body: NeedIn, user: AuthedUser, db: DB) -> dict:
    return bridge.create_need(db, user, project_id, body.text, body.offering_id)
