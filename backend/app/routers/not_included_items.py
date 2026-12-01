"""Not Included items & services: a reusable list of things a quotation does not cover.

Quotations keep their own copy of the items they use (quotation_not_included_items); this router
never touches those copies, so editing or deleting a list item leaves existing quotations unchanged.
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import NotIncludedItem
from app.schemas.schemas import NotIncludedItemCreate, NotIncludedItemOut, NotIncludedItemUpdate

router = APIRouter(prefix="/not-included-items", tags=["not-included-items"], dependencies=[Depends(get_current_user)])


def _get_or_404(db: Session, item_id: str) -> NotIncludedItem:
    item = db.get(NotIncludedItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Not included item not found")
    return item


def _required_name(value: str | None) -> str:
    value = (value or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail="Name is required")
    return value


@router.get("", response_model=list[NotIncludedItemOut])
def list_not_included_items(include_inactive: bool = False, db: Session = Depends(get_db)):
    query = db.query(NotIncludedItem)
    if not include_inactive:
        query = query.filter(NotIncludedItem.is_active.is_(True))
    return query.order_by(NotIncludedItem.sort_order, NotIncludedItem.name).all()


@router.get("/{item_id}", response_model=NotIncludedItemOut)
def get_not_included_item(item_id: str, db: Session = Depends(get_db)):
    return _get_or_404(db, item_id)


@router.post("", response_model=NotIncludedItemOut, status_code=201)
def create_not_included_item(item_in: NotIncludedItemCreate, db: Session = Depends(get_db)):
    name = _required_name(item_in.name)
    max_order = db.query(func.max(NotIncludedItem.sort_order)).scalar()
    item = NotIncludedItem(
        name=name, description=item_in.description, is_active=item_in.is_active,
        sort_order=(max_order or 0) + 10,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.put("/{item_id}", response_model=NotIncludedItemOut)
def update_not_included_item(item_id: str, item_in: NotIncludedItemUpdate, db: Session = Depends(get_db)):
    item = _get_or_404(db, item_id)
    data = item_in.model_dump(exclude_unset=True)

    if "name" in data:
        item.name = _required_name(data["name"])
    if "description" in data:
        item.description = data["description"]
    if data.get("is_active") is not None:
        item.is_active = data["is_active"]
    if data.get("sort_order") is not None:
        item.sort_order = data["sort_order"]

    db.commit()
    db.refresh(item)
    return item


@router.delete("/{item_id}", status_code=204)
def delete_not_included_item(item_id: str, db: Session = Depends(get_db)):
    item = _get_or_404(db, item_id)
    # Quotation copies (quotation_not_included_items) are left as they are.
    db.delete(item)
    db.commit()
    return Response(status_code=204)
