import logging
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, load_only, selectinload

from app.auth import get_current_user
from app.database import get_db
from app.models import ProjectDocType, ProjectDocument, Quotation, QuotationDrawing, QuotationNotIncludedItem, QuotationPdf, QuoteLineItem, QuoteStatus, User
from app.pdf import drawing_data_uris, render_quotation_html, render_quotation_pdf
from app.routers.product_types import ordered_product_types
from app.routers.terms_templates import default_terms_template
from app.project_files import read_validated_image, read_validated_upload
from app.quote_numbering import base_quote_number, generate_quote_number, generate_version_number
from app.schemas.schemas import (
    QuotationCreate, QuotationDrawingOut, QuotationListOut, QuotationOut, QuotationPdfOut, QuotationUpdate,
)

logger = logging.getLogger(__name__)

APPROVAL_REQUIRES_PROOF = "Approving a quotation requires an approval proof; use POST /quotations/{id}/approve"

router = APIRouter(prefix="/quotations", tags=["quotations"], dependencies=[Depends(get_current_user)])


def _with_relations(query):
    return query.options(
        joinedload(Quotation.customer),
        joinedload(Quotation.created_by),
        joinedload(Quotation.line_items).joinedload(QuoteLineItem.product),
        # selectinload: a second joined collection would multiply rows with line_items.
        selectinload(Quotation.not_included_items),
    )


def _add_not_included_items(db: Session, quotation_id: str, items) -> None:
    """Store a quotation's own copies of its Not Included items (sort_order as for line items)."""
    for idx, item in enumerate(items):
        item_data = item.model_dump(exclude={"sort_order"})
        db.add(QuotationNotIncludedItem(**item_data, quotation_id=quotation_id, sort_order=item.sort_order or idx))


def _apply_approval_defaults(quotation: Quotation) -> None:
    """Defaults set when a quotation becomes approved: project_year = current year unless already set."""
    if quotation.project_year is None:
        quotation.project_year = date.today().year


@router.get("", response_model=list[QuotationListOut])
def list_quotations(include_archived: bool = False, db: Session = Depends(get_db)):
    query = _with_relations(db.query(Quotation))
    if not include_archived:
        query = query.filter(Quotation.status != QuoteStatus.archived)
    return query.order_by(Quotation.created_at.desc()).all()


