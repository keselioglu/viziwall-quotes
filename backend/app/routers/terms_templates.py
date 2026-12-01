"""Terms & Conditions templates.

Quotations keep their own copy of the terms (terms_title / terms_content); this router never
touches that text. Exactly one template is the default at any time: it is copied into new
quotations that are created without terms, it cannot be deleted, and it stops being the
default only when another template is made the default.
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Quotation, TermsTemplate
from app.schemas.schemas import TermsTemplateCreate, TermsTemplateOut, TermsTemplateUpdate

router = APIRouter(prefix="/terms-templates", tags=["terms-templates"], dependencies=[Depends(get_current_user)])


def default_terms_template(db: Session) -> TermsTemplate | None:
    return db.query(TermsTemplate).filter(TermsTemplate.is_default.is_(True)).first()


def _get_or_404(db: Session, template_id: str) -> TermsTemplate:
    template = db.get(TermsTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Terms template not found")
    return template


def _required(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail=f"{field} is required")
    return value


def _clear_other_defaults(db: Session, keep_id: str | None) -> None:
    query = db.query(TermsTemplate).filter(TermsTemplate.is_default.is_(True))
    if keep_id is not None:
        query = query.filter(TermsTemplate.id != keep_id)
    query.update({TermsTemplate.is_default: False}, synchronize_session="fetch")


@router.get("", response_model=list[TermsTemplateOut])
def list_terms_templates(db: Session = Depends(get_db)):
    return (
        db.query(TermsTemplate)
        .order_by(TermsTemplate.is_default.desc(), TermsTemplate.sort_order, TermsTemplate.name)
        .all()
    )


@router.get("/{template_id}", response_model=TermsTemplateOut)
def get_terms_template(template_id: str, db: Session = Depends(get_db)):
    return _get_or_404(db, template_id)


@router.post("", response_model=TermsTemplateOut, status_code=201)
def create_terms_template(template_in: TermsTemplateCreate, db: Session = Depends(get_db)):
    name = _required(template_in.name, "Name")
    title = _required(template_in.title, "Title")
    # The first template (or any template while none is the default) becomes the default.
    is_default = template_in.is_default or default_terms_template(db) is None

    max_order = db.query(func.max(TermsTemplate.sort_order)).scalar()
    template = TermsTemplate(
        name=name, title=title, content=template_in.content or "",
        is_default=is_default, sort_order=(max_order or 0) + 10,
    )
    db.add(template)
    db.flush()
    if is_default:
        _clear_other_defaults(db, template.id)
    db.commit()
    db.refresh(template)
    return template


@router.put("/{template_id}", response_model=TermsTemplateOut)
def update_terms_template(template_id: str, template_in: TermsTemplateUpdate, db: Session = Depends(get_db)):
    template = _get_or_404(db, template_id)
    data = template_in.model_dump(exclude_unset=True)

    if data.get("name") is not None:
        template.name = _required(data["name"], "Name")
    if data.get("title") is not None:
        template.title = _required(data["title"], "Title")
    if data.get("content") is not None:
        template.content = data["content"]
    if data.get("sort_order") is not None:
        template.sort_order = data["sort_order"]

    if data.get("is_default") is True:
        template.is_default = True
        _clear_other_defaults(db, template.id)
    elif data.get("is_default") is False and template.is_default:
        raise HTTPException(
            status_code=409,
            detail="This is the default template; choose another default instead",
        )

    db.commit()
    db.refresh(template)
    return template


@router.delete("/{template_id}", status_code=204)
def delete_terms_template(template_id: str, db: Session = Depends(get_db)):
    template = _get_or_404(db, template_id)
    if db.query(func.count(TermsTemplate.id)).scalar() <= 1:
        raise HTTPException(status_code=409, detail="Cannot delete the only terms template")
    if template.is_default:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete the default template; choose another default first",
        )
    # Quotations keep their copied terms text; only the link to the deleted template goes.
    db.query(Quotation).filter(Quotation.terms_template_id == template_id).update(
        {Quotation.terms_template_id: None}, synchronize_session="fetch",
    )
    db.delete(template)
    db.commit()
    return Response(status_code=204)
