"""Migration a7c3e9d2f5b8: adds quotations.moved_to_past and sets it once on every approved project that
is done (marked done by hand OR all required document steps have a file), so the Approved Projects
"Done" list starts empty. Alembic runs in a subprocess (see test_migration.py for why).
"""
import sqlite3

from tests.test_migration import _alembic, _columns

PREV_REVISION = "e6b3c9f1a4d7"
NEW_REVISION = "a7c3e9d2f5b8"

BASE_DOCS = ("pdf", "approval_proof", "final_invoice", "final_payment_proof")
ADVANCE_DOCS = ("advance_invoice", "advance_payment_proof")

# (id, status, marked_done, advance_payment_percent, documents, expected moved_to_past)
ROWS = [
    ("q-marked", "approved", 1, None, (), 1),
    ("q-all-docs", "approved", 0, None, BASE_DOCS, 1),
    ("q-all-docs-zero-advance", "approved", 0, 0, BASE_DOCS, 1),
    ("q-advance-complete", "approved", 0, 30, BASE_DOCS + ADVANCE_DOCS, 1),
    ("q-advance-proof-missing", "approved", 0, 30, BASE_DOCS + ("advance_invoice",), 0),
    ("q-no-final-payment-proof", "approved", 0, None, ("pdf", "approval_proof", "final_invoice"), 0),
    ("q-no-pdf", "approved", 0, None, BASE_DOCS[1:], 0),
    ("q-nothing", "approved", 0, None, (), 0),
    ("q-waiting-marked", "waiting", 1, None, BASE_DOCS, 0),
]


def _insert_rows(conn: sqlite3.Connection) -> None:
    now = "2026-01-01 00:00:00"
    conn.execute(
        "INSERT INTO customers (id, company_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("c1", "Test Co", now, now),
    )
    for qid, status, marked, advance, docs, _ in ROWS:
        conn.execute(
            "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
            "tax_rate_percent, event_name, project_year, marked_done, advance_payment_percent, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (qid, f"26-{qid}", "c1", 2, status, "EUR", 20, f"Event {qid}", 2026, marked, advance, now, now),
        )
        for doc in docs:
            if doc == "pdf":
                conn.execute(
                    "INSERT INTO quotation_pdfs (id, quotation_id, filename, content, size_bytes, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"{qid}-pdf", qid, "q.pdf", b"%PDF", 4, now),
                )
            else:
                conn.execute(
                    "INSERT INTO project_documents (id, quotation_id, doc_type, filename, content, size_bytes, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"{qid}-{doc}", qid, doc, f"{doc}.pdf", b"%PDF", 4, now),
                )
    conn.commit()


def test_migration_moves_done_projects_to_past(tmp_path):
    db_path = tmp_path / "migration.db"
    _alembic(db_path, "upgrade", PREV_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        _insert_rows(conn)
        old_columns = _columns(conn, "quotations")
        before = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
    finally:
        conn.close()
    assert "moved_to_past" not in old_columns

    _alembic(db_path, "upgrade", NEW_REVISION)

    conn = sqlite3.connect(db_path)
    try:
        moved = dict(conn.execute("SELECT id, moved_to_past FROM quotations"))
        assert moved == {row[0]: row[-1] for row in ROWS}
        # Nothing else changed.
        after = {row[0]: row for row in conn.execute(f"SELECT {', '.join(old_columns)} FROM quotations")}
        assert after == before
        # Projects added later are not moved: they show in Done once finished.
        now = "2026-12-08 00:00:00"
        conn.execute(
            "INSERT INTO quotations (id, quote_number, customer_id, installation_days, status, currency, "
            "tax_rate_percent, event_name, project_year, marked_done, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("q-new", "26-999999", "c1", 2, "approved", "EUR", 20, "New", 2026, 1, now, now),
        )
        conn.commit()
        assert conn.execute("SELECT moved_to_past FROM quotations WHERE id = 'q-new'").fetchone()[0] == 0
    finally:
        conn.close()

    _alembic(db_path, "downgrade", "-1")
    conn = sqlite3.connect(db_path)
    try:
        assert "moved_to_past" not in _columns(conn, "quotations")
        assert conn.execute("SELECT COUNT(*) FROM quotations").fetchone()[0] == len(ROWS) + 1
    finally:
        conn.close()

    _alembic(db_path, "upgrade", "head")
    heads = [line for line in _alembic(db_path, "heads").splitlines() if line.strip()]
    assert len(heads) == 1
