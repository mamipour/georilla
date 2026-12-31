"""Observe: engine targets, competitors, observation batches and their results."""

import uuid

from fastapi import APIRouter, HTTPException, Query

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.models import Competitor
from backend.app.schemas import (
    CompetitorIn,
    CompetitorOut,
    CompetitorPatch,
    Deleted,
    ObserveIn,
    PageListingIn,
    SiteCompetitorsIn,
    SiteLabelIn,
    SiteSortIn,
)
from backend.app.services import goals, overview, sites
from backend.app.services import observe as svc

router = APIRouter(tags=["observe"])


def _competitor(c: Competitor) -> CompetitorOut:
    return CompetitorOut(
        id=c.id, project_id=c.project_id, name=c.name, aliases=list(c.aliases or []),
        domains=list(c.domains or []), created_at=c.created_at,
    )


@router.get("/engine-targets")
def engine_targets(user: CurrentUser) -> dict:
    """Every engine GeoRilla can observe, whether it is configured, and what its responses expose."""
    return {"targets": svc.list_targets()}


@router.get("/projects/{project_id}/competitors")
def list_competitors(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[CompetitorOut]]:
    return {"competitors": [_competitor(c) for c in svc.list_competitors(db, user, project_id)]}


@router.post("/projects/{project_id}/competitors", status_code=201)
def create_competitor(project_id: uuid.UUID, body: CompetitorIn, user: AuthedUser, db: DB) -> CompetitorOut:
    return _competitor(svc.create_competitor(db, user, project_id, body.name, body.aliases, body.domains))


@router.patch("/competitors/{competitor_id}")
def update_competitor(competitor_id: uuid.UUID, body: CompetitorPatch, user: AuthedUser, db: DB) -> CompetitorOut:
    return _competitor(svc.update_competitor(db, user, competitor_id, body.model_dump(exclude_unset=True)))


@router.delete("/competitors/{competitor_id}")
def archive_competitor(competitor_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.archive_competitor(db, user, competitor_id))


@router.post("/questions/{question_id}/observe", status_code=202)
def observe_question(question_id: uuid.UUID, body: ObserveIn, user: AuthedUser, db: DB) -> dict:
    """Queue k runs of one Question on each engine target. 409 when the daily cap would be passed."""
    return svc.observe_question(db, user, question_id, body.targets, body.k)


@router.post("/projects/{project_id}/observe", status_code=202)
def observe_project(project_id: uuid.UUID, body: ObserveIn, user: AuthedUser, db: DB) -> dict:
    """Queue k runs of every accepted Question on each engine target."""
    return svc.observe_project(db, user, project_id, body.targets, body.k)


@router.get("/projects/{project_id}/question-stats")
def question_stats(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Per Question: mention rate, citation rate, visibility share and openness, overall and per target."""
    return {"stats": svc.question_stats(db, user, project_id)}


@router.get("/questions/{question_id}/observations")
def question_observations(question_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Per engine target: rates, the engine's queries, its sources, its runs and the calibration overlap."""
    return svc.question_observations(db, user, question_id)


@router.get("/projects/{project_id}/sources")
def project_sources(
    project_id: uuid.UUID, user: CurrentUser, db: DB,
    days: int | None = Query(None, description="Only runs from the last 7, 30 or 90 days; omit for all"),
) -> dict:
    """Domains and pages real engines retrieved or cited, with owner class and the Questions behind each."""
    if days is not None and days not in overview.RANGES:
        raise HTTPException(422, "days_out_of_range")
    return overview.project_sources(db, user, project_id, days)


@router.get("/projects/{project_id}/change-suggestions")
def change_suggestions(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """The pages a change could be about: those real engines cited, and the project's own."""
    return overview.change_suggestions(db, user, project_id)


@router.post("/projects/{project_id}/page-listing")
def page_listing(project_id: uuid.UUID, body: PageListingIn, user: CurrentUser, db: DB) -> dict:
    """How a page is listed in search results today. Reads the page when the simulated search
    has not listed it; writes nothing and calls no model."""
    return goals.listing_today(db, user, project_id, body.url, body.question_ids)


@router.get("/projects/{project_id}/sites")
def site_labels(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """How many third-party sites nothing has sorted yet, and what sorting them would take."""
    return sites.status(db, user, project_id)


@router.post("/projects/{project_id}/sites/sort", status_code=202)
def sort_sites(project_id: uuid.UUID, user: AuthedUser, db: DB, body: SiteSortIn | None = None) -> dict:
    """Queue the model calls that sort the unsorted sites, or with `recheck` the ones sorted
    before home pages were read. Labels a person set are kept."""
    return sites.start(db, user, project_id, recheck=bool(body and body.recheck))


@router.post("/projects/{project_id}/sites/competitors")
def sites_to_competitors(project_id: uuid.UUID, body: SiteCompetitorsIn, user: AuthedUser, db: DB) -> dict:
    """Make the given sites a Competitor's own, and measure the stored answers again."""
    return sites.add_to_competitors(db, user, project_id, body.hosts)


@router.put("/projects/{project_id}/sites/label")
def label_site(project_id: uuid.UUID, body: SiteLabelIn, user: AuthedUser, db: DB) -> dict:
    return sites.set_label(db, user, project_id, body.host, body.reach)


@router.get("/projects/{project_id}/home")
def project_home(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Counts for each stage of the loop, today's runs against the limit, and what is waiting."""
    return overview.project_home(db, user, project_id)


@router.get("/experiments/{experiment_id}/calibration")
def experiment_calibration(experiment_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """How far the experiment's simulated baseline cites the same domains as real engines."""
    return overview.experiment_calibration(db, user, experiment_id)


@router.get("/runs/{run_id}/observation")
def run_observation(
    run_id: uuid.UUID, user: CurrentUser, db: DB,
    raw: int = Query(0, description="Include the provider's response as stored when non-zero"),
) -> dict:
    """One observation's searches, mentions and sources, and on request its raw provider response."""
    return overview.run_observation(db, user, run_id, with_raw=bool(raw))
