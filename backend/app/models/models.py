import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum, ForeignKey, Integer, LargeBinary, Numeric, String, Text,
    false, true,
)
from sqlalchemy.orm import relationship

from app.database import Base


def gen_uuid():
    return str(uuid.uuid4())


class ProductType(str, enum.Enum):
    """Built-in product type keys (seeded into the product_types table).
    products.product_type is a plain string referencing product_types.key; this enum only
    names the built-in keys (e.g. for backend/scripts/import_products.py)."""
    led_wall = "led_wall"
    displays = "displays"
    audio = "audio"
    it_equipment = "it_equipment"
    services = "services"


class QuoteStatus(str, enum.Enum):
    draft = "draft"
    sent = "sent"
    follow_up_sent = "follow_up_sent"
    new_version_sent = "new_version_sent"
    waiting = "waiting"
    approved = "approved"
    declined = "declined"
    cancelled = "cancelled"
    expired = "expired"
    archived = "archived"
    superseded = "superseded"  # a newer version of this quotation exists


class ProjectDocType(str, enum.Enum):
    """Kinds of documents attached to an approved quotation (project).
    Stored as a plain string in project_documents.doc_type; this enum is only used for validation."""
    approval_proof = "approval_proof"
    advance_invoice = "advance_invoice"
    advance_payment_proof = "advance_payment_proof"
    final_invoice = "final_invoice"
    final_payment_proof = "final_payment_proof"


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    email = Column(String, unique=True, nullable=False, index=True)
    name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    external_id = Column(String, nullable=True, index=True)  # legacy/source system ID, not guaranteed unique
    company_name = Column(String, nullable=True)
    contact_name = Column(String, nullable=True)
    email = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    address = Column(Text, nullable=True)
    country = Column(String, nullable=True)
    invoice_address = Column(Text, nullable=True)
    vat_number = Column(String, nullable=True)
    company_reg_number = Column(String, nullable=True)  # "Company ID" in the UI (e.g. EIK/UIC)
    contact2_name = Column(String, nullable=True)
    contact2_email = Column(String, nullable=True)
    contact2_phone = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    quotations = relationship("Quotation", back_populates="customer")


class ProductTypeOption(Base):
    """A product category (e.g. 'LED Wall Panels & Accessories'), editable from the app."""
    __tablename__ = "product_types"

    key = Column(String(64), primary_key=True)
    label = Column(String, nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=True)


