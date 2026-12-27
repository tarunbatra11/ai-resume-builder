from __future__ import annotations

import hashlib
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..models import AuditEvent, Profile, Upload, User, new_id, utcnow
from .merge import merge_extraction
from .parsing import extract_document
from .profile_extract import extract_profile
from .profile_store import empty_profile, ensure_profile_shape, profile_stats, remove_upload_provenance

ALLOWED_FORMATS = {"pdf", "docx"}
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="import")
_locks_guard = threading.Lock()
_user_locks: dict[int, threading.Lock] = {}


def _user_lock(user_id: int) -> threading.Lock:
    with _locks_guard:
        lock = _user_locks.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _user_locks[user_id] = lock
        return lock


def upload_dir(user_id: int | None = None) -> Path:
    base = Path(settings.data_dir) / "uploads"
    if user_id is not None:
        base = base / str(user_id)
    base.mkdir(parents=True, exist_ok=True)
    return base


def sanitize_filename(name: str) -> str:
    base = Path(name or "resume").name
    base = re.sub(r"[^\w.\- ()\[\]]+", "_", base).strip(" .")
    return base[:180] or "resume"


def file_format(filename: str) -> str:
    return Path(filename or "").suffix.lower().lstrip(".")


def _safe_stored_name(upload_id: int, fmt: str) -> str:
    return f"u{upload_id}_{new_id()}.{fmt}"


def read_upload_file(upload: Upload) -> bytes:
    return Path(upload.stored_path).read_bytes()


def upload_to_dict(u: Upload, *, include_text: bool = False) -> dict:
    data = {
        "id": u.id,
        "display_name": u.display_name,
        "original_filename": u.original_filename,
        "format": u.format,
        "size_bytes": u.size_bytes,
        "upload_order": u.upload_order,
        "uploaded_at": u.uploaded_at.isoformat() if u.uploaded_at else None,
        "status": u.status,
        "progress": u.progress,
        "error": u.error,
        "skipped_sections": u.skipped_sections or [],
        "import_summary": u.import_summary,
        "processed_at": u.processed_at.isoformat() if u.processed_at else None,
        "extraction_meta": u.extraction_meta or {},
        "is_processing": u.status in ("queued", "processing"),
        "is_readable": u.status in ("complete", "partial"),
        "download_url": f"/api/uploads/{u.id}/file" if u.stored_path else None,
    }
    if include_text:
        data["extracted_text"] = (u.extracted_text or "")[:200_000]
    return data


def create_upload(db: Session, user: User, filename: str, content: bytes, display_name: str | None = None) -> Upload:
    fmt = file_format(filename)
    if fmt not in ALLOWED_FORMATS:
        raise ValueError("Unsupported file type. Upload a PDF or DOCX file.")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) == 0:
        raise ValueError("The file is empty.")
    if len(content) > max_bytes:
        raise ValueError(f"The file is larger than {settings.max_upload_mb} MB. Compress it or upload a smaller file.")
    # Reserve the upload order before any processing starts, so upload order is creation order.
    user.upload_seq = int(user.upload_seq or 0) + 1
    order = user.upload_seq
    upload = Upload(
        user_id=user.id,
        display_name=sanitize_filename(display_name or filename),
        original_filename=Path(filename).name[:300],
        stored_path="",
        format=fmt,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        upload_order=order,
        status="queued",
        progress=0,
        skipped_sections=[],
        extraction_meta={},
    )
    db.add(upload)
    db.flush()
    dest_dir = upload_dir(user.id)
    stored = dest_dir / _safe_stored_name(upload.id, fmt)
    stored.write_bytes(content)
    upload.stored_path = str(stored)
    db.add(AuditEvent(user_id=user.id, action="upload.created", detail={"upload_id": upload.id, "filename": upload.original_filename, "order": order}))
    db.commit()
    db.refresh(upload)
    return upload


def schedule_upload(upload_id: int) -> None:
    """Process now when background imports are disabled, otherwise hand off to the worker pool."""
    if settings.background_imports:
        _executor.submit(process_upload_job, upload_id)
    else:
        process_upload_job(upload_id)


