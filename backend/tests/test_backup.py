"""Backup export: zip layout, manifest, row counts, value encoding and the GET /api/backup route.
Backup restore: round trip into a fresh `alembic upgrade head` DB, and refusals.

The functions and router are called directly (no TestClient, so no httpx dependency).
"""
import asyncio
import base64
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select

from app.auth import create_access_token, get_current_user
from app.backup import RestoreError, build_backup, restore_backup
from app.database import Base
from app.main import app
from app.models import Customer, QuotationDrawing, QuoteLineItem, QuoteStatus
from app.routers.backup import download_backup, router
from tests.test_migration import BACKEND_DIR, _alembic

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


def _table_rows(engine):
    out = {}
    with engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            pk = list(table.primary_key.columns) or list(table.columns)
            out[table.name] = [dict(r._mapping) for r in conn.execute(select(table).order_by(*pk))]
    return out


def _head_engine(tmp_path, name="restore.db"):
    db_path = tmp_path / name
    _alembic(db_path, "upgrade", "head")
    return create_engine(f"sqlite:///{db_path.as_posix()}")


def test_restore_round_trip(db, user, make_quotation, tmp_path):
    q, drawing = _seed(db, make_quotation, user)
    q.event_start_date = dt.date(2026, 5, 4)
    q.status = QuoteStatus.declined
    db.commit()
    content = build_backup(db)

    target = _head_engine(tmp_path)
    try:
        with pytest.warns(UserWarning, match="alembic revision"):
            counts = restore_backup(content, target)
        source_rows = _table_rows(db.get_bind())
        restored_rows = _table_rows(target)
        assert restored_rows == source_rows
        for name, rows in source_rows.items():
            assert counts[name] == len(rows)

        quote = next(r for r in restored_rows["quotations"] if r["id"] == q.id)
        assert quote["status"] is QuoteStatus.declined
        assert quote["event_start_date"] == dt.date(2026, 5, 4)
        assert quote["remaining_payment_amount"] == Decimal("1234.56")
        assert isinstance(quote["created_at"], dt.datetime)
        restored_drawing = next(r for r in restored_rows["quotation_drawings"] if r["id"] == drawing.id)
        assert restored_drawing["content"] == PNG_BYTES
        line = next(r for r in restored_rows["quote_line_items"] if r["quotation_id"] == q.id)
        assert line["unit_price"] == Decimal("999.99")
    finally:
        target.dispose()


def test_restore_refuses_non_empty_target(db, user, make_quotation, tmp_path):
    _seed(db, make_quotation, user)
    content = build_backup(db)
    target = _head_engine(tmp_path)
    try:
        with target.begin() as conn:
            conn.execute(Customer.__table__.insert(), {"id": "existing", "company_name": "Keep Me",
                                                       "created_at": dt.datetime(2026, 1, 1),
                                                       "updated_at": dt.datetime(2026, 1, 1)})
        before = _table_rows(target)
        with pytest.raises(RestoreError, match="not empty"):
            restore_backup(content, target)
        assert _table_rows(target) == before
    finally:
        target.dispose()

    # The CLI exits non-zero and leaves the target untouched too.
    db_path = tmp_path / "restore.db"
    zip_path = tmp_path / "backup.zip"
    zip_path.write_bytes(content)
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    result = subprocess.run(
        [sys.executable, "scripts/restore_backup.py", str(zip_path), f"sqlite:///{db_path.as_posix()}", "--upgrade"],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "not empty" in result.stderr
    target = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        assert _table_rows(target) == before
    finally:
        target.dispose()


def test_restore_cli_round_trip(db, user, make_quotation, tmp_path):
    _seed(db, make_quotation, user)
    zip_path = tmp_path / "backup.zip"
    zip_path.write_bytes(build_backup(db))
    db_path = tmp_path / "cli.db"
    url = f"sqlite:///{db_path.as_posix()}"
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    cmd = [sys.executable, "scripts/restore_backup.py", str(zip_path), url]

    # Without --upgrade a target that is not at head is refused.
    result = subprocess.run(cmd, cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert result.returncode == 1 and "alembic upgrade head" in result.stderr

    result = subprocess.run(cmd + ["--upgrade"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    target = create_engine(url)
    try:
        assert _table_rows(target) == _table_rows(db.get_bind())
    finally:
        target.dispose()


def test_restore_refuses_unknown_format_version(db, tmp_path):
    src = zipfile.ZipFile(io.BytesIO(build_backup(db)))
    manifest = json.loads(src.read("manifest.json"))
    manifest["format_version"] = 99
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name in src.namelist():
            zf.writestr(name, json.dumps(manifest) if name == "manifest.json" else src.read(name))
    target = _head_engine(tmp_path)
    try:
        before = _table_rows(target)
        with pytest.raises(RestoreError, match="format_version"):
            restore_backup(buffer.getvalue(), target)
        assert _table_rows(target) == before
    finally:
        target.dispose()
