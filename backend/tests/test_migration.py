"""Migration a6d3f1c9e8b4: adds project_year + remaining_payment_amount and sets project_year=2026
on approved quotations only.

Alembic runs in a subprocess because alembic/env.py reads app.config.settings, which is cached per
process; each subprocess gets its own DATABASE_URL pointing at a fresh temporary SQLite file.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PREV_REVISION = "f3a8c6d2b9e1"
NEW_REVISION = "a6d3f1c9e8b4"
STEP_SQL = "UPDATE quotations SET project_year = 2026 WHERE status = 'approved' AND project_year IS NULL"


def _alembic(db_path: Path, *args: str) -> str:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}", "SECRET_KEY": "test"}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}"
    return result.stdout


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _rows(conn: sqlite3.Connection, columns: list[str]) -> dict[str, dict]:
    cols = ", ".join(columns)
    return {
        row[0]: dict(zip(columns, row))
        for row in conn.execute(f"SELECT {cols} FROM quotations ORDER BY id")
    }


def test_migration_sets_year_on_approved_only(tmp_path):
    db_path = tmp_path / "migration.db"
    _alembic(db_path, "upgrade", PREV_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-01-01 00:00:00"
        conn.execute(
            "INSERT INTO customers (id, company_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("c1", "Test Co", now, now),
        )
        for qid, status in [("q-approved", "approved"), ("q-waiting", "waiting"),
                            ("q-draft", "draft"), ("q-declined", "declined")]:
            conn.execute(
                "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
                "tax_rate_percent, event_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (qid, f"N-{qid}", "c1", 2, status, "EUR", 20, f"Event {qid}", now, now),
            )
        conn.commit()
        old_columns = _columns(conn, "quotations")
        before = _rows(conn, old_columns)
    finally:
        conn.close()
    assert "project_year" not in old_columns

    _alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        new_columns = _columns(conn, "quotations")
        assert "project_year" in new_columns and "remaining_payment_amount" in new_columns
        after = _rows(conn, old_columns + ["project_year", "remaining_payment_amount"])

        assert after["q-approved"]["project_year"] == 2026
        for qid in ("q-waiting", "q-draft", "q-declined"):
            assert after[qid]["project_year"] is None
        for row in after.values():
            assert row["remaining_payment_amount"] is None
        # Everything else (status included) is untouched.
        for qid, old in before.items():
            assert {c: after[qid][c] for c in old_columns} == old
        assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 1

        # An approved row that already has a year keeps it when the data step runs.
        conn.execute(
            "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
            "tax_rate_percent, project_year, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("q-approved-2025", "N-2025", "c1", 2, "approved", "EUR", 0, 2025, now, now),
        )
        conn.execute(STEP_SQL)
        conn.commit()
        year = conn.execute("SELECT project_year FROM quotations WHERE id = 'q-approved-2025'").fetchone()[0]
        assert year == 2025
        conn.execute("DELETE FROM quotations WHERE id = 'q-approved-2025'")
        conn.commit()
    finally:
        conn.close()

    _alembic(db_path, "downgrade", "-1")
    conn = sqlite3.connect(db_path)
    try:
        cols = _columns(conn, "quotations")
        assert "project_year" not in cols and "remaining_payment_amount" not in cols
        assert conn.execute("SELECT COUNT(*) FROM quotations").fetchone()[0] == 4
    finally:
        conn.close()

    _alembic(db_path, "upgrade", "head")
    heads = [line for line in _alembic(db_path, "heads").splitlines() if line.strip()]
    assert len(heads) == 1
    assert heads[0].startswith(NEW_REVISION)
