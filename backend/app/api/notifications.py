"""Current notifications and WebSocket delivery; saved history stays separate."""

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.history import database_session
from app.models.database import NotificationRow

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/live")
def live(request: Request, after: str | None = None) -> dict:
    service = request.app.state.live_alerts
    service.reconcile()
    return {"events": service.since(after), "cursor": service.head_id()}


@router.get("/history")
def history(session: Session = Depends(database_session),
            event_type: str | None = None, category: Literal["TEMPERATURE", "VIBRATION", "SENSOR", "GRAPH"] | None = None,
            severity: str | None = None,
            source: str | None = None, status: Literal["ACTIVE", "RESOLVED", "INTERRUPTED"] | None = None,
            limit: int = Query(100, ge=1, le=300), offset: int = Query(0, ge=0)) -> dict:
    query = select(NotificationRow)
    if event_type:
        query = query.where(NotificationRow.event_type == event_type)
    if category:
        query = query.where(NotificationRow.event_type.like(f"{category}_%"))
    if severity:
        query = query.where(NotificationRow.severity == severity)
    if source:
        query = query.where(NotificationRow.source == source)
    if status:
        query = query.where(NotificationRow.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(NotificationRow.occurred_at.desc(), NotificationRow.event_id.desc()).offset(offset).limit(limit))
    return {"total": total, "events": [{**row.payload, "historical": True} for row in rows]}


@router.websocket("/ws")
async def stream(websocket: WebSocket):
    await websocket.accept()
    service = websocket.app.state.live_alerts
    service.reconcile()
    after = websocket.query_params.get("after")
    if not after or not service.cursor_known(after):
        after = service.head_id()
    try:
        while True:
            service.reconcile()
            events = service.since(after)
            for event in events:
                await websocket.send_json(event)
                after = event["event_id"]
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, RuntimeError):
        return
