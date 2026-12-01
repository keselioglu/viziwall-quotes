"""Download a full backup of the database (see app/backup.py for the zip format)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.backup import build_backup
from app.database import get_db
from app.project_files import attachment_disposition

router = APIRouter(prefix="/backup", tags=["backup"], dependencies=[Depends(get_current_user)])


def backup_filename(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"viziwall-backup-{now:%Y%m%d-%H%M%S}.zip"


@router.get("")
def download_backup(db: Session = Depends(get_db)):
    content = build_backup(db)
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": attachment_disposition(backup_filename()),
            "Cache-Control": "no-store",
        },
    )
