import re

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Product, ProductTypeOption
from app.schemas.schemas import ProductTypeCreate, ProductTypeOut

router = APIRouter(prefix="/product-types", tags=["product-types"], dependencies=[Depends(get_current_user)])

KEY_MAX_LENGTH = 64


def _slugify(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return slug[:KEY_MAX_LENGTH].strip("_") or "type"


def _product_count(db: Session, key: str) -> int:
    # Counts deactivated products too: they still exist and old quotations reference them.
    return db.query(func.count(Product.id)).filter(Product.product_type == key).scalar() or 0


def _out(option: ProductTypeOption, product_count: int) -> ProductTypeOut:
    return ProductTypeOut(key=option.key, label=option.label, sort_order=option.sort_order, product_count=product_count)


def ordered_product_types(db: Session) -> list[tuple[str, str]]:
    """All product types as (key, label) pairs, in display order (for the quotation PDF/HTML)."""
    rows = db.query(ProductTypeOption).order_by(ProductTypeOption.sort_order, ProductTypeOption.label).all()
    return [(row.key, row.label) for row in rows]


@router.get("", response_model=list[ProductTypeOut])
def list_product_types(db: Session = Depends(get_db)):
    counts = dict(
        db.query(Product.product_type, func.count(Product.id)).group_by(Product.product_type).all()
    )
    rows = db.query(ProductTypeOption).order_by(ProductTypeOption.sort_order, ProductTypeOption.label).all()
    return [_out(row, counts.get(row.key, 0)) for row in rows]


@router.post("", response_model=ProductTypeOut, status_code=201)
def create_product_type(type_in: ProductTypeCreate, db: Session = Depends(get_db)):
    label = type_in.label.strip()
    if not label:
        raise HTTPException(status_code=422, detail="Label is required")

    duplicate = db.query(ProductTypeOption).filter(func.lower(ProductTypeOption.label) == label.lower()).first()
    if duplicate:
        raise HTTPException(status_code=409, detail=f"A product type named '{duplicate.label}' already exists")

    base_key = _slugify(label)
    key = base_key
    suffix = 2
    while db.get(ProductTypeOption, key) is not None:
        tail = f"_{suffix}"
        key = base_key[: KEY_MAX_LENGTH - len(tail)] + tail
        suffix += 1

    max_order = db.query(func.max(ProductTypeOption.sort_order)).scalar()
    option = ProductTypeOption(key=key, label=label, sort_order=(max_order or 0) + 10)
    db.add(option)
    db.commit()
    db.refresh(option)
    return _out(option, 0)


@router.delete("/{key}", status_code=204)
def delete_product_type(key: str, db: Session = Depends(get_db)):
    option = db.get(ProductTypeOption, key)
    if not option:
        raise HTTPException(status_code=404, detail="Product type not found")
    count = _product_count(db, key)
    if count:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete a type that still has products ({count}, including deactivated)",
        )
    db.delete(option)
    db.commit()
    return Response(status_code=204)
