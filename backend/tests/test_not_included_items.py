"""Not Included items & services: /not-included-items CRUD, per-quotation copies on create/update,
and the 'Not Included' section of the quotation HTML.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
import re
import sqlite3

import pytest
from fastapi import HTTPException

from app import pdf
from app.models import NotIncludedItem, QuotationNotIncludedItem
from app.pdf import render_quotation_html
from app.routers.not_included_items import (
    create_not_included_item, delete_not_included_item, get_not_included_item, list_not_included_items,
    update_not_included_item,
)
from app.routers.quotations import create_quotation, get_quotation, update_quotation
from app.schemas.schemas import (
    NotIncludedItemCreate, NotIncludedItemUpdate, QuotationCreate, QuotationNotIncludedItemCreate, QuotationOut,
    QuotationUpdate,
)
from tests.test_migration import _alembic, _columns

PREV_REVISION = "d5a8f2c6e9b4"
NEW_REVISION = "e6b3c9f1a4d7"


@pytest.fixture
def clean(db):
    db.query(QuotationNotIncludedItem).delete()
    db.query(NotIncludedItem).delete()
    db.commit()


def _new(db, name="Item", description=None, is_active=True):
    return create_not_included_item(NotIncludedItemCreate(name=name, description=description, is_active=is_active), db)


def _copies(out):
    return [(i.item_id, i.name, i.description) for i in out.not_included_items]


def _nii(name, description=None, item_id=None, sort_order=0):
    return QuotationNotIncludedItemCreate(item_id=item_id, name=name, description=description, sort_order=sort_order)


# --- CRUD ---

def test_create_list_order_and_get(db, clean):
    b = _new(db, name="  Power supply  ", description="Electricity on site")
    a = _new(db, name="Hanging")
    assert b.name == "Power supply" and b.description == "Electricity on site" and b.is_active is True
    assert a.sort_order == b.sort_order + 10
    assert [i.id for i in list_not_included_items(db=db)] == [b.id, a.id]

    # Same sort_order falls back to name.
    update_not_included_item(a.id, NotIncludedItemUpdate(sort_order=b.sort_order), db)
    assert [i.id for i in list_not_included_items(db=db)] == [a.id, b.id]

    assert get_not_included_item(a.id, db).name == "Hanging"
    with pytest.raises(HTTPException) as exc:
        get_not_included_item("missing", db)
    assert exc.value.status_code == 404


def test_include_inactive_filter(db, clean):
    active = _new(db, name="Active")
    inactive = _new(db, name="Inactive", is_active=False)
    assert [i.id for i in list_not_included_items(db=db)] == [active.id]
    assert [i.id for i in list_not_included_items(include_inactive=True, db=db)] == [active.id, inactive.id]

    update_not_included_item(active.id, NotIncludedItemUpdate(is_active=False), db)
    assert list_not_included_items(db=db) == []


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_is_422(db, clean, name):
    with pytest.raises(HTTPException) as exc:
        _new(db, name=name)
    assert exc.value.status_code == 422

    item = _new(db, name="Ok")
    with pytest.raises(HTTPException) as exc:
        update_not_included_item(item.id, NotIncludedItemUpdate(name=name), db)
    assert exc.value.status_code == 422
    db.rollback()
    assert get_not_included_item(item.id, db).name == "Ok"


def test_partial_update(db, clean):
    item = _new(db, name="Name", description="Desc")
    out = update_not_included_item(item.id, NotIncludedItemUpdate(name=" New "), db)
    assert out.name == "New" and out.description == "Desc" and out.is_active is True
    out = update_not_included_item(item.id, NotIncludedItemUpdate(description=None), db)
    assert out.description is None and out.name == "New"
    with pytest.raises(HTTPException) as exc:
        update_not_included_item("missing", NotIncludedItemUpdate(name="x"), db)
    assert exc.value.status_code == 404


def test_delete(db, clean):
    item = _new(db)
    response = delete_not_included_item(item.id, db)
    assert response.status_code == 204
    db.expire_all()
    assert db.get(NotIncludedItem, item.id) is None
    with pytest.raises(HTTPException) as exc:
        delete_not_included_item(item.id, db)
    assert exc.value.status_code == 404


# --- quotations ---

def test_create_quotation_stores_copies_in_order(db, clean, customer, user):
    item = _new(db, name="Power", description="On-site power")
    out = create_quotation(QuotationCreate(customer_id=customer.id, not_included_items=[
        _nii("Power", "On-site power", item_id=item.id),
        _nii("Custom row"),
        _nii("Hanging", "Rigging by organizer"),
    ]), db, user)
    assert _copies(out) == [
        (item.id, "Power", "On-site power"), (None, "Custom row", None), (None, "Hanging", "Rigging by organizer"),
    ]
    assert [i.sort_order for i in out.not_included_items] == [0, 1, 2]
    dumped = QuotationOut.model_validate(out).model_dump()["not_included_items"]
    assert set(dumped[0]) == {"id", "item_id", "name", "description", "sort_order"}

    db.expire_all()
    assert _copies(get_quotation(out.id, db)) == _copies(out)

    # Without the field a quotation has no items.
    plain = create_quotation(QuotationCreate(customer_id=customer.id), db, user)
    assert plain.not_included_items == []


def test_update_keeps_clears_and_replaces(db, clean, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id, not_included_items=[_nii("A"), _nii("B")]), db, user)

    out = update_quotation(q.id, QuotationUpdate(notes="Changed"), db)
    assert out.notes == "Changed" and _copies(out) == [(None, "A", None), (None, "B", None)]

    out = update_quotation(q.id, QuotationUpdate(not_included_items=[_nii("C", "c"), _nii("A")]), db)
    assert _copies(out) == [(None, "C", "c"), (None, "A", None)]
    db.expire_all()
    assert db.query(QuotationNotIncludedItem).filter_by(quotation_id=q.id).count() == 2

    out = update_quotation(q.id, QuotationUpdate(not_included_items=[]), db)
    assert out.not_included_items == []
    assert db.query(QuotationNotIncludedItem).filter_by(quotation_id=q.id).count() == 0


def test_list_item_changes_do_not_touch_quotation_copies(db, clean, customer, user):
    keep = _new(db, name="Keep", description="original")
    gone = _new(db, name="Gone", description="bye")
    q = create_quotation(QuotationCreate(customer_id=customer.id, not_included_items=[
        _nii(keep.name, keep.description, item_id=keep.id), _nii(gone.name, gone.description, item_id=gone.id),
    ]), db, user)

    update_not_included_item(keep.id, NotIncludedItemUpdate(name="Renamed", description="edited", is_active=False), db)
    delete_not_included_item(gone.id, db)
    db.expire_all()
    assert _copies(get_quotation(q.id, db)) == [(keep.id, "Keep", "original"), (gone.id, "Gone", "bye")]


# --- rendering ---

def _render(db, quotation_id):
    db.expire_all()
    return render_quotation_html(QuotationOut.model_validate(get_quotation(quotation_id, db)))


def _section(rendered: str) -> str | None:
    match = re.search(r'<div class="not-included">.*?</div>', rendered, re.S)
    return match.group(0) if match else None


def test_render_section_with_items_and_escaping(db, clean, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id, notes="My notes", not_included_items=[
        _nii("Power <b>supply</b>", "Organizer & venue <script>x</script>"),
        _nii("Hanging"),
    ]), db, user)
    rendered = _render(db, q.id)
    section = _section(rendered)
    assert section is not None
    assert "<h3>Not Included</h3>" in section
    assert ("<li><strong>Power &lt;b&gt;supply&lt;/b&gt;</strong> – "
            "Organizer &amp; venue &lt;script&gt;x&lt;/script&gt;</li>") in section
    assert "<li><strong>Hanging</strong></li>" in section
    assert "<script>" not in section
    # After the totals, before the notes.
    assert rendered.index('<div class="totals">') < rendered.index(section) < rendered.index('<div class="notes">')


def test_render_without_items_matches_old_template(db, clean, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id, notes="My notes"), db, user)
    rendered = _render(db, q.id)
    assert _section(rendered) is None and "Not Included" not in rendered

    # The template without the new block renders the same HTML apart from the added CSS rules.
    source = (pdf.TEMPLATES_DIR / "quotation.html").read_text(encoding="utf-8")
    block = re.search(r"\{% if quotation\.not_included_items %\}.*?</div>\{% endif %\}", source, re.S).group(0)
    old_source = source.replace(block, "")
    css = [line + "\n" for line in source.splitlines() if line.strip().startswith(".not-included")]
    assert len(css) == 4
    for line in css:
        old_source = old_source.replace(line, "")
    original = pdf._env.get_template
    pdf._env.get_template = lambda name: pdf._env.from_string(old_source)
    try:
        old_rendered = _render(db, q.id)
    finally:
        pdf._env.get_template = original
    new_without_css = rendered
    for line in css:
        new_without_css = new_without_css.replace(line, "")
    assert new_without_css == old_rendered


# --- migration ---

def test_migration_creates_and_drops_tables(tmp_path):
    db_path = tmp_path / "migration.db"
    # Upgrade to this migration, not "head": later migrations must not break this test.
    _alembic(db_path, "upgrade", NEW_REVISION)
    conn = sqlite3.connect(db_path)
    try:
        assert set(_columns(conn, "not_included_items")) == {
            "id", "name", "description", "is_active", "sort_order", "created_at", "updated_at",
        }
        assert set(_columns(conn, "quotation_not_included_items")) == {
            "id", "quotation_id", "item_id", "name", "description", "sort_order",
        }
        indexes = [row[1] for row in conn.execute("PRAGMA index_list(quotation_not_included_items)")]
        assert "ix_quotation_not_included_items_quotation_id" in indexes
        fks = [(row[2], row[3]) for row in conn.execute("PRAGMA foreign_key_list(quotation_not_included_items)")]
        assert fks == [("quotations", "quotation_id")]
        assert conn.execute("SELECT COUNT(*) FROM not_included_items").fetchone()[0] == 0
        # Server defaults for rows inserted outside the ORM.
        conn.execute("INSERT INTO not_included_items (id, name, created_at, updated_at) "
                     "VALUES ('i1', 'X', '2026-01-01', '2026-01-01')")
        assert conn.execute("SELECT is_active, sort_order FROM not_included_items").fetchone() == (1, 0)
        conn.rollback()
    finally:
        conn.close()
    heads = [line for line in _alembic(db_path, "heads").splitlines() if line.strip()]
    assert len(heads) == 1

    _alembic(db_path, "downgrade", "-1")
    conn = sqlite3.connect(db_path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "not_included_items" not in tables and "quotation_not_included_items" not in tables
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert version == PREV_REVISION
    finally:
        conn.close()

    _alembic(db_path, "upgrade", "head")
    conn = sqlite3.connect(db_path)
    try:
        assert "item_id" in _columns(conn, "quotation_not_included_items")
    finally:
        conn.close()
