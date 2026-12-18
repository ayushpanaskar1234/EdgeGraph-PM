"""Administrator-only backup management; restoration is deliberately offline."""
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from app.api.auth import admin, factory
from app.services.auth import audit

router = APIRouter(prefix="/api/backups", tags=["backups"])


class CreateBackup(BaseModel):
    backup_type: Literal["DATABASE", "PROJECT_DATA"]


class ScheduleInput(BaseModel):
    interval: Literal["DISABLED", "6_HOURS", "12_HOURS", "24_HOURS", "7_DAYS"]


class DeleteInput(BaseModel):
    confirm_backup_id: str


def manager(request: Request):
    return request.app.state.backups


def checked(callback):
    try:
        return callback()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, "Backup not found") from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("")
def create(payload: CreateBackup, request: Request):
    user = admin(request)
    result = checked(lambda: manager(request).create(payload.backup_type))
    with factory(request).begin() as db:
        audit(db, "BACKUP_START", "SUCCESS", user.user_id, {"backup_id": result["backup_id"], "type": payload.backup_type})
    return result


@router.get("")
def list_backups(request: Request):
    admin(request)
    return {"backups": manager(request).list()}


@router.get("/operation")
def operation(request: Request):
    admin(request)
    return manager(request).operation


@router.get("/statistics")
def statistics(request: Request):
    admin(request)
    return manager(request).stats()


@router.get("/schedule")
def schedule(request: Request):
    admin(request)
    return manager(request).schedule_status()


@router.post("/schedule")
def set_schedule(payload: ScheduleInput, request: Request):
    user = admin(request)
    result = manager(request).set_schedule(payload.interval)
    with factory(request).begin() as db:
        audit(db, "BACKUP_SCHEDULE", "SUCCESS", user.user_id, {"interval": payload.interval})
    return result


@router.get("/retention-preview")
def retention(request: Request, days: int = 90):
    admin(request)
    if days < 1 or days > 3650:
        raise HTTPException(422, "days must be between 1 and 3650")
    return manager(request).retention_preview(days)


@router.get("/{backup_id}")
def details(backup_id: str, request: Request):
    admin(request)
    return checked(lambda: manager(request).details(backup_id))


@router.post("/{backup_id}/verify")
def verify(backup_id: str, request: Request):
    user = admin(request)
    result = checked(lambda: manager(request).verify(backup_id))
    with factory(request).begin() as db:
        audit(db, "BACKUP_VERIFY", result["verification_status"], user.user_id, {"backup_id": backup_id})
    return result


@router.get("/{backup_id}/download")
def download(backup_id: str, request: Request):
    user = admin(request)
    path: Path = checked(lambda: manager(request).download_archive(backup_id))
    with factory(request).begin() as db:
        audit(db, "BACKUP_DOWNLOAD", "SUCCESS", user.user_id, {"backup_id": backup_id})
    return FileResponse(path, filename=f"edgegraph-{backup_id}.zip", media_type="application/zip",
                        background=BackgroundTask(path.unlink, missing_ok=True))


@router.post("/{backup_id}/delete")
def delete(backup_id: str, payload: DeleteInput, request: Request):
    user = admin(request)
    if payload.confirm_backup_id != backup_id:
        raise HTTPException(400, "Confirmation backup ID does not match")
    checked(lambda: manager(request).delete(backup_id))
    with factory(request).begin() as db:
        audit(db, "BACKUP_DELETE", "SUCCESS", user.user_id, {"backup_id": backup_id})
    return {"deleted": True, "backup_id": backup_id}
