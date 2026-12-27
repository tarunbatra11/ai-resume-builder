from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

BASE = Path("/tmp/opencode/ai_resume_backend_tests")
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True, exist_ok=True)
os.environ["DATA_DIR"] = str(BASE)
os.environ["DATABASE_URL"] = f"sqlite:///{BASE / 'test.db'}"
os.environ["BACKGROUND_IMPORTS"] = "false"
os.environ["LLM_PROVIDER"] = "none"
os.environ["EXPOSE_RESET_TOKEN"] = "true"
os.environ["JWT_SECRET"] = "test-secret-key-for-pytest-only-0123456789"
os.environ["CORS_ORIGINS"] = "*"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
