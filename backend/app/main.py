from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .database import init_db
from .routers import auth, exports, jobs, profile, resumes, scores, settings as settings_router, uploads
from .services.content import list_templates
from .services.export import ExportError
from .services.job_service import JobError
from .services.resume_service import ResumeError


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

_origins = [o.strip() for o in (settings.cors_origins or "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _service_error(exc: Exception, default_code: str, default_status: int = 422) -> JSONResponse:
    detail: dict = {
        "code": getattr(exc, "code", default_code),
        "message": getattr(exc, "message", str(exc)),
    }
    extra = getattr(exc, "extra", None)
    if isinstance(extra, dict):
        for k, v in extra.items():
            detail.setdefault(k, v)
    return JSONResponse(status_code=getattr(exc, "status_code", default_status), content={"detail": jsonable_encoder(detail)})


@app.exception_handler(ResumeError)
async def _resume_error(_request: Request, exc: ResumeError):
    return _service_error(exc, "resume_error")


@app.exception_handler(JobError)
async def _job_error(_request: Request, exc: JobError):
    return _service_error(exc, "job_error")


@app.exception_handler(ExportError)
async def _export_error(_request: Request, exc: ExportError):
    return JSONResponse(status_code=500, content={"detail": {"code": "export_failed", "message": str(exc)}})


@app.exception_handler(StarletteHTTPException)
async def _http_error(_request: Request, exc: StarletteHTTPException):
    if isinstance(exc.detail, dict):
        content = {"detail": exc.detail}
    else:
        content = {"detail": {"code": "http_error", "message": str(exc.detail or "Request failed.")}}
    return JSONResponse(status_code=exc.status_code, content=jsonable_encoder(content), headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def _validation_error(_request: Request, exc: RequestValidationError):
    errors = exc.errors()
    message = "Please check the information you entered."
    if errors:
        first = errors[0]
        loc = ".".join(str(x) for x in first.get("loc", []) if x not in ("body", "query", "path"))
        msg = first.get("msg") or message
        message = f"{loc}: {msg}" if loc else msg
    return JSONResponse(
        status_code=422,
        content={"detail": {"code": "validation_error", "message": message, "errors": jsonable_encoder(errors)}},
    )


@app.get("/")
def root():
    return {"name": settings.app_name, "status": "ok", "version": "0.1.0", "docs": "/docs"}


@app.get("/api/health")
def health():
    return {"status": "ok", "app": settings.app_name, "version": "0.1.0"}


@app.get("/api/templates")
def templates():
    items = list_templates()
    return {
        "templates": items,
        "default": "classic",
        "ats_friendly": [t["id"] for t in items if t.get("ats_friendly")],
    }


app.include_router(auth.router, prefix="/api")
app.include_router(profile.router, prefix="/api")
app.include_router(uploads.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(resumes.router, prefix="/api")
app.include_router(scores.router, prefix="/api")
app.include_router(exports.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")
