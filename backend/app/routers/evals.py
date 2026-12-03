"""Read-only access to evaluation results (written by eval/report.py --save-db)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.models import EvalRun
from app.schemas.eval import EvalRunOut

router = APIRouter(prefix="/eval", tags=["eval"])


@router.get("/runs", response_model=list[EvalRunOut])
def latest_runs(db: DbSession, _user: CurrentUser) -> list[EvalRun]:
    """The most recent run of each config (baseline, vector, hybrid, hybrid_rerank).

    Eval results describe the system, not any user's data, so any signed-in
    user may read them.
    """
    stmt = (
        select(EvalRun)
        .distinct(EvalRun.name)
        .order_by(EvalRun.name, EvalRun.created_at.desc())
    )
    return list(db.scalars(stmt))