def process_upload_job(upload_id: int) -> None:
    """Run the import pipeline for one upload in its own session. Never raises."""
    db = SessionLocal()
    try:
        upload = db.get(Upload, upload_id)
        if upload is None:
            return
        user_id = upload.user_id
        upload.status = "processing"
        upload.progress = 10
        upload.error = None
        db.commit()

        try:
            doc = extract_document(upload.stored_path, upload.format)
        except Exception as exc:  # pragma: no cover - defensive
            _mark_failed(db, upload, f"The file could not be read. Try retrying, or upload a different file. ({exc})")
            return

        upload.extracted_text = (doc.text or "")[:400_000]
        upload.extraction_meta = doc.meta or {}
        upload.skipped_sections = doc.skipped_sections or []
        upload.progress = 45
        db.commit()

        if doc.status == "unreadable":
            upload.status = "unreadable"
            upload.progress = 100
            upload.error = " ".join(doc.errors) or "No readable text was found in this file. Try retrying, paste the text, or enter details manually."
            upload.import_summary = None
            upload.processed_at = utcnow()
            db.add(AuditEvent(user_id=user_id, action="upload.unreadable", detail={"upload_id": upload.id, "error": upload.error}))
            db.commit()
            return

        try:
            parsed = extract_profile(doc.text)
        except Exception as exc:  # pragma: no cover - defensive
            _mark_failed(db, upload, f"The file text could not be understood. Try retrying or upload a different file. ({exc})")
            return
        upload.progress = 65
        db.commit()

        with _user_lock(user_id):
            db.expire_all()
            upload = db.get(Upload, upload_id)
            user = db.get(User, user_id)
            if upload is None or user is None:
                return
            profile = db.get(Profile, user_id)
            if profile is None:
                profile = Profile(user_id=user_id, data=empty_profile(), revision=0)
                db.add(profile)
                db.flush()
            current = ensure_profile_shape(profile.data)
            ctx = {
                "upload_id": upload.id,
                "filename": upload.original_filename,
                "upload_order": upload.upload_order,
                "passage": "",
            }
            merged, report = merge_extraction(current, parsed, ctx)
            profile.data = merged
            profile.revision = int(profile.revision or 0) + 1
            profile.updated_at = utcnow()

            parsed_counts = _parsed_counts(parsed)
            summary = report.as_dict()
            summary["parsed"] = parsed_counts
            summary["sections_found"] = [k for k, v in parsed_counts.items() if v]
            summary["file_status"] = doc.status
            summary["skipped_sections"] = list(upload.skipped_sections or [])
            upload.import_summary = summary
            upload.status = "partial" if doc.status == "partial" else "complete"
            upload.progress = 100
            upload.error = None
            upload.processed_at = utcnow()
            upload.extracted_text = (doc.text or "")[:400_000]
            upload.skipped_sections = doc.skipped_sections or []
            db.add(AuditEvent(user_id=user_id, action="upload.imported", detail={"upload_id": upload.id, "added": report.added, "updated": report.updated, "unchanged": report.unchanged}))
            db.commit()
    except Exception as exc:  # pragma: no cover - defensive
        db.rollback()
        try:
            upload = db.get(Upload, upload_id)
            if upload is not None:
                _mark_failed(db, upload, f"The import did not finish. Try retrying. ({exc})")
        except Exception:
            pass
    finally:
        db.close()


def _parsed_counts(parsed: dict) -> dict:
    personal = parsed.get("personal") or {}
    return {
        "personal": 1 if any(personal.get(k) for k in ("name", "email", "phone", "location", "linkedin", "github", "portfolio")) else 0,
        "experience": len(parsed.get("experience") or []),
        "projects": len(parsed.get("projects") or []),
        "education": len(parsed.get("education") or []),
        "skills": len(parsed.get("skills") or []),
        "certifications": len(parsed.get("certifications") or []),
        "achievements": len(parsed.get("achievements") or []),
        "additional": sum(len(v or []) for v in (parsed.get("additional") or {}).values()),
    }


def _mark_failed(db: Session, upload: Upload, message: str) -> None:
    upload.status = "failed"
    upload.progress = 100
    upload.error = message
    upload.processed_at = utcnow()
    db.add(AuditEvent(user_id=upload.user_id, action="upload.failed", detail={"upload_id": upload.id, "error": message[:400]}))
    db.commit()


def retry_upload(db: Session, user: User, upload_id: int) -> Upload | None:
    upload = db.get(Upload, upload_id)
    if upload is None or upload.user_id != user.id:
        return None
    if upload.status in ("complete",):
        raise ValueError("This file has already been imported.")
    if upload.status in ("queued", "processing"):
        return upload
    if not Path(upload.stored_path).exists():
        raise ValueError("The original file is no longer available. Upload it again.")
    upload.status = "queued"
    upload.progress = 0
    upload.error = None
    upload.processed_at = None
    db.add(AuditEvent(user_id=user.id, action="upload.retried", detail={"upload_id": upload.id}))
    db.commit()
    db.refresh(upload)
    return upload


