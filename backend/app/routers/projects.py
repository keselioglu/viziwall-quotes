"""Approved projects: quotations with status=approved plus their project documents.

Each project has a fixed list of document steps (see _build_steps). File bytes live in
project_documents.content / quotation_pdfs.content and are only ever loaded by the download endpoint.
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, load_only

from app.auth import get_current_user
from app.database import get_db
from app.models import ProjectDocType, ProjectDocument, Quotation, QuotationPdf, QuoteStatus, User
from app.project_files import attachment_disposition, read_validated_upload
from app.routers.quotations import _ensure_quotation_exists, _pdf_metadata_query, _with_relations
from app.schemas.schemas import ProjectDetailOut, ProjectDocumentOut, ProjectSummaryOut, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["projects"], dependencies=[Depends(get_current_user)])

QUOTATION_PDF_STEP = "quotation_pdf"
ADVANCE_STEPS = {ProjectDocType.advance_invoice.value, ProjectDocType.advance_payment_proof.value}

# Steps in display order: (key, label)
STEPS = [
    (QUOTATION_PDF_STEP, "Quotation PDF"),
    (ProjectDocType.approval_proof.value, "Approval proof"),
    (ProjectDocType.advance_invoice.value, "Advance payment invoice"),
    (ProjectDocType.advance_payment_proof.value, "Advance payment proof"),
    (ProjectDocType.final_invoice.value, "Final invoice"),
    (ProjectDocType.final_payment_proof.value, "Final payment proof"),
]


def _document_metadata_query(db: Session):
    """Query on ProjectDocument that never loads the (large) content column."""
    return db.query(ProjectDocument).options(
        load_only(
            ProjectDocument.id, ProjectDocument.quotation_id, ProjectDocument.doc_type,
            ProjectDocument.filename, ProjectDocument.content_type, ProjectDocument.size_bytes,
            ProjectDocument.note, ProjectDocument.created_by_id, ProjectDocument.created_at,
        ),
        joinedload(ProjectDocument.created_by),
    )


def _build_summaries(db: Session, quotations: list[Quotation]) -> list[dict]:
    """Project summary (steps, counts, done state) for each quotation, using GROUP BY count queries
    and never touching the content columns. The single place where the step rules live."""
    ids = [q.id for q in quotations]
    pdf_counts: dict[str, int] = {}
    doc_counts: dict[tuple[str, str], int] = {}
    approved_at: dict[str, object] = {}
    if ids:
        pdf_counts = dict(
            db.query(QuotationPdf.quotation_id, func.count(QuotationPdf.id))
            .filter(QuotationPdf.quotation_id.in_(ids))
            .group_by(QuotationPdf.quotation_id)
            .all()
        )
        rows = (
            db.query(
                ProjectDocument.quotation_id, ProjectDocument.doc_type,
                func.count(ProjectDocument.id), func.min(ProjectDocument.created_at),
            )
            .filter(ProjectDocument.quotation_id.in_(ids))
            .group_by(ProjectDocument.quotation_id, ProjectDocument.doc_type)
            .all()
        )
        for quotation_id, doc_type, count, first_at in rows:
            doc_counts[(quotation_id, doc_type)] = count
            if doc_type == ProjectDocType.approval_proof.value:
                approved_at[quotation_id] = first_at

    summaries = []
    for q in quotations:
        needs_advance = bool(q.advance_payment_percent)  # null or 0 -> no advance payment
        steps = []
        for key, label in STEPS:
            count = pdf_counts.get(q.id, 0) if key == QUOTATION_PDF_STEP else doc_counts.get((q.id, key), 0)
            if key in ADVANCE_STEPS and not needs_advance:
                state = "not_required"
            else:
                state = "done" if count > 0 else "missing"
            steps.append({"key": key, "label": label, "state": state, "count": count})

        required = [s for s in steps if s["state"] != "not_required"]
        done_count = sum(1 for s in required if s["state"] == "done")
        summaries.append({
            "id": q.id,
            "quote_number": q.quote_number,
            "status": q.status,
            "customer": q.customer.company_name if q.customer else None,
            "event_name": q.event_name,
            "event_start_date": q.event_start_date,
            "event_end_date": q.event_end_date,
            "total": q.total,
            "currency": q.currency,
            "advance_payment_percent": q.advance_payment_percent,
            "project_year": q.project_year,
            "remaining_payment_amount": q.remaining_payment_amount,
            "marked_done": bool(q.marked_done),
            "moved_to_past": bool(q.moved_to_past),
            "approved_at": approved_at.get(q.id),
            "steps": steps,
            "done_count": done_count,
            "required_count": len(required),
            # Done when marked done by hand OR all required document steps are done.
            "is_done": bool(q.marked_done) or done_count == len(required),
        })
    return summaries


@router.get("", response_model=list[ProjectSummaryOut])
def list_projects(db: Session = Depends(get_db)):
    quotations = (
        _with_relations(db.query(Quotation))
        .filter(Quotation.status == QuoteStatus.approved)
        .order_by(Quotation.event_start_date.desc().nullslast(), Quotation.created_at.desc())
        .all()
    )
    return _build_summaries(db, quotations)


@router.get("/{quotation_id}", response_model=ProjectDetailOut)
def get_project(quotation_id: str, db: Session = Depends(get_db)):
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()
    if not quotation or quotation.status != QuoteStatus.approved:
        raise HTTPException(status_code=404, detail="Project not found")

    summary = _build_summaries(db, [quotation])[0]
    summary["documents"] = (
        _document_metadata_query(db)
        .filter(ProjectDocument.quotation_id == quotation_id)
        .order_by(ProjectDocument.created_at.desc())
        .all()
    )
    summary["pdfs"] = (
        _pdf_metadata_query(db)
        .filter(QuotationPdf.quotation_id == quotation_id)
        .order_by(QuotationPdf.created_at.desc())
        .all()
    )
    return summary


@router.patch("/{quotation_id}", response_model=ProjectDetailOut)
def update_project(quotation_id: str, body: ProjectUpdate, db: Session = Depends(get_db)):
    """Edit the project fields (year label, remaining payment, marked done). Only the fields sent are
    changed; an explicit null clears project_year / remaining_payment_amount. marked_done cannot be
    null (the schema rejects it with a 422)."""
    quotation = db.get(Quotation, quotation_id)
    if not quotation or quotation.status != QuoteStatus.approved:
        raise HTTPException(status_code=404, detail="Project not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(quotation, field, value)
    db.commit()
    return get_project(quotation_id, db)


@router.post("/{quotation_id}/documents", response_model=ProjectDocumentOut, status_code=201)
def upload_project_document(
    quotation_id: str,
    doc_type: ProjectDocType = Form(...),
    file: UploadFile = File(...),
    note: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_quotation_exists(db, quotation_id)
    upload = read_validated_upload(file)
    doc = ProjectDocument(
        quotation_id=quotation_id,
        doc_type=doc_type.value,
        filename=upload.filename,
        content_type=upload.content_type,
        content=upload.content,
        size_bytes=len(upload.content),
        note=note or None,
        created_by_id=current_user.id,
    )
    db.add(doc)
    db.commit()
    return _document_metadata_query(db).filter(ProjectDocument.id == doc.id).first()


@router.get("/{quotation_id}/documents/{doc_id}")
def download_project_document(quotation_id: str, doc_id: str, db: Session = Depends(get_db)):
    _ensure_quotation_exists(db, quotation_id)
    doc = (
        db.query(ProjectDocument)
        .filter(ProjectDocument.id == doc_id, ProjectDocument.quotation_id == quotation_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    # Always an attachment (never inline) so uploaded HTML/SVG can't run in the app's origin.
    return Response(
        content=doc.content,
        media_type=doc.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": attachment_disposition(doc.filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{quotation_id}/documents/{doc_id}", status_code=204)
def delete_project_document(quotation_id: str, doc_id: str, db: Session = Depends(get_db)):
    _ensure_quotation_exists(db, quotation_id)
    doc = (
        db.query(ProjectDocument)
        .options(load_only(ProjectDocument.id, ProjectDocument.quotation_id))
        .filter(ProjectDocument.id == doc_id, ProjectDocument.quotation_id == quotation_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    db.delete(doc)
    db.commit()
