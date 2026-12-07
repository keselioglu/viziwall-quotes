from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator

from app.models import ProjectDocType, QuoteStatus


# --- Auth ---

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    name: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    name: str
    is_active: bool


# --- Customer ---

class CustomerBase(BaseModel):
    external_id: Optional[str] = None
    company_name: Optional[str] = None
    contact_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    country: Optional[str] = None
    invoice_address: Optional[str] = None
    vat_number: Optional[str] = None
    company_reg_number: Optional[str] = None
    contact2_name: Optional[str] = None
    contact2_email: Optional[str] = None  # plain str: the form sends '' when empty
    contact2_phone: Optional[str] = None
    notes: Optional[str] = None


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(CustomerBase):
    pass


class CustomerOut(CustomerBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime
    updated_at: datetime


# --- Product ---

class ProductBase(BaseModel):
    product_type: str
    name: str
    description: Optional[str] = None
    unit_price: Decimal
    unit: str = "pcs"
    is_active: bool = True


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    product_type: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    unit_price: Optional[Decimal] = None
    unit: Optional[str] = None
    is_active: Optional[bool] = None


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime
    updated_at: datetime


# --- Product type ---

class ProductTypeCreate(BaseModel):
    label: str


class ProductTypeOut(BaseModel):
    key: str
    label: str
    sort_order: int
    product_count: int = 0


# --- Terms & Conditions template ---

class TermsTemplateCreate(BaseModel):
    name: str
    title: str
    content: str  # markup: see app.pdf.parse_terms
    is_default: bool = False


class TermsTemplateUpdate(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    is_default: Optional[bool] = None
    sort_order: Optional[int] = None


class TermsTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    title: str
    content: str
    is_default: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


# --- Not Included items & services ---

class NotIncludedItemCreate(BaseModel):
    name: str
    description: Optional[str] = None
    is_active: bool = True


class NotIncludedItemUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


class NotIncludedItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    description: Optional[str] = None
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class QuotationNotIncludedItemBase(BaseModel):
    item_id: Optional[str] = None  # the list item it was copied from, if any
    name: str
    description: Optional[str] = None
    sort_order: int = 0


class QuotationNotIncludedItemCreate(QuotationNotIncludedItemBase):
    pass


class QuotationNotIncludedItemOut(QuotationNotIncludedItemBase):
    model_config = ConfigDict(from_attributes=True)
    id: str


# --- Event ---

class EventBase(BaseModel):
    name: str
    venue: Optional[str] = None
    default_start_date: Optional[date] = None
    default_end_date: Optional[date] = None


class EventCreate(EventBase):
    pass


class EventUpdate(BaseModel):
    name: Optional[str] = None
    venue: Optional[str] = None
    default_start_date: Optional[date] = None
    default_end_date: Optional[date] = None


class EventOut(EventBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime
    updated_at: datetime


# --- Quote line items ---

class QuoteLineItemBase(BaseModel):
    product_id: Optional[str] = None
    description: str
    quantity: Decimal = Decimal("1")
    unit_price: Decimal
    sort_order: int = 0


class QuoteLineItemCreate(QuoteLineItemBase):
    pass


class QuoteLineItemOut(QuoteLineItemBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    line_total: Decimal
    product: Optional[ProductOut] = None

    @computed_field
    @property
    def product_type(self) -> Optional[str]:
        return self.product.product_type if self.product else None


# --- Quotation ---

class QuotationBase(BaseModel):
    customer_id: str
    event_name: Optional[str] = None
    event_venue: Optional[str] = None
    event_start_date: Optional[date] = None
    event_end_date: Optional[date] = None
    event_dates_text: Optional[str] = None
    installation_days: int = 2
    status: QuoteStatus = QuoteStatus.draft
    currency: str = "EUR"
    tax_rate_percent: Decimal = Decimal("0")
    advance_payment_percent: Optional[Decimal] = None
    notes: Optional[str] = None
    valid_until: Optional[date] = None
    service_description: Optional[str] = None
    discount_amount: Optional[Decimal] = None
    historical_total_amount: Optional[Decimal] = None
    quotation_date_text: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    project_year: Optional[int] = None
    remaining_payment_amount: Optional[Decimal] = None
    terms_template_id: Optional[str] = None
    terms_title: Optional[str] = None
    terms_content: Optional[str] = None


class QuotationCreate(QuotationBase):
    quote_number: Optional[str] = None  # set explicitly for imports; auto-generated otherwise
    # Set to create a new version of that quotation: the number becomes <base>-V<n>
    # (any quote_number above is ignored) and the source is marked superseded.
    previous_version_id: Optional[str] = None
    line_items: list[QuoteLineItemCreate] = []
    not_included_items: list[QuotationNotIncludedItemCreate] = []


class QuotationUpdate(BaseModel):
    customer_id: Optional[str] = None
    event_name: Optional[str] = None
    event_venue: Optional[str] = None
    event_start_date: Optional[date] = None
    event_end_date: Optional[date] = None
    event_dates_text: Optional[str] = None
    installation_days: Optional[int] = None
    status: Optional[QuoteStatus] = None
    currency: Optional[str] = None
    tax_rate_percent: Optional[Decimal] = None
    advance_payment_percent: Optional[Decimal] = None
    notes: Optional[str] = None
    valid_until: Optional[date] = None
    service_description: Optional[str] = None
    discount_amount: Optional[Decimal] = None
    historical_total_amount: Optional[Decimal] = None
    quotation_date_text: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    project_year: Optional[int] = None
    remaining_payment_amount: Optional[Decimal] = None
    terms_template_id: Optional[str] = None
    terms_title: Optional[str] = None
    terms_content: Optional[str] = None
    line_items: Optional[list[QuoteLineItemCreate]] = None
    # None/omitted keeps the quotation's items; a list (also []) replaces them all.
    not_included_items: Optional[list[QuotationNotIncludedItemCreate]] = None


class QuotationOut(QuotationBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    quote_number: str
    previous_version_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    line_items: list[QuoteLineItemOut] = []
    not_included_items: list[QuotationNotIncludedItemOut] = []
    customer: CustomerOut
    created_by: Optional[UserOut] = None

    @computed_field
    @property
    def subtotal(self) -> Decimal:
        return sum((li.line_total for li in self.line_items), Decimal("0"))

    @computed_field
    @property
    def tax_amount(self) -> Decimal:
        discounted = self.subtotal - (self.discount_amount or Decimal("0"))
        return discounted * (self.tax_rate_percent / Decimal("100"))

    @computed_field
    @property
    def total(self) -> Decimal:
        # Historical/imported quotes have no line items — fall back to the recorded total.
        if not self.line_items and self.historical_total_amount is not None:
            return self.historical_total_amount
        discounted = self.subtotal - (self.discount_amount or Decimal("0"))
        return discounted + self.tax_amount

    @computed_field
    @property
    def validity_days(self) -> Optional[int]:
        if self.valid_until is None:
            return None
        return (self.valid_until - self.created_at.date()).days

    @computed_field
    @property
    def days_to_event(self) -> Optional[int]:
        if self.valid_until is None or self.event_start_date is None:
            return None
        return (self.event_start_date - self.valid_until).days

    @computed_field
    @property
    def event_duration_days(self) -> Optional[int]:
        if self.event_start_date is None:
            return None
        end = self.event_end_date or self.event_start_date
        return (end - self.event_start_date).days + 1

    @computed_field
    @property
    def rental_period_days(self) -> Optional[int]:
        if self.event_duration_days is None:
            return None
        return self.installation_days + self.event_duration_days

    @computed_field
    @property
    def advance_payment_amount(self) -> Optional[Decimal]:
        if self.advance_payment_percent is None:
            return None
        return self.total * (self.advance_payment_percent / Decimal("100"))


class QuotationListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    quote_number: str
    previous_version_id: Optional[str] = None
    status: QuoteStatus
    event_name: Optional[str] = None
    event_venue: Optional[str] = None
    event_start_date: Optional[date] = None
    event_end_date: Optional[date] = None
    event_dates_text: Optional[str] = None
    currency: str
    tax_rate_percent: Decimal
    historical_total_amount: Optional[Decimal] = None
    discount_amount: Optional[Decimal] = None
    created_at: datetime
    customer: CustomerOut
    line_items: list[QuoteLineItemOut] = []

    @computed_field
    @property
    def subtotal(self) -> Decimal:
        return sum((li.line_total for li in self.line_items), Decimal("0"))

    @computed_field
    @property
    def net_total(self) -> Decimal:
        """Subtotal after the discount, before tax (same as QuotationOut's discounted amount)."""
        # Historical/imported quotes have no line items — fall back to the recorded total.
        if not self.line_items and self.historical_total_amount is not None:
            return self.historical_total_amount
        return self.subtotal - (self.discount_amount or Decimal("0"))

    @computed_field
    @property
    def total(self) -> Decimal:
        # Same calculation as QuotationOut.total: (subtotal - discount) + tax on the discounted amount.
        if not self.line_items and self.historical_total_amount is not None:
            return self.historical_total_amount
        discounted = self.subtotal - (self.discount_amount or Decimal("0"))
        tax_amount = discounted * (self.tax_rate_percent / Decimal("100"))
        return discounted + tax_amount


# --- Saved quotation PDFs ---

class QuotationPdfOut(BaseModel):
    """Metadata of a stored quotation PDF. The PDF bytes are only served by the download endpoint."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    quotation_id: str
    filename: str
    size_bytes: int
    created_at: datetime
    created_by: Optional[UserOut] = None


class QuotationDrawingOut(BaseModel):
    """Metadata of a quotation drawing. The image bytes are only served by the image endpoint."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    quotation_id: str
    filename: str
    content_type: str
    size_bytes: int
    sort_order: int
    created_at: datetime
    created_by: Optional[UserOut] = None


# --- Approved projects ---

class ProjectDocumentOut(BaseModel):
    """Metadata of a project document. The file bytes are only served by the download endpoint."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    quotation_id: str
    doc_type: ProjectDocType
    filename: str
    content_type: Optional[str] = None
    size_bytes: int
    note: Optional[str] = None
    created_at: datetime
    created_by: Optional[UserOut] = None


class ProjectStepOut(BaseModel):
    key: str
    label: str
    state: Literal["done", "missing", "not_required"]
    count: int


class ProjectSummaryOut(BaseModel):
    id: str  # the quotation id
    quote_number: str
    status: QuoteStatus
    customer: Optional[str] = None  # customer company_name
    event_name: Optional[str] = None
    event_start_date: Optional[date] = None
    event_end_date: Optional[date] = None
    total: Decimal
    currency: str
    advance_payment_percent: Optional[Decimal] = None
    project_year: Optional[int] = None  # manual year label, not derived from dates
    remaining_payment_amount: Optional[Decimal] = None  # NULL or 0 means fully paid
    marked_done: bool = False  # marked done by hand (documents not uploaded)
    moved_to_past: bool = False  # kept out of the "Done" list; still listed under Past projects
    approved_at: Optional[datetime] = None  # created_at of the earliest approval proof
    steps: list[ProjectStepOut]
    done_count: int
    required_count: int
    is_done: bool


class ProjectDetailOut(ProjectSummaryOut):
    documents: list[ProjectDocumentOut] = []
    pdfs: list[QuotationPdfOut] = []


class ProjectUpdate(BaseModel):
    """PATCH body for a project. Only the fields sent are changed; an explicit null clears
    project_year / remaining_payment_amount. marked_done must be true or false (null is rejected)."""
    project_year: Optional[int] = Field(None, ge=2000, le=2100)
    remaining_payment_amount: Optional[Decimal] = Field(None, ge=0)
    marked_done: Optional[bool] = None  # done by hand; is_done = marked_done OR all steps done

    @field_validator("marked_done")
    @classmethod
    def _marked_done_not_null(cls, value: Optional[bool]) -> bool:
        if value is None:
            raise ValueError("marked_done must be true or false")
        return value
