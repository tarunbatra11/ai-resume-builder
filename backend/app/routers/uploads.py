from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import api_error, ensure_profile, get_current_user
from ..models import Upload, User
from ..services import resume_service, scoring, upload_service
from ..services.export import analyze_layout
from ..services.resume_service import resume_to_dict

router = APIRouter(prefix="/uploads", tags=["uploads"])


def _stats(db: Session, user: User) -> dict:
    profile = ensure_profile(db, user)
    return {
        "import_status": upload_service.import_status_for_profile(profile.data),
        "profile_revision": int(profile.revision or 0),
    }


def _owned_upload(db: Session, user: User, upload_id: int) -> Upload:
    upload = db.get(Upload, upload_id)
    if upload is None or upload.user_id != user.id:
        raise api_error(404, "upload_not_found", "That uploaded file was not found.")
    return upload


@router.post("")
async def upload_files(
    files: list[UploadFile] = File(...),
    display_name: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise api_error(422, "upload_required", "Choose at least one PDF or DOCX file to upload.")
    if len(files) > settings.max_batch_files:
        raise api_error(422, "too_many_files", f"Upload up to {settings.max_batch_files} files at a time.")

    prepared: list[tuple[str, bytes]] = []
    max_bytes = settings.max_upload_mb * 1024 * 1024
    for f in files:
        filename = f.filename or "resume"
        fmt = upload_service.file_format(filename)
        if fmt not in upload_service.ALLOWED_FORMATS:
            raise api_error(422, "upload_invalid", f"\"{filename}\" is not a PDF or DOCX file. Upload a PDF or DOCX resume.")
        content = await f.read()
        if len(content) == 0:
            raise api_error(422, "upload_invalid", f"\"{filename}\" is empty. Choose a file with content.")
        if len(content) > max_bytes:
            raise api_error(422, "upload_invalid", f"\"{filename}\" is larger than {settings.max_upload_mb} MB. Compress it or upload a smaller file.")
        prepared.append((filename, content))

    created: list[Upload] = []
    for filename, content in prepared:
        try:
            upload = upload_service.create_upload(db, user, filename, content, display_name if len(prepared) == 1 else None)
        except ValueError as exc:
            raise api_error(422, "upload_invalid", str(exc))
        created.append(upload)

    for upload in created:
        upload_service.schedule_upload(upload.id)

    db.expire_all()
    rows = [db.get(Upload, u.id) for u in created]
    rows = [r for r in rows if r is not None]
    payload = {
        "uploads": [upload_service.upload_to_dict(r) for r in rows],
        **_stats(db, user),
    }
    return payload


@router.get("")
def list_uploads(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Upload)
        .filter(Upload.user_id == user.id)
        .order_by(Upload.upload_order.desc(), Upload.id.desc())
        .all()
    )
    return {
        "uploads": [upload_service.upload_to_dict(r) for r in rows],
        **_stats(db, user),
    }


@router.get("/{upload_id}")
def get_upload(upload_id: int, include_text: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = _owned_upload(db, user, upload_id)
    data = upload_service.upload_to_dict(upload, include_text=include_text)
    return {"upload": data, **_stats(db, user)}


@router.post("/{upload_id}/retry")
def retry_upload(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = _owned_upload(db, user, upload_id)
    try:
        retried = upload_service.retry_upload(db, user, upload.id)
    except ValueError as exc:
        raise api_error(422, "upload_retry_invalid", str(exc))
    if retried is None:
        raise api_error(404, "upload_not_found", "That uploaded file was not found.")
    upload_service.schedule_upload(retried.id)
    db.expire_all()
    fresh = db.get(Upload, upload_id)
    return {"upload": upload_service.upload_to_dict(fresh or retried), **_stats(db, user)}


@router.delete("/{upload_id}")
def delete_upload(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = _owned_upload(db, user, upload_id)
    upload_service.delete_upload(db, user, upload.id)
    return {"ok": True, "id": upload_id, **_stats(db, user)}


@router.post("/{upload_id}/copy")
def copy_upload(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = _owned_upload(db, user, upload_id)
    profile = ensure_profile(db, user)
    resume = resume_service.create_upload_copy(db, user, upload)
    data = resume_to_dict(resume, include_content=True, include_versions=True, include_chat=True)
    data["layout"] = analyze_layout(resume.content or {}, resume.template, resume.format_options or {})
    return {
        "resume": data,
        "scores": scoring.get_all_scores(db, resume, profile),
        "upload": upload_service.upload_to_dict(upload),
    }
