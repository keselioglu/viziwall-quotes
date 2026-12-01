"""Test setup: a throwaway SQLite DB in a temporary directory.

DATABASE_URL and SECRET_KEY are set as environment variables BEFORE the app is imported. Environment
variables take priority over the local settings file in pydantic-settings, so tests never use the
owner's local database or config values.
"""
import os
import tempfile
import uuid
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="viziwall-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"
os.environ["SECRET_KEY"] = "test"
os.environ["REQUIRE_CF_ACCESS"] = "true"  # production default, whatever the local .env says

import pytest  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import Customer, Quotation, QuoteStatus, User  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.create_all(bind=engine)
    yield
    engine.dispose()


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def user(db):
    u = User(email=f"{uuid.uuid4().hex}@example.com", name="Tester", hashed_password="x")
    db.add(u)
    db.commit()
    return u


@pytest.fixture
def customer(db):
    c = Customer(company_name="Test Co")
    db.add(c)
    db.commit()
    return c


@pytest.fixture
def make_quotation(db, customer, user):
    """Factory: make_quotation(status=QuoteStatus.approved, project_year=2025, ...)."""
    def _make(status=QuoteStatus.draft, **kwargs):
        q = Quotation(
            quote_number=f"T-{uuid.uuid4().hex[:10]}",
            customer_id=customer.id,
            created_by_id=user.id,
            status=status,
            **kwargs,
        )
        db.add(q)
        db.commit()
        return q
    return _make
