"""Quotation drawings: upload/list/get/delete, image validation, HTML rendering and version copy.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
import io
import sqlite3

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app.models import Quotation, QuotationDrawing
from app.pdf import drawing_data_uris, render_quotation_html
from app.project_files import MAX_IMAGE_BYTES
from app.routers.quotations import (
    create_quotation, delete_quotation_drawing, get_quotation, get_quotation_drawing,
    list_quotation_drawings, upload_quotation_drawing, view_quotation,
)
from app.schemas.schemas import QuotationCreate, QuotationOut
from tests.test_migration import _alembic

# Smallest valid 1x1 PNG.
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
)
TERMS_HEADING = "LED Screen General Rental Terms"
# Quotations made by the fixture carry no terms; give them some so the terms section renders.
TERMS = {"terms_title": "Viziwall - LED Screen General Rental Terms & Conditions", "terms_content": "# 1. Scope\nText."}


def _file(name: str, content: bytes, content_type: str = "image/png") -> UploadFile:
    return UploadFile(filename=name, file=io.BytesIO(content), headers=Headers({"content-type": content_type}))


def _upload(db, quotation_id, user, name="plan.png", content=PNG_BYTES, content_type="image/png"):
    return upload_quotation_drawing(quotation_id, file=_file(name, content, content_type), db=db, current_user=user)


def test_upload_list_get_delete(db, user, make_quotation):
    q = make_quotation()
    # The client claims a different type; the stored type comes from the bytes.
    first = _upload(db, q.id, user, content_type="text/html")
    assert first.filename == "plan.png"
    assert first.content_type == "image/png"
    assert first.size_bytes == len(PNG_BYTES)
    second = _upload(db, q.id, user, name="side.png")
    assert second.sort_order == first.sort_order + 1

    listed = list_quotation_drawings(q.id, db)
    assert [d.id for d in listed] == [first.id, second.id]

    resp = get_quotation_drawing(q.id, first.id, db)
    assert resp.body == PNG_BYTES
    assert resp.media_type == "image/png"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["content-disposition"].startswith("inline")

    other = make_quotation()
    with pytest.raises(HTTPException) as exc:
        get_quotation_drawing(other.id, first.id, db)
    assert exc.value.status_code == 404

    delete_quotation_drawing(q.id, first.id, db)
    db.expire_all()
    assert [d.id for d in list_quotation_drawings(q.id, db)] == [second.id]
    with pytest.raises(HTTPException) as exc:
        get_quotation_drawing(q.id, first.id, db)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("name,content,status", [
    ("notes.txt", b"hello", 400),
    ("fake.png", b"<html><script>alert(1)</script></html>", 400),
    ("drawing.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", 400),
    ("photo.heic", b"\x00\x00\x00\x18ftypheic", 400),
    ("empty.png", b"", 400),
    ("huge.png", PNG_BYTES + b"\x00" * MAX_IMAGE_BYTES, 413),
])
def test_rejected_uploads(db, user, make_quotation, name, content, status):
    q = make_quotation()
    with pytest.raises(HTTPException) as exc:
        _upload(db, q.id, user, name=name, content=content)
    assert exc.value.status_code == status
    assert db.query(QuotationDrawing).filter(QuotationDrawing.quotation_id == q.id).count() == 0


def test_upload_to_missing_quotation_is_404(db, user):
    with pytest.raises(HTTPException) as exc:
        _upload(db, "does-not-exist", user)
    assert exc.value.status_code == 404


def test_other_image_types_detected(db, user, make_quotation):
    q = make_quotation()
    jpg = _upload(db, q.id, user, name="a.jpg", content=b"\xff\xd8\xff\xe0" + b"\x00" * 16)
    gif = _upload(db, q.id, user, name="a.gif", content=b"GIF89a" + b"\x00" * 16)
    webp = _upload(db, q.id, user, name="a.webp", content=b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 8)
    assert (jpg.content_type, gif.content_type, webp.content_type) == ("image/jpeg", "image/gif", "image/webp")


def test_render_html_with_and_without_drawings(db, user, make_quotation):
    q = make_quotation(**TERMS)
    out = QuotationOut.model_validate(get_quotation(q.id, db))

    plain = render_quotation_html(out)
    assert "<h2>Drawings</h2>" not in plain
    assert 'class="drawings"' not in plain
    assert render_quotation_html(out, drawings=[]) == plain

    uri = drawing_data_uris([QuotationDrawing(content_type="image/png", content=PNG_BYTES)])[0]
    assert uri.startswith("data:image/png;base64,")
    html = render_quotation_html(out, drawings=[uri])
    assert f'<img src="{uri}">' in html
    assert html.index("<h2>Drawings</h2>") < html.index(f'<img src="{uri}">') < html.index(TERMS_HEADING)
    # Only the drawings block is added.
    assert html.replace(
        f'<div class="drawings"><h2>Drawings</h2><div class="drawing"><img src="{uri}"></div></div>\n', ""
    ) == plain


def test_view_endpoint_shows_drawings(db, user, make_quotation):
    q = make_quotation(**TERMS)
    _upload(db, q.id, user)
    db.expire_all()
    html = view_quotation(q.id, db).body.decode()
    assert "data:image/png;base64," in html
    assert html.index("<h2>Drawings</h2>") < html.index(TERMS_HEADING)


def test_quote_by_number_shows_drawings(db, user, make_quotation):
    from app.main import view_quotation_by_number

    q = make_quotation(**TERMS)
    q.quote_number = q.quote_number.upper()  # the route looks the number up in upper case
    db.commit()
    _upload(db, q.id, user)
    db.expire_all()
    html = view_quotation_by_number(q.quote_number, db).body.decode()
    assert "data:image/png;base64," in html
    assert html.index("<h2>Drawings</h2>") < html.index(TERMS_HEADING)


def test_new_version_copies_drawings(db, user, make_quotation, customer):
    source = make_quotation()
    _upload(db, source.id, user, name="one.png")
    _upload(db, source.id, user, name="two.png")
    db.expire_all()

    new = create_quotation(
        QuotationCreate(customer_id=customer.id, previous_version_id=source.id, line_items=[]),
        db=db, current_user=user,
    )
    assert new.id != source.id
    db.expire_all()
    copied = db.get(Quotation, new.id).drawings
    assert [(d.filename, d.content, d.content_type, d.size_bytes, d.sort_order) for d in copied] == [
        (d.filename, d.content, d.content_type, d.size_bytes, d.sort_order)
        for d in db.get(Quotation, source.id).drawings
    ]
    assert len(copied) == 2
    assert copied[0].content == PNG_BYTES


def test_migration_creates_drawings_table(tmp_path):
    db_path = tmp_path / "drawings.db"
    _alembic(db_path, "upgrade", "c2e8d4a7f5b3")
    conn = sqlite3.connect(db_path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(quotation_drawings)")}
        assert {"id", "quotation_id", "filename", "content_type", "content", "size_bytes",
                "sort_order", "created_by_id", "created_at"} <= cols
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(quotation_drawings)")}
        assert "ix_quotation_drawings_quotation_id" in indexes
    finally:
        conn.close()
    _alembic(db_path, "downgrade", "a6d3f1c9e8b4")
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='quotation_drawings'"
        ).fetchone() is None
    finally:
        conn.close()
