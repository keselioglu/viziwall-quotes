"""Version numbering: the original keeps its plain number, its first new version is <base>-V1, then
<base>-V2, -V3, ... (highest existing version + 1, whichever quotation the copy is made from).
Legacy imported numbers with a lowercase "-v<n>" count as versions; new numbers use an uppercase V.

The router functions are called directly (no TestClient, so no httpx dependency). The test DB is shared
across the session, so every base number is unique.
"""
import uuid

import pytest

from app.models import Quotation, QuoteStatus
from app.quote_numbering import base_quote_number, generate_version_number
from app.routers.quotations import create_quotation, list_quotation_versions
from app.schemas.schemas import QuotationCreate


def _base(prefix: str = "VT-") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8].upper()}"


@pytest.fixture
def numbered(db, make_quotation):
    """Factory: numbered("VT-1234ABCD-V2") makes a quotation with exactly that number."""
    def _make(number, **kwargs):
        q = make_quotation(**kwargs)
        q.quote_number = number
        db.commit()
        return q
    return _make


def test_first_version_is_v1(db, numbered):
    base = _base()
    numbered(base)
    assert generate_version_number(db, base) == f"{base}-V1"


def test_next_version_is_highest_plus_one_from_base_or_any_version(db, numbered):
    base = _base()
    numbered(base)
    numbered(f"{base}-V1")
    assert generate_version_number(db, base) == f"{base}-V2"
    assert generate_version_number(db, f"{base}-V1") == f"{base}-V2"

    numbered(f"{base}-V2")
    assert generate_version_number(db, f"{base}-V1") == f"{base}-V3"
    assert generate_version_number(db, base) == f"{base}-V3"


def test_old_scheme_v2_without_v1_gets_v3(db, numbered):
    # Versions made before this change started at -V2; no number is reused and V1 is not backfilled.
    base = _base()
    numbered(base)
    numbered(f"{base}-V2")
    assert generate_version_number(db, base) == f"{base}-V3"
    assert generate_version_number(db, f"{base}-V2") == f"{base}-V3"


def test_lowercase_legacy_versions_count(db, numbered):
    base = _base()
    original = numbered(base)
    numbered(f"{base}-v2")
    numbered(f"{base}-v4")
    assert base_quote_number("X-v3") == "X"
    assert base_quote_number(f"{base}-v4") == base
    assert generate_version_number(db, f"{base}-v4") == f"{base}-V5"  # uppercase V for new numbers
    assert generate_version_number(db, base) == f"{base}-V5"
    assert {q.quote_number for q in list_quotation_versions(original.id, db)} == {base, f"{base}-v2", f"{base}-v4"}


def test_other_bases_are_ignored(db, numbered):
    stem = _base()
    numbered(f"{stem}-1")
    numbered(f"{stem}-12")
    numbered(f"{stem}-12-V5")
    assert generate_version_number(db, f"{stem}-1") == f"{stem}-1-V1"

    # "_" is a LIKE wildcard: "VT_X..." matches "VTxX...-V8" in SQL, but it is another base.
    under = _base("VT_")
    numbered(under)
    numbered(f"VTx{under[3:]}-V8")
    assert generate_version_number(db, under) == f"{under}-V1"


def test_new_version_through_create_quotation(db, user, customer, make_quotation):
    source = make_quotation(status=QuoteStatus.sent)
    base = source.quote_number

    v1 = create_quotation(
        QuotationCreate(customer_id=customer.id, previous_version_id=source.id, line_items=[]),
        db=db, current_user=user,
    )
    assert v1.quote_number == f"{base}-V1"
    assert v1.previous_version_id == source.id
    db.expire_all()
    assert db.get(Quotation, source.id).status == QuoteStatus.superseded

    v2 = create_quotation(
        QuotationCreate(customer_id=customer.id, previous_version_id=v1.id, line_items=[]),
        db=db, current_user=user,
    )
    assert v2.quote_number == f"{base}-V2"
    db.expire_all()
    assert db.get(Quotation, v1.id).status == QuoteStatus.superseded

    expected = {base, f"{base}-V1", f"{base}-V2"}
    assert {q.quote_number for q in list_quotation_versions(source.id, db)} == expected
    assert {q.quote_number for q in list_quotation_versions(v2.id, db)} == expected
