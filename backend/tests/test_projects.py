"""Project year / remaining payment: default year on approve, PATCH /projects/{id}, PUT /quotations/{id}.

The router functions are called directly (no TestClient, so no httpx dependency).
"""
import io
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app.models import Quotation, QuoteStatus
from app.routers.projects import get_project, list_projects, update_project
from app.routers.quotations import approve_quotation, update_quotation
from app.schemas.schemas import ProjectUpdate, QuotationUpdate


def _proof() -> UploadFile:
    return UploadFile(filename="proof.pdf", file=io.BytesIO(b"%PDF-1.4 test"))


def _approve(db, quotation_id, user):
    # The PDF snapshot after the approval commit is best effort; it may fail without WeasyPrint.
    approve_quotation(quotation_id, file=_proof(), note=None, db=db, current_user=user)
    db.expire_all()
    return db.get(Quotation, quotation_id)


def test_approve_sets_current_year(db, user, make_quotation):
    q = make_quotation(status=QuoteStatus.waiting)
    approved = _approve(db, q.id, user)
    assert approved.status == QuoteStatus.approved
    assert approved.project_year == date.today().year


def test_approve_keeps_existing_year(db, user, make_quotation):
    q = make_quotation(status=QuoteStatus.waiting, project_year=2025)
    approved = _approve(db, q.id, user)
    assert approved.project_year == 2025


def test_patch_sets_and_clears_fields(db, make_quotation):
    q = make_quotation(status=QuoteStatus.approved)

    out = update_project(q.id, ProjectUpdate(project_year=2024, remaining_payment_amount=Decimal("1500.50")), db)
    assert out["project_year"] == 2024
    assert out["remaining_payment_amount"] == Decimal("1500.50")

    db.expire_all()
    detail = get_project(q.id, db)
    assert detail["project_year"] == 2024
    assert detail["remaining_payment_amount"] == Decimal("1500.50")
    summary = next(s for s in list_projects(db) if s["id"] == q.id)
    assert summary["project_year"] == 2024
    assert summary["remaining_payment_amount"] == Decimal("1500.50")

    # Only the sent field changes.
    update_project(q.id, ProjectUpdate(remaining_payment_amount=0), db)
    db.expire_all()
    detail = get_project(q.id, db)
    assert detail["project_year"] == 2024
    assert detail["remaining_payment_amount"] == Decimal("0")

    # An explicit null clears.
    update_project(q.id, ProjectUpdate(project_year=None, remaining_payment_amount=None), db)
    db.expire_all()
    detail = get_project(q.id, db)
    assert detail["project_year"] is None
    assert detail["remaining_payment_amount"] is None


def test_patch_non_approved_is_404(db, make_quotation):
    q = make_quotation(status=QuoteStatus.waiting)
    with pytest.raises(HTTPException) as exc:
        update_project(q.id, ProjectUpdate(project_year=2026), db)
    assert exc.value.status_code == 404
    db.expire_all()
    assert db.get(Quotation, q.id).project_year is None

    with pytest.raises(HTTPException) as exc:
        update_project("missing-id", ProjectUpdate(project_year=2026), db)
    assert exc.value.status_code == 404


def test_project_update_validation():
    with pytest.raises(ValidationError):
        ProjectUpdate(remaining_payment_amount=-1)
    with pytest.raises(ValidationError):
        ProjectUpdate(project_year=1999)
    with pytest.raises(ValidationError):
        ProjectUpdate(project_year=2101)
    assert ProjectUpdate(project_year=2000, remaining_payment_amount=0).project_year == 2000


def test_put_quotation_persists_and_keeps_fields(db, make_quotation):
    q = make_quotation(status=QuoteStatus.approved)

    out = update_quotation(q.id, QuotationUpdate(project_year=2027, remaining_payment_amount=100), db)
    assert out.project_year == 2027
    assert out.remaining_payment_amount == Decimal("100")

    # The editor never sends these fields: a PUT without them leaves them unchanged.
    update_quotation(q.id, QuotationUpdate(event_name="Renamed"), db)
    db.expire_all()
    stored = db.get(Quotation, q.id)
    assert stored.event_name == "Renamed"
    assert stored.project_year == 2027
    assert stored.remaining_payment_amount == Decimal("100")


def test_marked_done_defaults_to_false(db, make_quotation):
    q = make_quotation(status=QuoteStatus.approved)
    db.expire_all()
    assert db.get(Quotation, q.id).marked_done is False
    detail = get_project(q.id, db)
    assert detail["marked_done"] is False
    assert detail["is_done"] is False  # no documents uploaded
    summary = next(s for s in list_projects(db) if s["id"] == q.id)
    assert summary["marked_done"] is False
    assert summary["is_done"] is False


def test_marked_done_makes_project_done_with_missing_steps(db, make_quotation):
    q = make_quotation(status=QuoteStatus.approved, marked_done=True)
    detail = get_project(q.id, db)
    assert detail["marked_done"] is True
    assert detail["is_done"] is True
    # Step states and counts still come from the documents.
    assert detail["done_count"] < detail["required_count"]
    assert any(s["state"] == "missing" for s in detail["steps"])
    summary = next(s for s in list_projects(db) if s["id"] == q.id)
    assert summary["is_done"] is True


def test_moved_to_past_defaults_to_false_and_is_listed(db, make_quotation):
    # A project finished from now on is not moved: the Done list shows it.
    new = make_quotation(status=QuoteStatus.approved, marked_done=True)
    # Moved once by migration a7c3e9d2f5b8: still listed (Past projects), still done, flagged.
    moved = make_quotation(status=QuoteStatus.approved, marked_done=True, moved_to_past=True)
    db.expire_all()
    assert db.get(Quotation, new.id).moved_to_past is False

    summaries = {s["id"]: s for s in list_projects(db)}
    assert summaries[new.id]["moved_to_past"] is False
    assert summaries[new.id]["is_done"] is True
    assert summaries[moved.id]["moved_to_past"] is True
    assert summaries[moved.id]["is_done"] is True
    assert get_project(moved.id, db)["moved_to_past"] is True


def test_patch_marked_done_switches_state(db, make_quotation):
    q = make_quotation(status=QuoteStatus.approved, project_year=2026)

    out = update_project(q.id, ProjectUpdate(marked_done=True), db)
    assert out["marked_done"] is True
    assert out["is_done"] is True
    db.expire_all()
    stored = db.get(Quotation, q.id)
    assert stored.marked_done is True
    assert stored.project_year == 2026  # other fields untouched

    out = update_project(q.id, ProjectUpdate(marked_done=False), db)
    assert out["marked_done"] is False
    assert out["is_done"] is False  # back to the document-based state
    db.expire_all()
    assert db.get(Quotation, q.id).marked_done is False


def test_patch_marked_done_null_is_rejected():
    with pytest.raises(ValidationError):
        ProjectUpdate(marked_done=None)
    with pytest.raises(ValidationError):
        ProjectUpdate.model_validate({"marked_done": None})
    assert "marked_done" not in ProjectUpdate(project_year=2026).model_dump(exclude_unset=True)
