"""Discover: Offerings, candidate Questions and their review, and generation jobs."""

import uuid

from fastapi import APIRouter, Query

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.models import Offering
from backend.app.schemas import (
    Deleted,
    DiscoverStartIn,
    OfferingIn,
    OfferingOut,
    OfferingPatch,
    QuestionOut,
    ReviewIn,
)
from backend.app.services import discover as svc

router = APIRouter(tags=["discover"])


def _offering(o: Offering) -> OfferingOut:
    return OfferingOut(
        id=o.id, project_id=o.project_id, name=o.name, summary=o.summary, terms=list(o.terms or []),
        page_urls=list(o.page_urls or []), origin=o.origin, created_at=o.created_at,
    )


@router.get("/projects/{project_id}/offerings")
def list_offerings(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[OfferingOut]]:
    return {"offerings": [_offering(o) for o in svc.list_offerings(db, user, project_id)]}


@router.post("/projects/{project_id}/offerings", status_code=201)
def create_offering(project_id: uuid.UUID, body: OfferingIn, user: AuthedUser, db: DB) -> OfferingOut:
    return _offering(svc.create_offering(db, user, project_id, body.model_dump()))


@router.patch("/offerings/{offering_id}")
def update_offering(offering_id: uuid.UUID, body: OfferingPatch, user: AuthedUser, db: DB) -> OfferingOut:
    return _offering(svc.update_offering(db, user, offering_id, body.model_dump(exclude_unset=True)))


@router.delete("/offerings/{offering_id}")
def archive_offering(offering_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.archive_offering(db, user, offering_id))


@router.get("/projects/{project_id}/discover")
def discover_overview(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Counts, the number of model calls each kind of generation would make, and the last job."""
    return svc.overview(db, user, project_id)


@router.post("/projects/{project_id}/discover/jobs", status_code=202)
def start_discover_job(project_id: uuid.UUID, body: DiscoverStartIn, user: AuthedUser, db: DB) -> dict:
    """Queue a generation job: "discover_offerings" reads the site and suggests Offerings;
    "discover_questions" writes candidate Questions from the site and from each Offering's needs."""
    return svc.start(db, user, project_id, body.kind)


@router.post("/projects/{project_id}/discover/mine")
def mine_searches(project_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    """Turn stored engine searches into candidates. No model call; safe to repeat."""
    return svc.mine(db, user, project_id)


@router.get("/projects/{project_id}/candidates")
def list_candidates(
    project_id: uuid.UUID, user: CurrentUser, db: DB,
    status: str = Query("candidate"),
) -> dict[str, list[QuestionOut]]:
    return {"candidates": [QuestionOut(**row) for row in svc.list_candidates(db, user, project_id, status)]}


@router.post("/projects/{project_id}/candidates/review")
def review_candidates(project_id: uuid.UUID, body: ReviewIn, user: AuthedUser, db: DB) -> dict:
    return svc.review(db, user, project_id, body.question_ids, body.decision)
