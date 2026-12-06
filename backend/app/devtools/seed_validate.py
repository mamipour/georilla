"""Add a project to a demo or test database that shows Validate with its checkpoints graded.

    FIXTURE_MODE=true DATABASE_URL=postgresql+psycopg://.../georilla_demo \\
        uv run python -m backend.app.devtools.seed_validate --user demo

Validate needs weeks of daily observations around a shipped change, which no
test can wait for. This writes them with past dates: a supported Experiment that
finished 40 days ago, and answers from two engines on every one of the last 36
days. One engine starts citing the project 12 days ago; the other never changes.
No engine is asked anything, and nothing here is a measurement of a real engine.

The data is invented, so the command only runs on a database whose name ends in
_test or _demo.
"""
from __future__ import annotations

import argparse
import random
import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select

from backend.app.config import settings

PROJECT = "Validate demo"
EXPERIMENT = "Sizing guide answers the fit questions"
QUESTIONS = (
    "How do I choose the right size of trail running shoe?",
    "Should trail running shoes be a size bigger?",
    "How much toe room do I need in running shoes?",
    "Do trail shoes fit differently from road shoes?",
    "How do I measure my feet for running shoes at home?",
)
ROSE, FLAT = "chatgpt:openai-api", "claude:anthropic-api"
DAYS_BACK = 36
ROSE_FROM = 12      # days ago that the first engine starts citing the project
K = 3


def seed(username: str) -> str:
    name = settings.database_name()
    if not name.endswith(("_test", "_demo")):
        raise SystemExit(f"refusing to write invented observations to database {name!r}: its name must end in _test or _demo")

    from backend.app.db import session_scope
    from backend.app.models import Conversation, Experiment, Project, Question, Run, User, World

    rng = random.Random(5)
    today = datetime.now(UTC).date()
    with session_scope() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            raise SystemExit(f"no user named {username!r}")
        if db.scalar(select(Project.id).where(Project.owner_id == user.id, Project.name == PROJECT)):
            raise SystemExit(f"{PROJECT!r} is already there")
        project = Project(id=uuid.uuid4(), owner_id=user.id, name=PROJECT, website_url="https://fellfoot.example",
                          description="Trail running shoes, sold online.")
        db.add(project)
        db.flush()
        world = World(id=uuid.uuid4(), project_id=project.id, name="Default", is_default=True)
        db.add(world)
        questions = [
            Question(id=uuid.uuid4(), project_id=project.id, text=text, origin="manual", status="accepted", tags=[])
            for text in QUESTIONS
        ]
        db.add_all(questions)
        db.flush()

        finished = datetime.combine(today - timedelta(days=40), time(15), tzinfo=UTC)
        ids = [str(q.id) for q in questions]
        metric = {"baseline": 0.04, "treatment": 0.31, "difference": 0.27, "low": 0.11, "high": 0.44, "verdict": "supported", "reason": ""}
        db.add(Experiment(
            id=uuid.uuid4(), project_id=project.id, name=EXPERIMENT,
            hypothesis="A sizing guide that answers the fit questions directly gets cited for them.",
            status="finished", verdict="supported", baseline_world_id=world.id, treatment_world_id=world.id,
            question_ids=ids, n=5, model=settings.models[0] if settings.models else "scripted", effort="default",
            started_at=finished - timedelta(hours=1), finished_at=finished,
            result={
                "metrics": {
                    "visibility_share": metric,
                    "citation_rate": {**metric, "baseline": 0.12, "treatment": 0.72, "difference": 0.60, "low": 0.32, "high": 0.84},
                    "mention_rate": {**metric, "baseline": 0.0, "treatment": 0.04, "difference": 0.04, "low": 0.0, "high": 0.12, "verdict": "inconclusive"},
                },
                "questions": [
                    {
                        "question_id": q, "text": text, "difference": 0.27,
                        "baseline": {"runs": 5, "run_ids": [], "conversation_ids": [], "values": [], "visibility_share": 0.04, "citation_rate": 0.12, "mention_rate": 0.0},
                        "treatment": {"runs": 5, "run_ids": [], "conversation_ids": [], "values": [], "visibility_share": 0.31, "citation_rate": 0.72, "mention_rate": 0.04},
                    }
                    for q, text in zip(ids, QUESTIONS, strict=True)
                ],
                "runs": {"total": 50, "completed": 50, "active": 0, "not_completed": 0, "expected": 50},
                "checks": {"pinned_queries": 0, "treatment_runs": 25, "treatment_runs_with_rule": 25, "failed_steps": 0, "effort_ignored_runs": 0},
                "tokens": {"prompt": 0, "completion": 0}, "cost": None,
            },
        ))

        for back in range(DAYS_BACK, 0, -1):
            made = datetime.combine(today - timedelta(days=back), time(6), tzinfo=UTC)
            for question in questions:
                for target in (ROSE, FLAT):
                    for _ in range(K):
                        chance = 0.75 if target == ROSE and back <= ROSE_FROM else 0.08
                        cited = rng.random() < chance
                        conversation = Conversation(id=uuid.uuid4(), project_id=project.id, world_id=world.id, kind="system",
                                                    title=question.text[:200], model="scripted", effort="default")
                        db.add(conversation)
                        db.add(Run(
                            id=uuid.uuid4(), conversation_id=conversation.id, status="completed", mode="native",
                            engine_target=target, question_id=question.id, config={"question": question.text, "force_search": False},
                            metrics={
                                "visibility_share": round(rng.uniform(0.2, 0.6), 3) if cited else 0.0, "cited": cited,
                                "mentioned": cited and rng.random() < 0.3, "searched": True, "forced_search": False,
                                "competitor_mentioned": False, "competitor_cited": False, "seeded": True,
                            },
                            created_at=made,
                        ))
        return str(project.id)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m backend.app.devtools.seed_validate")
    parser.add_argument("--user", default="demo")
    args = parser.parse_args()
    print(f"project {seed(args.user)} created with {DAYS_BACK} days of invented observations")


if __name__ == "__main__":
    main()