class Product(Base):
    __tablename__ = "products"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    product_type = Column(String(64), nullable=False, index=True)  # a product_types.key
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)

    unit_price = Column(Numeric(10, 2), nullable=False)
    unit = Column(String, nullable=False, default="pcs")  # "m2", "pcs", "day", "man", "km", ...

    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Event(Base):
    __tablename__ = "events"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
    venue = Column(String, nullable=True)
    default_start_date = Column(Date, nullable=True)
    default_end_date = Column(Date, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Quotation(Base):
    __tablename__ = "quotations"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quote_number = Column(String, unique=True, nullable=False, index=True)
    customer_id = Column(String(36), ForeignKey("customers.id"), nullable=False)
    created_by_id = Column(String(36), ForeignKey("users.id"), nullable=True)

    event_name = Column(String, nullable=True)
    event_venue = Column(String, nullable=True)
    event_start_date = Column(Date, nullable=True)
    event_end_date = Column(Date, nullable=True)
    event_dates_text = Column(String, nullable=True)  # free-text fallback, e.g. "3 Day Event-Dates TBD"
    installation_days = Column(Integer, default=2, nullable=False)  # used in the auto-generated service description's rental period

    status = Column(Enum(QuoteStatus), default=QuoteStatus.draft, nullable=False)
    currency = Column(String, default="EUR", nullable=False)
    tax_rate_percent = Column(Numeric(5, 2), default=0, nullable=False)
    advance_payment_percent = Column(Numeric(5, 2), nullable=True)
    notes = Column(Text, nullable=True)
    valid_until = Column(Date, nullable=True)

    # Contact shown on the quotation document ("For any questions... please contact").
    # Independent of created_by/the logged-in user — editable per quote.
    contact_name = Column(String, nullable=True)
    contact_email = Column(String, nullable=True)

    # Header-level fields for quotes imported from historical records that don't have a
    # structured line-item breakdown — a single service description and a known total/discount.
    # Quotes created in-app instead compute their total from line_items (see QuotationOut.total).
    service_description = Column(Text, nullable=True)
    discount_amount = Column(Numeric(10, 2), nullable=True)
    historical_total_amount = Column(Numeric(10, 2), nullable=True)
    quotation_date_text = Column(String, nullable=True)  # e.g. "09/2025", source sheet's "Date of Quotation"
    # The quotation this one is a new version of (see quote_numbering.generate_version_number).
    previous_version_id = Column(String(36), ForeignKey("quotations.id"), nullable=True, index=True)

    # Project (approved quotation) bookkeeping, edited by hand on the Projects page.
    # project_year is a manual year label the owner picks; it is NOT derived from the event or
    # created dates. Defaulted to the current year when the quotation is approved.
    project_year = Column(Integer, nullable=True)
    # Amount still to be paid by the customer; NULL or 0 means fully paid.
    remaining_payment_amount = Column(Numeric(10, 2), nullable=True)
    # Marks a project done by hand when its documents are not uploaded (e.g. old 2026 projects).
    # A project counts as done if this is set OR all its required document steps are done.
    marked_done = Column(Boolean, nullable=False, default=False, server_default=false())
    # Kept out of the Approved Projects "Done" list; the project is still listed under Past projects
    # (its year tab). Set once by migration a7c3e9d2f5b8 on every project that was done on
    # 2026-12-07, so Done started empty; projects finished after that show in Done as normal.
    moved_to_past = Column(Boolean, nullable=False, default=False, server_default=false())

    # This quotation's own copy of the Terms & Conditions (see app.pdf.parse_terms for the markup).
    # Copied from a terms template; editing or deleting the template never changes it.
    # terms_template_id is a plain string (no FK) so a template can be deleted freely.
    terms_template_id = Column(String(36), nullable=True)
    terms_title = Column(String, nullable=True)
    terms_content = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    customer = relationship("Customer", back_populates="quotations")
    created_by = relationship("User")
    line_items = relationship("QuoteLineItem", back_populates="quotation", cascade="all, delete-orphan", order_by="QuoteLineItem.sort_order")
    not_included_items = relationship(
        "QuotationNotIncludedItem", cascade="all, delete-orphan", order_by="QuotationNotIncludedItem.sort_order",
    )
    # Saved PDF snapshots. Never eager-loaded with quotations (the content column holds the bytes).
    pdfs = relationship("QuotationPdf", cascade="all, delete-orphan", order_by="QuotationPdf.created_at.desc()", lazy="select")
    # Project documents (approval proof, invoices, payment proofs). Never eager-loaded (content holds the bytes).
    project_documents = relationship("ProjectDocument", cascade="all, delete-orphan", order_by="ProjectDocument.created_at.desc()", lazy="select")
    # Drawing images printed above the terms. Never eager-loaded (content holds the bytes).
    drawings = relationship(
        "QuotationDrawing", cascade="all, delete-orphan",
        order_by="(QuotationDrawing.sort_order, QuotationDrawing.created_at)", lazy="select",
    )

    @property
    def subtotal(self):
        return sum((li.line_total for li in self.line_items), Decimal("0"))

    @property
    def tax_amount(self):
        discounted = self.subtotal - (self.discount_amount or Decimal("0"))
        return discounted * (self.tax_rate_percent / Decimal("100"))

    @property
    def total(self):
        if not self.line_items and self.historical_total_amount is not None:
            return self.historical_total_amount
        discounted = self.subtotal - (self.discount_amount or Decimal("0"))
        return discounted + self.tax_amount

    @property
    def validity_days(self):
        if self.valid_until is None:
            return None
        return (self.valid_until - self.created_at.date()).days

    @property
    def days_to_event(self):
        if self.valid_until is None or self.event_start_date is None:
            return None
        return (self.event_start_date - self.valid_until).days

    @property
    def event_duration_days(self):
        if self.event_start_date is None:
            return None
        end = self.event_end_date or self.event_start_date
        return (end - self.event_start_date).days + 1

    @property
    def rental_period_days(self):
        if self.event_duration_days is None:
            return None
        return self.installation_days + self.event_duration_days

    @property
    def advance_payment_amount(self):
        if self.advance_payment_percent is None:
            return None
        return self.total * (self.advance_payment_percent / Decimal("100"))


class TermsTemplate(Base):
    """A reusable Terms & Conditions text. Quotations copy title/content from it (snapshot).
    Exactly one template is the default (is_default=True). content uses the markup of app.pdf.parse_terms."""
    __tablename__ = "terms_templates"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    is_default = Column(Boolean, default=False, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class NotIncludedItem(Base):
    """A reusable "Not Included" item/service. Quotations copy name/description from it (snapshot),
    so editing or deleting an item never changes an existing quotation."""
    __tablename__ = "not_included_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, server_default=true(), nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class QuotationNotIncludedItem(Base):
    """A quotation's own copy of a "Not Included" item."""
    __tablename__ = "quotation_not_included_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quotation_id = Column(String(36), ForeignKey("quotations.id"), nullable=False, index=True)
    # item_id is a plain string (no FK) so a list item can be deleted freely.
    item_id = Column(String(36), nullable=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    sort_order = Column(Integer, default=0, nullable=False)


class QuoteLineItem(Base):
    __tablename__ = "quote_line_items"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quotation_id = Column(String(36), ForeignKey("quotations.id"), nullable=False)
    product_id = Column(String(36), ForeignKey("products.id"), nullable=True)

    # Snapshot fields — captured at add-time so edits to the product catalog
    # never silently change the price/description on an already-issued quote.
    description = Column(String, nullable=False)
    quantity = Column(Numeric(10, 2), nullable=False, default=1)
    unit_price = Column(Numeric(10, 2), nullable=False)

    sort_order = Column(Integer, default=0, nullable=False)

    quotation = relationship("Quotation", back_populates="line_items")
    product = relationship("Product")

    @property
    def line_total(self):
        return self.quantity * self.unit_price

    @property
    def product_type(self):
        return self.product.product_type if self.product else None


class QuotationPdf(Base):
    """A stored PDF snapshot of a quotation, as it was when the PDF was saved."""
    __tablename__ = "quotation_pdfs"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quotation_id = Column(String(36), ForeignKey("quotations.id"), nullable=False, index=True)
    filename = Column(String, nullable=False)
    content = Column(LargeBinary, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    created_by_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    created_by = relationship("User")


class QuotationDrawing(Base):
    """A drawing image (PNG/JPEG/GIF/WEBP) shown in the quotation above the terms."""
    __tablename__ = "quotation_drawings"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quotation_id = Column(String(36), ForeignKey("quotations.id"), nullable=False, index=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    content = Column(LargeBinary, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_by_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    created_by = relationship("User")


class ProjectDocument(Base):
    """A file attached to a quotation's project (approval proof, invoice, payment proof, ...)."""
    __tablename__ = "project_documents"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    quotation_id = Column(String(36), ForeignKey("quotations.id"), nullable=False, index=True)
    doc_type = Column(String(32), nullable=False)  # a ProjectDocType value; plain string, not a DB enum
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    content = Column(LargeBinary, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    note = Column(Text, nullable=True)
    created_by_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    created_by = relationship("User")
