from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Product, ProductTypeOption
from app.schemas.schemas import ProductCreate, ProductOut, ProductUpdate

router = APIRouter(prefix="/products", tags=["products"], dependencies=[Depends(get_current_user)])


def _ensure_product_type_exists(db: Session, key: str) -> None:
    if db.get(ProductTypeOption, key) is None:
        raise HTTPException(status_code=400, detail="Unknown product type")


@router.get("", response_model=list[ProductOut])
def list_products(
    product_type: str | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
):
    query = db.query(Product)
    if product_type:
        query = query.filter(Product.product_type == product_type)
    if not include_inactive:
        query = query.filter(Product.is_active.is_(True))
    return query.order_by(Product.product_type, Product.name).all()


@router.post("", response_model=ProductOut, status_code=201)
def create_product(product_in: ProductCreate, db: Session = Depends(get_db)):
    _ensure_product_type_exists(db, product_in.product_type)
    product = Product(**product_in.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.put("/{product_id}", response_model=ProductOut)
def update_product(product_id: str, product_in: ProductUpdate, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    updates = product_in.model_dump(exclude_unset=True)
    if updates.get("product_type") is not None:
        _ensure_product_type_exists(db, updates["product_type"])
    for field, value in updates.items():
        setattr(product, field, value)
    db.commit()
    db.refresh(product)
    return product


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: str, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    # Soft-delete: quote line items keep a snapshot, but this preserves the product's history/reporting.
    product.is_active = False
    db.commit()