@router.post("", response_model=QuotationOut, status_code=201)
def create_quotation(
    quotation_in: QuotationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if quotation_in.status == QuoteStatus.approved:
        raise HTTPException(status_code=409, detail=APPROVAL_REQUIRES_PROOF)

    data = quotation_in.model_dump(exclude={"line_items", "not_included_items", "quote_number"})
    # A quotation created without any terms fields (e.g. by a script) gets the default template's terms.
    # An explicitly sent null/empty terms_content is kept as-is.
    if not {"terms_template_id", "terms_title", "terms_content"} & quotation_in.model_fields_set:
        default_terms = default_terms_template(db)
        if default_terms is not None:
            data["terms_template_id"] = default_terms.id
            data["terms_title"] = default_terms.title
            data["terms_content"] = default_terms.content
    source = None
    if quotation_in.previous_version_id:
        source = db.get(Quotation, quotation_in.previous_version_id)
        if not source:
            raise HTTPException(status_code=404, detail="Source quotation for the new version not found")
        quote_number = generate_version_number(db, source.quote_number)
    else:
        quote_number = quotation_in.quote_number or generate_quote_number(db)
    quotation = Quotation(**data, quote_number=quote_number, created_by_id=current_user.id)
    db.add(quotation)
    db.flush()  # get quotation.id before attaching line items

    for idx, item in enumerate(quotation_in.line_items):
        item_data = item.model_dump(exclude={"sort_order"})
        db.add(QuoteLineItem(**item_data, quotation_id=quotation.id, sort_order=item.sort_order or idx))
    _add_not_included_items(db, quotation.id, quotation_in.not_included_items)

    if source is not None:
        for drawing in source.drawings:  # the new version keeps the source's drawings
            db.add(QuotationDrawing(
                quotation_id=quotation.id,
                filename=drawing.filename,
                content_type=drawing.content_type,
                content=drawing.content,
                size_bytes=drawing.size_bytes,
                sort_order=drawing.sort_order,
                created_by_id=current_user.id,
            ))
        source.status = QuoteStatus.superseded  # same commit as the new version

    db.commit()
    return _with_relations(db.query(Quotation)).filter(Quotation.id == quotation.id).first()


@router.get("/{quotation_id}", response_model=QuotationOut)
def get_quotation(quotation_id: str, db: Session = Depends(get_db)):
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    return quotation


@router.get("/{quotation_id}/versions", response_model=list[QuotationListOut])
def list_quotation_versions(quotation_id: str, db: Session = Depends(get_db)):
    """All quotations sharing this one's base number (the original and its -V<n> versions), oldest first."""
    quotation = db.get(Quotation, quotation_id)
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    base = base_quote_number(quotation.quote_number)
    rows = (
        _with_relations(db.query(Quotation))
        .filter((Quotation.quote_number == base) | Quotation.quote_number.ilike(f"{base}-V%"))  # legacy "-v<n>" too
        .order_by(Quotation.created_at)
        .all()
    )
    return [q for q in rows if base_quote_number(q.quote_number) == base]


@router.put("/{quotation_id}", response_model=QuotationOut)
def update_quotation(quotation_id: str, quotation_in: QuotationUpdate, db: Session = Depends(get_db)):
    quotation = db.get(Quotation, quotation_id)
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    update_data = quotation_in.model_dump(exclude_unset=True, exclude={"line_items", "not_included_items"})
    if update_data.get("status") == QuoteStatus.approved and quotation.status != QuoteStatus.approved:
        raise HTTPException(status_code=409, detail=APPROVAL_REQUIRES_PROOF)
    for field, value in update_data.items():
        setattr(quotation, field, value)
    if quotation.status == QuoteStatus.approved:
        _apply_approval_defaults(quotation)

    if quotation_in.line_items is not None:
        # Full replace is simplest and safest for a low-volume internal tool —
        # avoids diffing/matching stale line item IDs from the client.
        for item in list(quotation.line_items):
            db.delete(item)
        db.flush()
        for idx, item in enumerate(quotation_in.line_items):
            item_data = item.model_dump(exclude={"sort_order"})
            db.add(QuoteLineItem(**item_data, quotation_id=quotation.id, sort_order=item.sort_order or idx))

    if quotation_in.not_included_items is not None:
        # Same full replace as line items; omitting the field keeps the current items.
        for item in list(quotation.not_included_items):
            db.delete(item)
        db.flush()
        _add_not_included_items(db, quotation.id, quotation_in.not_included_items)

    db.commit()
    return _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()


@router.delete("/{quotation_id}", status_code=204)
def archive_quotation(quotation_id: str, db: Session = Depends(get_db)):
    quotation = db.get(Quotation, quotation_id)
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    quotation.status = QuoteStatus.archived
    db.commit()


@router.post("/{quotation_id}/restore", response_model=QuotationOut)
def restore_quotation(quotation_id: str, db: Session = Depends(get_db)):
    quotation = db.get(Quotation, quotation_id)
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    if quotation.status == QuoteStatus.archived:
        quotation.status = QuoteStatus.draft
    db.commit()
    return _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()


@router.post("/{quotation_id}/approve", response_model=QuotationOut)
def approve_quotation(
    quotation_id: str,
    file: UploadFile = File(...),
    note: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Set status=approved, storing the approval proof (signed offer, email, screenshot, ...) in the same commit."""
    quotation = db.get(Quotation, quotation_id)
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    if quotation.status == QuoteStatus.approved:
        raise HTTPException(status_code=409, detail="Quotation is already approved")

    upload = read_validated_upload(file)
    db.add(ProjectDocument(
        quotation_id=quotation_id,
        doc_type=ProjectDocType.approval_proof.value,
        filename=upload.filename,
        content_type=upload.content_type,
        content=upload.content,
        size_bytes=len(upload.content),
        note=note or None,
        created_by_id=current_user.id,
    ))
    quotation.status = QuoteStatus.approved
    _apply_approval_defaults(quotation)
    db.commit()

    # Best effort: keep a PDF snapshot of the approved quotation. A render failure (e.g. WeasyPrint
    # missing on a dev machine) must never undo or fail the approval.
    try:
        has_pdf = db.query(QuotationPdf.id).filter(QuotationPdf.quotation_id == quotation_id).first()
        if not has_pdf:
            _save_pdf_snapshot(db, quotation_id, current_user.id)
    except Exception:
        db.rollback()
        logger.exception("Could not save a PDF snapshot for approved quotation %s", quotation_id)

    return _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()


@router.get("/{quotation_id}/pdf")
def get_quotation_pdf(quotation_id: str, db: Session = Depends(get_db)):
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    quotation_out = QuotationOut.model_validate(quotation)
    pdf_bytes = render_quotation_pdf(
        quotation_out, ordered_product_types(db), drawing_data_uris(quotation.drawings),
    )
    filename = f"{quotation.quote_number}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{quotation_id}/view")
def view_quotation(quotation_id: str, db: Session = Depends(get_db)):
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    quotation_out = QuotationOut.model_validate(quotation)
    html_content = render_quotation_html(
        quotation_out, ordered_product_types(db), drawing_data_uris(quotation.drawings),
    )
    return Response(content=html_content, media_type="text/html")


# --- Saved PDFs: stored snapshots of the quotation PDF (bytes live in quotation_pdfs.content) ---

def _pdf_metadata_query(db: Session):
    """Query on QuotationPdf that never loads the (large) content column."""
    return db.query(QuotationPdf).options(
        load_only(
            QuotationPdf.id, QuotationPdf.quotation_id, QuotationPdf.filename,
            QuotationPdf.size_bytes, QuotationPdf.created_by_id, QuotationPdf.created_at,
        ),
        joinedload(QuotationPdf.created_by),
    )


def _ensure_quotation_exists(db: Session, quotation_id: str) -> None:
    exists = db.query(Quotation.id).filter(Quotation.id == quotation_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail="Quotation not found")


def _save_pdf_snapshot(db: Session, quotation_id: str, user_id: Optional[str]) -> QuotationPdf:
    """Render the quotation and store it as a new QuotationPdf (committed).
    A draft quotation moves to waiting in the same commit; other statuses are left unchanged.
    Raises 404 if the quotation is missing; render errors (ImportError/OSError, ...) propagate."""
    quotation = _with_relations(db.query(Quotation)).filter(Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    quotation_out = QuotationOut.model_validate(quotation)
    pdf_bytes = render_quotation_pdf(
        quotation_out, ordered_product_types(db), drawing_data_uris(quotation.drawings),
    )

    existing = db.query(QuotationPdf.id).filter(QuotationPdf.quotation_id == quotation_id).count()
    filename = f"{quotation.quote_number}.pdf" if existing == 0 else f"{quotation.quote_number}-v{existing + 1}.pdf"

    pdf = QuotationPdf(
        quotation_id=quotation_id,
        filename=filename,
        content=pdf_bytes,
        size_bytes=len(pdf_bytes),
        created_by_id=user_id,
    )
    db.add(pdf)
    if quotation.status == QuoteStatus.draft:
        quotation.status = QuoteStatus.waiting  # saving a PDF means the quote is out for a decision
    db.commit()
    return pdf


@router.post("/{quotation_id}/pdfs", response_model=QuotationPdfOut, status_code=201)
def create_quotation_pdf(
    quotation_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        pdf = _save_pdf_snapshot(db, quotation_id, current_user.id)
    except (ImportError, OSError):
        # WeasyPrint or its native GTK/Pango libs are missing (e.g. on a Windows dev machine).
        raise HTTPException(status_code=503, detail="PDF generation is not available on this server")
    return _pdf_metadata_query(db).filter(QuotationPdf.id == pdf.id).first()


@router.get("/{quotation_id}/pdfs", response_model=list[QuotationPdfOut])
def list_quotation_pdfs(quotation_id: str, db: Session = Depends(get_db)):
    _ensure_quotation_exists(db, quotation_id)
    return (
        _pdf_metadata_query(db)
        .filter(QuotationPdf.quotation_id == quotation_id)
        .order_by(QuotationPdf.created_at.desc())
        .all()
    )


@router.get("/{quotation_id}/pdfs/{pdf_id}")
def download_quotation_pdf(quotation_id: str, pdf_id: str, db: Session = Depends(get_db)):
    pdf = (
        db.query(QuotationPdf)
        .filter(QuotationPdf.id == pdf_id, QuotationPdf.quotation_id == quotation_id)
        .first()
    )
    if not pdf:
        raise HTTPException(status_code=404, detail="PDF not found")
    return Response(
        content=pdf.content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{pdf.filename}"'},
    )


@router.delete("/{quotation_id}/pdfs/{pdf_id}", status_code=204)
def delete_quotation_pdf(quotation_id: str, pdf_id: str, db: Session = Depends(get_db)):
    pdf = (
        db.query(QuotationPdf)
        .options(load_only(QuotationPdf.id, QuotationPdf.quotation_id))
        .filter(QuotationPdf.id == pdf_id, QuotationPdf.quotation_id == quotation_id)
        .first()
    )
    if not pdf:
        raise HTTPException(status_code=404, detail="PDF not found")
    db.delete(pdf)
    db.commit()


# --- Drawings: images shown in the quotation above the terms (bytes live in quotation_drawings.content) ---

def _drawing_metadata_query(db: Session):
    """Query on QuotationDrawing that never loads the (large) content column."""
    return db.query(QuotationDrawing).options(
        load_only(
            QuotationDrawing.id, QuotationDrawing.quotation_id, QuotationDrawing.filename,
            QuotationDrawing.content_type, QuotationDrawing.size_bytes, QuotationDrawing.sort_order,
            QuotationDrawing.created_by_id, QuotationDrawing.created_at,
        ),
        joinedload(QuotationDrawing.created_by),
    )


@router.post("/{quotation_id}/drawings", response_model=QuotationDrawingOut, status_code=201)
def upload_quotation_drawing(
    quotation_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_quotation_exists(db, quotation_id)
    image = read_validated_image(file)
    max_order = (
        db.query(func.max(QuotationDrawing.sort_order))
        .filter(QuotationDrawing.quotation_id == quotation_id)
        .scalar()
    )
    drawing = QuotationDrawing(
        quotation_id=quotation_id,
        filename=image.filename,
        content_type=image.content_type,
        content=image.content,
        size_bytes=len(image.content),
        sort_order=0 if max_order is None else max_order + 1,
        created_by_id=current_user.id,
    )
    db.add(drawing)
    db.commit()
    return _drawing_metadata_query(db).filter(QuotationDrawing.id == drawing.id).first()


@router.get("/{quotation_id}/drawings", response_model=list[QuotationDrawingOut])
def list_quotation_drawings(quotation_id: str, db: Session = Depends(get_db)):
    _ensure_quotation_exists(db, quotation_id)
    return (
        _drawing_metadata_query(db)
        .filter(QuotationDrawing.quotation_id == quotation_id)
        .order_by(QuotationDrawing.sort_order, QuotationDrawing.created_at)
        .all()
    )


@router.get("/{quotation_id}/drawings/{drawing_id}")
def get_quotation_drawing(quotation_id: str, drawing_id: str, db: Session = Depends(get_db)):
    drawing = (
        db.query(QuotationDrawing)
        .filter(QuotationDrawing.id == drawing_id, QuotationDrawing.quotation_id == quotation_id)
        .first()
    )
    if not drawing:
        raise HTTPException(status_code=404, detail="Drawing not found")
    # content_type was detected from the bytes at upload, so it is always an image type.
    return Response(
        content=drawing.content,
        media_type=drawing.content_type,
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )


@router.delete("/{quotation_id}/drawings/{drawing_id}", status_code=204)
def delete_quotation_drawing(quotation_id: str, drawing_id: str, db: Session = Depends(get_db)):
    drawing = (
        db.query(QuotationDrawing)
        .options(load_only(QuotationDrawing.id, QuotationDrawing.quotation_id))
        .filter(QuotationDrawing.id == drawing_id, QuotationDrawing.quotation_id == quotation_id)
        .first()
    )
    if not drawing:
        raise HTTPException(status_code=404, detail="Drawing not found")
    db.delete(drawing)
    db.commit()
