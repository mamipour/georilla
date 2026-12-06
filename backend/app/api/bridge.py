"""Bridge: Pathways, the Needs behind them, and opening a Pathway in Simulate."""
import uuid

from fastapi import APIRouter

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.schemas import NeedIn, PathwayPatch, PathwayRewriteIn, PathwaySimulateIn
from backend.app.services import bridge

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
    return bridge.simulate(db, user, pathway_id, body.intervention)


@router.post("/pathways/{pathway_id}/rewrites", status_code=202)
def start_rewrite(pathway_id: uuid.UUID, body: PathwayRewriteIn, user: AuthedUser, db: DB) -> dict:
    """Queue one model call that rewrites the Pathway's page. It is kept only if it passes the fidelity checks."""
    return bridge.start_rewrite(db, user, pathway_id, body.world_id)


@router.get("/projects/{project_id}/needs")
def list_needs(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return {"needs": bridge.list_needs(db, user, project_id)}


@router.post("/projects/{project_id}/needs", status_code=201)
def create_need(project_id: uuid.UUID, body: NeedIn, user: AuthedUser, db: DB) -> dict:
    return bridge.create_need(db, user, project_id, body.text, body.offering_id)
