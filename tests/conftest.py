"""Test setup: every test gets a fresh, empty SQLite database in a temp folder.
AI runs in offline mode and SMTP is disabled, so tests never touch the network."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="leadflow-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["AI_PROVIDER"] = "offline"
os.environ["SMTP_HOST"] = ""
os.environ["LEAD_STATUSES"] = ""  # default statuses and limit, whatever your own .env says
os.environ["DAILY_SEND_LIMIT"] = "50"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def lead_data():
    return {
        "first_name": "Ayesha", "last_name": "Khan", "email": "ayesha.khan@indusfreight.example",
        "phone": "+92 300 1234567", "job_title": "CEO", "company": "Indus Freight",
        "website": "indusfreight.example", "industry": "Logistics", "company_size": "120",
        "city": "Karachi", "country": "Pakistan", "source": "referral", "tags": "SMB, Expo",
        "notes": "Asked for pricing at the expo.",
    }
