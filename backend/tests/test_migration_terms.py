"""Migration b9c4e2a7d5f3: creates terms_templates with one default template and copies its terms into
every existing quotation. Alembic runs in a subprocess (see test_migration.py for why).
"""
import sqlite3

from tests.test_migration import _alembic, _columns

PREV_REVISION = "c2e8d4a7f5b3"
NEW_REVISION = "b9c4e2a7d5f3"
TERMS_COLUMNS = ("terms_template_id", "terms_title", "terms_content")


def test_migration_seeds_default_and_backfills_quotations(tmp_path):
    db_path = tmp_path / "migration.db"
    _alembic(db_path, "upgrade", PREV_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-01-01 00:00:00"
        conn.execute(
            "INSERT INTO customers (id, company_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("c1", "Test Co", now, now),
        )
        for qid, status in [("q1", "approved"), ("q2", "draft")]:
            conn.execute(
                "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
                "tax_rate_percent, event_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (qid, f"N-{qid}", "c1", 2, status, "EUR", 20, f"Event {qid}", now, now),
            )
        conn.commit()
        old_columns = _columns(conn, "quotations")
        before = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
    finally:
        conn.close()
    assert not set(TERMS_COLUMNS) & set(old_columns)

    _alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        templates = conn.execute("SELECT id, name, title, content, is_default FROM terms_templates").fetchall()
        assert len(templates) == 1
        tid, name, title, content, is_default = templates[0]
        assert name == "Standard LED rental terms"
        assert is_default == 1
        assert title == "Viziwall – LED Screen General Rental Terms & Conditions"
        assert content.startswith("# 1. Scope of Services\n")
        assert "Viziwall’s approval" in content

        rows = conn.execute("SELECT id, terms_template_id, terms_title, terms_content FROM quotations").fetchall()
        assert len(rows) == 2
        for _, row_tid, row_title, row_content in rows:
            assert (row_tid, row_title, row_content) == (tid, title, content)
        # Nothing else changed.
        after = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
        assert after == before
    finally:
        conn.close()

    _alembic(db_path, "downgrade", "-1")
    conn = sqlite3.connect(db_path)
    try:
        cols = _columns(conn, "quotations")
        assert not set(TERMS_COLUMNS) & set(cols)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "terms_templates" not in tables
        assert conn.execute("SELECT COUNT(*) FROM quotations").fetchone()[0] == 2
    finally:
        conn.close()

    _alembic(db_path, "upgrade", "head")
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM terms_templates WHERE is_default = 1").fetchone()[0] == 1
    finally:
        conn.close()
    heads = [line for line in _alembic(db_path, "heads").splitlines() if line.strip()]
    assert len(heads) == 1 and heads[0].startswith(NEW_REVISION)