def rename_upload(db: Session, user: User, upload_id: int, display_name: str) -> Upload | None:
    upload = db.get(Upload, upload_id)
    if upload is None or upload.user_id != user.id:
        return None
    name = sanitize_filename(display_name)
    if not name:
        raise ValueError("Enter a name for this file.")
    upload.display_name = name[:300]
    upload.updated_at = utcnow()
    db.add(AuditEvent(user_id=user.id, action="upload.renamed", detail={"upload_id": upload.id, "display_name": upload.display_name}))
    db.commit()
    db.refresh(upload)
    return upload


def import_pasted_text(db: Session, user: User, upload_id: int, text: str) -> Upload | None:
    """Import profile details from text pasted for a resume file that could not be read in full."""
    upload = db.get(Upload, upload_id)
    if upload is None or upload.user_id != user.id:
        return None
    if upload.status in ("queued", "processing"):
        raise ValueError("This file is still being processed. Wait for it to finish before pasting text.")
    if upload.status == "complete":
        raise ValueError("This file was already imported. Upload a new file or use Retry on a partially imported file.")
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        raise ValueError("Paste the text from your resume first.")
    if len(cleaned) < 20:
        raise ValueError("The pasted text is too short to import. Paste the full text of your resume.")
    try:
        parsed = extract_profile(cleaned[:400_000])
    except Exception as exc:  # pragma: no cover - defensive
        raise ValueError(f"The pasted text could not be read. Check that it contains your resume text. ({exc})")
    counts = _parsed_counts(parsed)
    if not any(counts.values()):
        raise ValueError("No profile details were found in that text. Paste the full resume text, including headings such as Experience, Skills or Education.")

    with _user_lock(user.id):
        try:
            db.expire_all()
            upload = db.get(Upload, upload_id)
            user_row = db.get(User, user.id)
            if upload is None or user_row is None:
                return None
            profile = db.get(Profile, user.id)
            if profile is None:
                profile = Profile(user_id=user.id, data=empty_profile(), revision=0)
                db.add(profile)
                db.flush()
            current = ensure_profile_shape(profile.data)
            ctx = {
                "upload_id": upload.id,
                "filename": upload.original_filename,
                "upload_order": upload.upload_order,
                "passage": "",
            }
            merged, report = merge_extraction(current, parsed, ctx)
            profile.data = merged
            profile.revision = int(profile.revision or 0) + 1
            profile.updated_at = utcnow()

            summary = report.as_dict()
            summary["parsed"] = counts
            summary["sections_found"] = [k for k, v in counts.items() if v]
            summary["file_status"] = "pasted_text"
            summary["skipped_sections"] = []
            summary["imported_from"] = "pasted_text"
            upload.import_summary = summary
            upload.extracted_text = cleaned[:400_000]
            upload.extraction_meta = {**(upload.extraction_meta or {}), "pasted_text": True}
            upload.skipped_sections = []
            upload.status = "complete"
            upload.progress = 100
            upload.error = None
            upload.processed_at = utcnow()
            db.add(AuditEvent(user_id=user.id, action="upload.text_imported", detail={"upload_id": upload.id, "added": report.added, "updated": report.updated, "unchanged": report.unchanged}))
            db.commit()
            db.refresh(upload)
            return upload
        except Exception:
            db.rollback()
            raise


def delete_upload(db: Session, user: User, upload_id: int) -> bool:
    upload = db.get(Upload, upload_id)
    if upload is None or upload.user_id != user.id:
        return False
    profile = db.get(Profile, user.id)
    if profile is not None:
        data = ensure_profile_shape(profile.data)
        removed = remove_upload_provenance(data, upload.id)
        profile.data = data
        profile.revision = int(profile.revision or 0) + 1
        profile.updated_at = utcnow()
    try:
        Path(upload.stored_path).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete(upload)
    db.add(AuditEvent(user_id=user.id, action="upload.deleted", detail={"upload_id": upload_id}))
    db.commit()
    return True


def delete_all_uploads(db: Session, user: User) -> int:
    uploads = db.query(Upload).filter(Upload.user_id == user.id).all()
    count = 0
    for u in uploads:
        if delete_upload(db, user, u.id):
            count += 1
    return count


def import_status_for_profile(profile_data: dict) -> dict:
    return profile_stats(profile_data)
