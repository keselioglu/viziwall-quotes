"""Terms & Conditions: parse_terms markup, /terms-templates CRUD rules, default terms on new quotations,
per-quotation snapshot, and rendering in the quotation HTML.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
import html
import importlib.util
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.models import Quotation, TermsTemplate
from app.pdf import parse_terms, render_quotation_html
from app.routers.quotations import create_quotation, get_quotation, update_quotation
from app.routers.terms_templates import (
    create_terms_template, delete_terms_template, get_terms_template, list_terms_templates, update_terms_template,
)
from app.schemas.schemas import (
    QuotationCreate, QuotationOut, QuotationUpdate, TermsTemplateCreate, TermsTemplateUpdate,
)

TESTS_DIR = Path(__file__).resolve().parent
MIGRATION_PATH = (
    TESTS_DIR.parent / "alembic" / "versions" / "b9c4e2a7d5f3_add_terms_templates_and_quotation_terms.py"
)


def _seed_module():
    spec = importlib.util.spec_from_file_location("terms_migration", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SEED = _seed_module()


@pytest.fixture
def default_template(db):
    """A clean terms_templates table holding only the seeded default (as after the migration)."""
    db.query(TermsTemplate).delete()
    db.commit()
    t = TermsTemplate(id=SEED.SEED_ID, name=SEED.SEED_NAME, title=SEED.SEED_TITLE, content=SEED.SEED_CONTENT,
                      is_default=True, sort_order=0)
    db.add(t)
    db.commit()
    return t


def _new(db, name="Other", title="Other terms", content="# A\ntext", is_default=False):
    return create_terms_template(TermsTemplateCreate(name=name, title=title, content=content, is_default=is_default), db)


def _defaults(db):
    db.expire_all()
    return [t.id for t in db.query(TermsTemplate).filter(TermsTemplate.is_default.is_(True))]


# --- parse_terms ---

def test_parse_terms_blocks():
    content = (
        "# 1. Heading\n"
        "First line\n"
        "second line\n"
        "\n"
        "Another paragraph\n"
        "- one\n"
        "- two\n"
        "\n"
        "- three\n"
        "# 2. Next\n"
        "  - indented bullet  \n"
    )
    assert parse_terms(content) == [
        {"type": "heading", "text": "1. Heading"},
        {"type": "paragraph", "text": "First line second line"},
        {"type": "paragraph", "text": "Another paragraph"},
        {"type": "list", "items": ["one", "two"]},
        {"type": "list", "items": ["three"]},
        {"type": "heading", "text": "2. Next"},
        {"type": "list", "items": ["indented bullet"]},
    ]


def test_parse_terms_empty_and_crlf():
    assert parse_terms(None) == []
    assert parse_terms("") == []
    assert parse_terms("\n  \n") == []
    assert parse_terms("# H\r\n- a\r\n- b\r\n") == [
        {"type": "heading", "text": "H"}, {"type": "list", "items": ["a", "b"]},
    ]
    # '#' or '-' without a following space is ordinary text.
    assert parse_terms("#hashtag\n-5% off") == [{"type": "paragraph", "text": "#hashtag -5% off"}]


# --- CRUD ---

def test_list_default_first_then_sort_order(db, default_template):
    b = _new(db, name="B")
    a = _new(db, name="A")
    ids = [t.id for t in list_terms_templates(db)]
    assert ids == [default_template.id, b.id, a.id]  # b got the lower sort_order
    assert get_terms_template(a.id, db).name == "A"
    with pytest.raises(HTTPException) as exc:
        get_terms_template("missing", db)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("name,title", [("", "T"), ("  ", "T"), ("N", ""), ("N", "   ")])
def test_create_requires_name_and_title(db, default_template, name, title):
    with pytest.raises(HTTPException) as exc:
        _new(db, name=name, title=title)
    assert exc.value.status_code == 422


def test_create_default_clears_others(db, default_template):
    plain = _new(db)
    assert plain.is_default is False
    assert _defaults(db) == [default_template.id]

    new_default = _new(db, name="New default", is_default=True)
    assert _defaults(db) == [new_default.id]


def test_update_and_default_rules(db, default_template):
    other = _new(db)
    out = update_terms_template(other.id, TermsTemplateUpdate(name="Renamed", content="# X"), db)
    assert out.name == "Renamed" and out.content == "# X" and out.title == "Other terms"

    with pytest.raises(HTTPException) as exc:
        update_terms_template(other.id, TermsTemplateUpdate(title=" "), db)
    assert exc.value.status_code == 422

    # Unsetting the current default is refused.
    with pytest.raises(HTTPException) as exc:
        update_terms_template(default_template.id, TermsTemplateUpdate(is_default=False), db)
    assert exc.value.status_code == 409
    assert "choose another default instead" in exc.value.detail
    db.rollback()
    assert _defaults(db) == [default_template.id]

    # is_default=False on a non-default is a no-op.
    update_terms_template(other.id, TermsTemplateUpdate(is_default=False), db)
    assert _defaults(db) == [default_template.id]

    # Making another one the default moves the flag.
    update_terms_template(other.id, TermsTemplateUpdate(is_default=True), db)
    assert _defaults(db) == [other.id]


def test_delete_rules(db, default_template, make_quotation):
    # The only template cannot be deleted.
    with pytest.raises(HTTPException) as exc:
        delete_terms_template(default_template.id, db)
    assert exc.value.status_code == 409

    other = _new(db)
    # The default cannot be deleted either.
    with pytest.raises(HTTPException) as exc:
        delete_terms_template(default_template.id, db)
    assert exc.value.status_code == 409

    q = make_quotation(terms_template_id=other.id, terms_title="Other terms", terms_content="# A\ntext")
    response = delete_terms_template(other.id, db)
    assert response.status_code == 204
    db.expire_all()
    assert db.get(TermsTemplate, other.id) is None
    q = db.get(Quotation, q.id)
    assert q.terms_template_id is None
    assert q.terms_title == "Other terms" and q.terms_content == "# A\ntext"

    with pytest.raises(HTTPException) as exc:
        delete_terms_template("missing", db)
    assert exc.value.status_code == 404


# --- quotations ---

def test_create_quotation_copies_default_terms(db, default_template, customer, user):
    out = create_quotation(QuotationCreate(customer_id=customer.id), db, user)
    assert out.terms_template_id == default_template.id
    assert out.terms_title == SEED.SEED_TITLE
    assert out.terms_content == SEED.SEED_CONTENT


def test_create_quotation_keeps_sent_terms(db, default_template, customer, user):
    out = create_quotation(QuotationCreate(customer_id=customer.id, terms_title="Mine", terms_content="# Own"), db, user)
    assert out.terms_title == "Mine" and out.terms_content == "# Own" and out.terms_template_id is None

    # Explicit null / empty content means "no terms" and is kept.
    out = create_quotation(QuotationCreate(customer_id=customer.id, terms_content=None), db, user)
    assert out.terms_content is None and out.terms_title is None
    out = create_quotation(QuotationCreate(customer_id=customer.id, terms_content=""), db, user)
    assert out.terms_content == ""


def test_editing_template_does_not_change_quotation(db, default_template, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id), db, user)
    update_terms_template(default_template.id, TermsTemplateUpdate(title="Changed", content="# Changed"), db)
    db.expire_all()
    q = get_quotation(q.id, db)
    assert q.terms_title == SEED.SEED_TITLE
    assert q.terms_content == SEED.SEED_CONTENT


def test_update_quotation_terms(db, default_template, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id), db, user)
    out = update_quotation(q.id, QuotationUpdate(terms_title="Edited", terms_content="# Edited"), db)
    assert out.terms_title == "Edited" and out.terms_content == "# Edited"
    assert out.terms_template_id == default_template.id


# --- rendering ---

def _render(db, quotation_id):
    db.expire_all()
    return render_quotation_html(QuotationOut.model_validate(get_quotation(quotation_id, db)))


def _terms_section(rendered: str) -> str | None:
    match = re.search(r'<div class="terms">.*?</div>', rendered, re.S)
    return match.group(0) if match else None


def test_render_uses_quotation_terms_and_escapes(db, default_template, customer, user):
    q = create_quotation(QuotationCreate(
        customer_id=customer.id,
        terms_title="My <b>Terms</b> & Co",
        terms_content="# Section <script>alert(1)</script>\nSome text\n- bullet one\n- bullet <i>two</i>",
    ), db, user)
    section = _terms_section(_render(db, q.id))
    assert section is not None
    assert "<h2>My &lt;b&gt;Terms&lt;/b&gt; &amp; Co</h2>" in section
    assert "<h3>Section &lt;script&gt;alert(1)&lt;/script&gt;</h3>" in section
    assert "<p>Some text</p>" in section
    assert "<li>bullet one</li>" in section
    assert "<li>bullet &lt;i&gt;two&lt;/i&gt;</li>" in section
    assert "<script>" not in section
    assert SEED.SEED_TITLE not in section


@pytest.mark.parametrize("content", [None, "", "  \n "])
def test_no_terms_section_without_content(db, default_template, customer, user, content):
    q = create_quotation(QuotationCreate(customer_id=customer.id, terms_title="T", terms_content=content), db, user)
    rendered = _render(db, q.id)
    assert '<div class="terms">' not in rendered


class _TermsStructure(HTMLParser):
    """Sequence of (tag, normalized text) for the h2/h3/p/li elements plus 'ul' markers."""
    TEXT_TAGS = {"h2", "h3", "p", "li"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[tuple[str, str]] = []
        self._tag = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "ul":
            self.items.append(("ul", ""))
        elif tag in self.TEXT_TAGS:
            self._tag, self._text = tag, []

    def handle_endtag(self, tag):
        if tag == self._tag:
            self.items.append((tag, " ".join("".join(self._text).split())))
            self._tag = None

    def handle_data(self, data):
        if self._tag:
            self._text.append(data)


def _structure(fragment: str) -> list[tuple[str, str]]:
    parser = _TermsStructure()
    parser.feed(fragment)
    return parser.items


def test_seeded_default_renders_like_old_hardcoded_block(db, default_template, customer, user):
    old_block = (TESTS_DIR / "fixtures" / "old_terms_block.html").read_text(encoding="utf-8")
    q = create_quotation(QuotationCreate(customer_id=customer.id), db, user)
    section = _terms_section(_render(db, q.id))
    assert section is not None
    expected = _structure(old_block)
    assert len([tag for tag, _ in expected if tag == "h3"]) == 11
    assert _structure(section) == expected
    # Entities became real characters in the seed.
    assert "–" in SEED.SEED_TITLE and "’" in SEED.SEED_CONTENT
    assert "&ndash;" not in SEED.SEED_CONTENT + SEED.SEED_TITLE and "&amp;" not in SEED.SEED_CONTENT
    assert html.unescape(SEED.SEED_CONTENT) == SEED.SEED_CONTENT
