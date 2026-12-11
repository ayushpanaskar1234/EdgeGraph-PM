"""Read-only bounded SQLite history endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.database import EventRow, FeatureRow, ImpactRow, InferenceRow, ReadingRow, SessionRow
from app.schemas.history import (AlertDetail, AlertPage, DatabaseStatus, FeaturePage, ImpactHistory,
                                 InferencePage, ReadingPage, SessionDetail, SessionPage, SessionSummary, StoredImpact)
from app.schemas.machine_learning import AnomalyEvent, AnomalyResult
from app.schemas.processing import FeatureWindow
from app.schemas.sensor import DataSource, TemperatureRecord, VibrationRecord

router = APIRouter(prefix="/api", tags=["persistent history"])
PageLimit = Annotated[int, Query(ge=1, le=500)]
PageOffset = Annotated[int, Query(ge=0, le=10000000)]


def database_session(request: Request):
    factory = request.app.state.database.factory
    if factory is None:
        raise HTTPException(status_code=503, detail="Database history unavailable")
    try:
        with factory() as session:
            yield session
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database query failed") from None


def require_session(session: Session, session_id: str) -> SessionRow:
    row = session.get(SessionRow, session_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown session ID")
    return row


def require_event(session: Session, event_id: str) -> EventRow:
    row = session.get(EventRow, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown event ID")
    return row


def summary(row: SessionRow) -> SessionSummary:
    return SessionSummary(session_id=row.session_id, machine_id=row.machine_id, source=row.source,
        started_at=row.started_at, ended_at=row.ended_at, status=row.status,
        initial_scenario=row.initial_scenario, termination_reason=row.termination_reason)


@router.get("/database/status", response_model=DatabaseStatus)
def status(request: Request) -> DatabaseStatus:
    return DatabaseStatus(**request.app.state.database.status())


@router.get("/history/sessions", response_model=SessionPage)
def sessions(session: Session = Depends(database_session), machine_id: str | None = None,
             source: DataSource | None = None, status: Literal["RUNNING", "STOPPED", "INTERRUPTED", "ERROR"] | None = None,
             limit: PageLimit = 100, offset: PageOffset = 0) -> SessionPage:
    query = select(SessionRow)
    if machine_id:
        query = query.where(SessionRow.machine_id == machine_id)
    if source:
        query = query.where(SessionRow.source == source.value)
    if status:
        query = query.where(SessionRow.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(SessionRow.started_at.desc(), SessionRow.session_id.desc()).offset(offset).limit(limit))
    return SessionPage(limit=limit, offset=offset, total=total, sessions=[summary(row) for row in rows])


@router.get("/history/sessions/{session_id}", response_model=SessionDetail)
def session_detail(session_id: str, session: Session = Depends(database_session)) -> SessionDetail:
    row = require_session(session, session_id)
    def count(model, *conditions):
        return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
    return SessionDetail(**summary(row).model_dump(),
        vibration_count=count(ReadingRow, ReadingRow.session_id == session_id, ReadingRow.record_type == "vibration"),
        temperature_count=count(ReadingRow, ReadingRow.session_id == session_id, ReadingRow.record_type == "temperature"),
        feature_count=count(FeatureRow, FeatureRow.session_id == session_id),
        inference_count=count(InferenceRow, InferenceRow.session_id == session_id),
        event_count=count(EventRow, EventRow.session_id == session_id))


@router.get("/history/sessions/{session_id}/readings", response_model=ReadingPage)
def readings(session_id: str, record_type: Literal["vibration", "temperature"], session: Session = Depends(database_session),
             limit: PageLimit = 100, offset: PageOffset = 0) -> ReadingPage:
    parent = require_session(session, session_id)
    criteria = (ReadingRow.session_id == session_id, ReadingRow.record_type == record_type)
    total = session.scalar(select(func.count()).select_from(ReadingRow).where(*criteria)) or 0
    rows = session.scalars(select(ReadingRow).where(*criteria).order_by(
        ReadingRow.source_timestamp_ms, ReadingRow.record_id).offset(offset).limit(limit))
    records = []
    for row in rows:
        values = dict(record_id=row.record_id, session_id=row.session_id, machine_id=row.machine_id,
            type=row.record_type, source=row.source, ts_ms=row.source_timestamp_ms,
            host_received_at=row.host_timestamp_utc, version=row.protocol_version, scenario=row.scenario)
        if record_type == "vibration":
            records.append(VibrationRecord(**values, ax_g=row.ax_g, ay_g=row.ay_g, az_g=row.az_g))
        else:
            records.append(TemperatureRecord(**values, temp_c=row.temp_c))
    return ReadingPage(session_id=session_id, source=parent.source, record_type=record_type,
                       limit=limit, offset=offset, total=total, records=records)


@router.get("/history/sessions/{session_id}/features", response_model=FeaturePage)
def features(session_id: str, session: Session = Depends(database_session), limit: PageLimit = 100,
             offset: PageOffset = 0) -> FeaturePage:
    parent = require_session(session, session_id)
    total = session.scalar(select(func.count()).select_from(FeatureRow).where(FeatureRow.session_id == session_id)) or 0
    rows = session.scalars(select(FeatureRow).where(FeatureRow.session_id == session_id).order_by(
        FeatureRow.processed_at, FeatureRow.window_id).offset(offset).limit(limit))
    return FeaturePage(session_id=session_id, source=parent.source, limit=limit, offset=offset, total=total,
                       windows=[FeatureWindow.model_validate({**row.payload, "historical": True}) for row in rows])


@router.get("/history/sessions/{session_id}/inferences", response_model=InferencePage)
def inferences(session_id: str, session: Session = Depends(database_session), limit: PageLimit = 100,
               offset: PageOffset = 0) -> InferencePage:
    parent = require_session(session, session_id)
    total = session.scalar(select(func.count()).select_from(InferenceRow).where(InferenceRow.session_id == session_id)) or 0
    rows = session.scalars(select(InferenceRow).where(InferenceRow.session_id == session_id).order_by(
        InferenceRow.inferred_at, InferenceRow.inference_id).offset(offset).limit(limit))
    return InferencePage(session_id=session_id, source=parent.source, limit=limit, offset=offset, total=total,
                         results=[AnomalyResult.model_validate({**row.payload, "historical": True}) for row in rows])


@router.get("/history/alerts", response_model=AlertPage)
def alerts(session: Session = Depends(database_session), session_id: str | None = None, machine_id: str | None = None,
           source: DataSource | None = None, status: Literal["ACTIVE", "RESOLVED", "ENDED"] | None = None,
           limit: PageLimit = 100, offset: PageOffset = 0) -> AlertPage:
    query = select(EventRow)
    if session_id:
        query = query.where(EventRow.session_id == session_id)
    if machine_id:
        query = query.where(EventRow.machine_id == machine_id)
    if source:
        query = query.where(EventRow.source == source.value)
    if status:
        query = query.where(EventRow.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(EventRow.confirmed_at.desc(), EventRow.event_id.desc()).offset(offset).limit(limit))
    return AlertPage(limit=limit, offset=offset, total=total, events=[AnomalyEvent.model_validate(row.payload) for row in rows])


@router.get("/history/alerts/{event_id}", response_model=AlertDetail)
def alert_detail(event_id: str, session: Session = Depends(database_session)) -> AlertDetail:
    return AlertDetail(event=AnomalyEvent.model_validate(require_event(session, event_id).payload))


@router.get("/history/alerts/{event_id}/impact", response_model=ImpactHistory)
def alert_impact(event_id: str, session: Session = Depends(database_session)) -> ImpactHistory:
    require_event(session, event_id)
    rows = session.scalars(select(ImpactRow).where(ImpactRow.event_id == event_id).order_by(
        ImpactRow.evaluated_at, ImpactRow.snapshot_id).limit(100))
    return ImpactHistory(event_id=event_id, snapshots=[StoredImpact(snapshot_id=row.snapshot_id,
        event_id=row.event_id, session_id=row.session_id, source_machine_id=row.source_machine_id,
        source=row.source, graph_version=row.graph_version, evaluated_at=row.evaluated_at,
        impact_state=row.impact_state, payload=row.payload) for row in rows])
