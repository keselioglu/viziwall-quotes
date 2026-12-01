"""Migration d5a8f2c6e9b4: adds quotations.marked_done and marks approved 2026 projects done, except
the two still waiting for final payment. Alembic runs in a subprocess (see test_migration.py for why).
"""
import sqlite3

from tests.test_migration import _alembic, _columns

PREV_REVISION = "b9c4e2a7d5f3"
NEW_REVISION = "d5a8f2c6e9b4"

# (id, quote_number, status, project_year, expected marked_done)
ROWS = [
    ("q-2026-a", "26-100001", "approved", 2026, 1),
    ("q-2026-b", "2026-0001", "approved", 2026, 1),
    ("q-exempt-1", "26-200501v2", "approved", 2026, 0),
    ("q-exempt-2", "2026-9029", "approved", 2026, 0),
    ("q-exempt-3", "26-200501-V2", "approved", 2026, 0),   # stored format: hyphen before the version
    ("q-exempt-4", "VZW-2026-9029", "approved", 2026, 0),
    ("q-2025", "25-100001", "approved", 2025, 0),
    ("q-no-year", "26-100002", "approved", None, 0),
    ("q-waiting", "26-100003", "waiting", 2026, 0),
]


def test_migration_marks_approved_2026_done_except_exempt(tmp_path):
    db_path = tmp_path / "migration.db"
    _alembic(db_path, "upgrade", PREV_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-01-01 00:00:00"
        conn.execute(
            "INSERT INTO customers (id, company_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("c1", "Test Co", now, now),
        )
        for qid, number, status, year, _ in ROWS:
            conn.execute(
                "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
                "tax_rate_percent, event_name, project_year, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (qid, number, "c1", 2, status, "EUR", 20, f"Event {qid}", year, now, now),
            )
        conn.commit()
        old_columns = _columns(conn, "quotations")
        before = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
    finally:
        conn.close()
    assert "marked_done" not in old_columns

    _alembic(db_path, "upgrade", NEW_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        marked = dict(conn.execute("SELECT id, marked_done FROM quotations"))
        assert marked == {qid: expected for qid, _, _, _, expected in ROWS}
        # Nothing else changed.
        after = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
        assert after == before
        # New rows default to not done.
        conn.execute(
            "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
            "tax_rate_percent, event_name, project_year, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("q-new", "26-999999", "c1", 2, "approved", "EUR", 20, "New", 2026, now, now),
        )
        conn.commit()
        assert conn.execute("SELECT marked_done FROM quotations WHERE id = 'q-new'").fetchone()[0] == 0
    finally:
        conn.close()

    _alembic(db_path, "downgrade", "-1")
    conn = sqlite3.connect(db_path)
    try:
        assert "marked_done" not in _columns(conn, "quotations")
        assert conn.execute("SELECT COUNT(*) FROM quotations").fetchone()[0] == len(ROWS) + 1
    finally:
        conn.close()

    _alembic(db_path, "upgrade", "head")
    conn = sqlite3.connect(db_path)
    try:
        assert "marked_done" in _columns(conn, "quotations")
    finally:
        conn.close()
    heads = [line for line in _alembic(db_path, "heads").splitlines() if line.strip()]
    assert len(heads) == 1 and heads[0].startswith(NEW_REVISION)
