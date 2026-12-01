"""Backup export: zip layout, manifest, row counts, value encoding and the GET /api/backup route.

The functions and router are called directly (no TestClient, so no httpx dependency).
"""
import asyncio
import base64
import io
import json
import re
import zipfile
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.auth import create_access_token, get_current_user
from app.backup import build_backup
from app.database import Base
from app.main import app
from app.models import QuotationDrawing, QuoteLineItem, QuoteStatus
from app.routers.backup import download_backup, router

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)


def _seed(db, make_quotation, user):
    q = make_quotation(status=QuoteStatus.approved, remaining_payment_amount=Decimal("1234.56"))
    db.add(QuoteLineItem(quotation_id=q.id, description="LED wall", quantity=Decimal("2"), unit_price=Decimal("999.99")))
    drawing = QuotationDrawing(quotation_id=q.id, filename="plan.png", content_type="image/png",
                               content=PNG_BYTES, size_bytes=len(PNG_BYTES), created_by_id=user.id)
    db.add(drawing)
    db.commit()
    return q, drawing


def _open(content: bytes):
    zf = zipfile.ZipFile(io.BytesIO(content))
    assert zf.testzip() is None
    return zf


def _rows(zf, table):
    return json.loads(zf.read(f"tables/{table}.json"))


def test_backup_zip_contents(db, user, make_quotation, monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abc123")
    q, drawing = _seed(db, make_quotation, user)

    zf = _open(build_backup(db))
    manifest = json.loads(zf.read("manifest.json"))

    assert manifest["format_version"] == 1
    assert manifest["app_commit"] == "abc123"
    assert manifest["dialect"] == "sqlite"
    assert manifest["created_at"].endswith("+00:00")
    # Tests build the schema with create_all, so there is no alembic_version table.
    assert manifest["alembic_revision"] is None

    table_names = [t.name for t in Base.metadata.sorted_tables]
    assert manifest["tables"] == table_names
    assert set(zf.namelist()) == {"manifest.json"} | {f"tables/{t}.json" for t in table_names}
    for table in Base.metadata.sorted_tables:
        expected = db.execute(select(func.count()).select_from(table)).scalar()
        assert manifest["row_counts"][table.name] == expected
        assert len(_rows(zf, table.name)) == expected
    assert manifest["row_counts"]["customers"] >= 1
    assert manifest["row_counts"]["quote_line_items"] >= 1

    # Binary columns are base64 and decode back to the original bytes.
    assert manifest["column_types"]["quotation_drawings"]["content"] == "LargeBinary"
    drawing_row = next(r for r in _rows(zf, "quotation_drawings") if r["id"] == drawing.id)
    assert base64.b64decode(drawing_row["content"]) == PNG_BYTES

    # Decimal as str, Enum as its value, datetime as ISO, None as null.
    quote_row = next(r for r in _rows(zf, "quotations") if r["id"] == q.id)
    assert quote_row["remaining_payment_amount"] == "1234.56"
    assert quote_row["status"] == QuoteStatus.approved.value
    assert quote_row["valid_until"] is None
    assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", quote_row["created_at"])
    line = next(r for r in _rows(zf, "quote_line_items") if r["quotation_id"] == q.id)
    assert Decimal(line["unit_price"]) == Decimal("999.99")


def test_backup_app_commit_unknown(db, monkeypatch):
    monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA", raising=False)
    manifest = json.loads(_open(build_backup(db)).read("manifest.json"))
    assert manifest["app_commit"] == "unknown"


def test_download_backup_response(db, user, make_quotation):
    _seed(db, make_quotation, user)
    resp = download_backup(db)
    assert resp.media_type == "application/zip"
    disposition = resp.headers["content-disposition"]
    assert re.match(r'attachment; filename="viziwall-backup-\d{8}-\d{6}\.zip"', disposition)
    zf = _open(resp.body)
    assert "manifest.json" in zf.namelist()


def test_backup_route_requires_login(db, user):
    assert "get" in app.openapi()["paths"]["/api/backup"]
    assert any(dep.dependency is get_current_user for dep in router.dependencies)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(get_current_user(token="not-a-token", db=db))
    assert exc.value.status_code == 401
    token = create_access_token({"sub": user.email})
    assert asyncio.run(get_current_user(token=token, db=db)).id == user.id
