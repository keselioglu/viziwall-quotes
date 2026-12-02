"""Line item order: the editor's up/down buttons reorder the items and Save sends them with sort_order 0..n-1
in the new order. The update stores that order, reads return it, and the quotation HTML (View / Save PDF)
shows the items in that order inside each category.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
from decimal import Decimal

from app.pdf import render_quotation_html
from app.routers.quotations import create_quotation, get_quotation, update_quotation
from app.schemas.schemas import (
    QuotationCreate, QuotationNotIncludedItemCreate, QuotationOut, QuotationUpdate, QuoteLineItemCreate,
)

A, B, C = "Item-A-7f3q", "Item-B-9k2w", "Item-C-4m8z"
PRICES = {A: ("1", "100"), B: ("2", "250"), C: ("3", "40")}


def _li(description, sort_order):
    quantity, unit_price = PRICES[description]
    return QuoteLineItemCreate(
        description=description, quantity=Decimal(quantity), unit_price=Decimal(unit_price), sort_order=sort_order,
    )


def _order(out):
    return [li.description for li in out.line_items]


def _create(db, customer, user):
    return create_quotation(QuotationCreate(customer_id=customer.id, line_items=[
        _li(A, 0), _li(B, 1), _li(C, 2),
    ]), db, user)


def _reorder(db, quotation_id, descriptions):
    # As the editor sends it: the new array order, with sort_order = position.
    return update_quotation(quotation_id, QuotationUpdate(line_items=[
        _li(description, idx) for idx, description in enumerate(descriptions)
    ]), db)


def test_update_reorders_line_items(db, customer, user):
    q = _create(db, customer, user)
    assert _order(q) == [A, B, C]
    before = QuotationOut.model_validate(q)
    assert before.subtotal == Decimal("720")

    out = _reorder(db, q.id, [C, A, B])
    assert _order(out) == [C, A, B]

    db.expire_all()
    stored = get_quotation(q.id, db)
    assert _order(stored) == [C, A, B]
    assert [li.sort_order for li in stored.line_items] == [0, 1, 2]
    # Each row keeps its own quantity, price and line total; the totals don't change.
    for li in stored.line_items:
        quantity, unit_price = PRICES[li.description]
        assert li.line_total == Decimal(quantity) * Decimal(unit_price)
    after = QuotationOut.model_validate(stored)
    assert (after.subtotal, after.total) == (before.subtotal, before.total)

    # Moving back to the original order works too.
    _reorder(db, q.id, [A, B, C])
    db.expire_all()
    assert _order(get_quotation(q.id, db)) == [A, B, C]


def test_render_follows_line_item_order(db, customer, user):
    q = _create(db, customer, user)
    _reorder(db, q.id, [B, C, A])

    db.expire_all()
    rendered = render_quotation_html(QuotationOut.model_validate(get_quotation(q.id, db)))
    assert rendered.index(B) < rendered.index(C) < rendered.index(A)


def test_update_reorders_not_included_items(db, customer, user):
    q = create_quotation(QuotationCreate(customer_id=customer.id, not_included_items=[
        QuotationNotIncludedItemCreate(name="NI-First", sort_order=0),
        QuotationNotIncludedItemCreate(name="NI-Second", sort_order=1),
    ]), db, user)

    update_quotation(q.id, QuotationUpdate(not_included_items=[
        QuotationNotIncludedItemCreate(name="NI-Second", sort_order=0),
        QuotationNotIncludedItemCreate(name="NI-First", sort_order=1),
    ]), db)

    db.expire_all()
    stored = get_quotation(q.id, db)
    assert [i.name for i in stored.not_included_items] == ["NI-Second", "NI-First"]
    rendered = render_quotation_html(QuotationOut.model_validate(stored))
    assert rendered.index("NI-Second") < rendered.index("NI-First")
