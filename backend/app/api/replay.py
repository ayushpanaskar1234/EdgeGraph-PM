"""Administrator playback control; authenticated viewers can observe current replay."""

from fastapi import APIRouter, Request, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select as sa_select
from app.models.database import SessionRow

router = APIRouter(prefix="/api/replay", tags=["historical replay"])


class Selection(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


class Command(BaseModel):
    action: str
    position_ms: int | None = None
    speed: float | None = None


@router.get("/status")
def status(request: Request):
    return request.app.state.replay.status()


@router.get("/sessions")
def sessions(request: Request, q: str = Query(default="", max_length=100)):
    factory = request.app.state.database.factory
    if factory is None:
        raise HTTPException(503, "Saved session database is unavailable")
    with factory() as db:
        statement = sa_select(SessionRow).where(SessionRow.machine_id == "M01",
            SessionRow.source.in_(["SIMULATED", "LIVE_HARDWARE"]), SessionRow.status != "RUNNING")
        if q.strip():
            term = f"%{q.strip()}%"
            statement = statement.where(or_(SessionRow.session_id.like(term), SessionRow.source.like(term), SessionRow.started_at.like(term)))
        rows = db.scalars(statement.order_by(SessionRow.started_at.desc(), SessionRow.session_id.desc()).limit(100))
        return {"sessions": [{"session_id": row.session_id, "source": row.source, "started_at": row.started_at} for row in rows]}


@router.get("/sessions/{session_id}")
def detail(session_id: str, request: Request):
    return request.app.state.replay.detail(session_id)


@router.post("/select")
async def select(payload: Selection, request: Request):
    return await request.app.state.replay.select(payload.session_id)


@router.post("/command")
async def command(payload: Command, request: Request):
    return await request.app.state.replay.command(payload.action, position_ms=payload.position_ms, speed=payload.speed)
