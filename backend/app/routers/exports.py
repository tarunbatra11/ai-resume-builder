from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import api_error, get_current_user
from ..models import ExportRecord, User

router = APIRouter(tags=["exports"])

_DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/exports/{export_id}/download")
def download_export(export_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec = db.get(ExportRecord, export_id)
    if rec is None or rec.user_id != user.id:
        raise api_error(404, "export_not_found", "That exported file was not found.")
    if rec.status != "ready" or not rec.stored_path:
        raise api_error(404, "export_file_missing", "That export did not finish. Create the file again.")
    path = Path(rec.stored_path)
    if not path.exists():
        raise api_error(404, "export_file_missing", "The exported file is no longer available. Create it again.")
    media = "application/pdf" if rec.format == "pdf" else _DOCX_MEDIA
    return FileResponse(path=str(path), media_type=media, filename=rec.filename or f"resume.{rec.format}")
