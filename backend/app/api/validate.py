"""Validate: shipped changes, graded checkpoints, and read-only share links."""
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Header, Response

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.schemas import ShareLinkIn, ShippedChangeIn, WithdrawIn
from backend.app.services import share, validate

router = APIRouter()


@router.get("/projects/{project_id}/outcomes")
def list_outcomes(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return validate.overview(db, user, project_id)


@router.post("/projects/{project_id}/outcomes/grade")
def grade_outcomes(project_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    """Grade every checkpoint that is due. Reads stored Observations; asks no engine anything."""
    return validate.grade_now(db, user, project_id)


@router.get("/experiments/{experiment_id}/outcome")
def get_outcome(experiment_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return validate.detail(db, user, experiment_id)


@router.get("/experiments/{experiment_id}/tracking")
def get_tracking(experiment_id: uuid.UUID, user: CurrentUser, db: DB, applied_on: date | None = None) -> dict:
    """Whether the days before a date hold enough live answers to grade a change against."""
    return validate.tracking(db, user, experiment_id, applied_on)


@router.post("/experiments/{experiment_id}/shipped-changes", status_code=201)
def record_shipped_change(experiment_id: uuid.UUID, body: ShippedChangeIn, user: AuthedUser, db: DB) -> dict:
    return validate.record_change(db, user, experiment_id, body.url, body.applied_on, body.note)


@router.post("/experiments/{experiment_id}/shipped-changes/withdraw", status_code=201)
def withdraw_shipped_change(experiment_id: uuid.UUID, body: WithdrawIn, user: AuthedUser, db: DB) -> dict:
    return validate.withdraw_change(db, user, experiment_id, body.note)


@router.get("/projects/{project_id}/share-links")
def list_share_links(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    return {"links": share.list_links(db, user, project_id)}


@router.post("/projects/{project_id}/share-links", status_code=201)
def create_share_link(project_id: uuid.UUID, body: ShareLinkIn, user: AuthedUser, db: DB) -> dict:
    return share.create(db, user, project_id, body.kind, body.experiment_id, body.days)


@router.delete("/share-links/{link_id}")
def revoke_share_link(link_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    return share.revoke(db, user, link_id)


@router.get("/shared")
def open_shared(response: Response, db: DB, x_share_token: Annotated[str | None, Header()] = None) -> dict:
    """The one route that needs no account. The token comes in a header, never in the address,
    so it is not written to access logs or kept in a browser's history by this request."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "no-referrer"
    return share.open_link(db, (x_share_token or "").strip())
