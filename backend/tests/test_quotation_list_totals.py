"""Quotations list totals: subtotal, net_total (after discount, before tax) and total match the detail.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
from decimal import Decimal

from app.models import QuoteLineItem
from app.routers.quotations import get_quotation, list_quotations
from app.schemas.schemas import QuotationListOut, QuotationOut


def _add_items(db, quotation, *items):
    for i, (qty, price) in enumerate(items):
        db.add(QuoteLineItem(
            quotation_id=quotation.id, description=f"Item {i}",
            quantity=Decimal(qty), unit_price=Decimal(price), sort_order=i,
        ))
    db.commit()
    db.expire_all()


def _list_item(db, quotation_id) -> QuotationListOut:
    row = next(q for q in list_quotations(db=db) if q.id == quotation_id)
    return QuotationListOut.model_validate(row)


def test_net_total_subtracts_discount_before_tax(db, make_quotation):
    q = make_quotation(tax_rate_percent=Decimal("20"), discount_amount=Decimal("100"))
    _add_items(db, q, ("2", "500"), ("1", "250"))

    out = _list_item(db, q.id)
    dumped = out.model_dump()
    assert dumped["discount_amount"] == Decimal("100")
    assert dumped["subtotal"] == Decimal("1250")
    assert dumped["net_total"] == Decimal("1150")
    assert dumped["total"] == Decimal("1380")


def test_net_total_without_discount_equals_subtotal(db, make_quotation):
    q = make_quotation(tax_rate_percent=Decimal("20"))
    _add_items(db, q, ("3", "100"))

    out = _list_item(db, q.id)
    assert out.net_total == out.subtotal == Decimal("300")
    assert out.total == Decimal("360")


def test_historical_quote_uses_recorded_total(db, make_quotation):
    q = make_quotation(tax_rate_percent=Decimal("20"), historical_total_amount=Decimal("4321.50"))

    out = _list_item(db, q.id)
    assert out.subtotal == Decimal("0")
    assert out.net_total == out.total == Decimal("4321.50")


def test_list_total_matches_detail_total(db, make_quotation):
    q = make_quotation(tax_rate_percent=Decimal("18"), discount_amount=Decimal("75.25"))
    _add_items(db, q, ("1.5", "333.33"), ("4", "12.10"))

    listed = _list_item(db, q.id)
    detail = QuotationOut.model_validate(get_quotation(q.id, db=db))
    assert listed.total == detail.total
    assert listed.subtotal == detail.subtotal
    assert listed.net_total == detail.subtotal - detail.discount_amount
