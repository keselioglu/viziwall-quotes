import base64
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.config import settings

TEMPLATES_DIR = Path(__file__).parent / "templates"
_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))

# Embedded as a data URI rather than served as a separate static file: the /view
# endpoint returns raw HTML with no static-file route backing it, and a data URI
# means the logo renders identically whether viewed in-browser or printed, with
# no extra network request either way. Read once at import time — the file never
# changes at runtime.
_LOGO_SVG_PATH = Path(__file__).parent / "static" / "logo.svg"
_LOGO_DATA_URI = "data:image/svg+xml;base64," + base64.b64encode(_LOGO_SVG_PATH.read_bytes()).decode("ascii")

# Category short names for the auto-generated service description headline,
# in display order. "services" is deliberately excluded — it's not rented equipment.
CATEGORY_SHORT_NAMES = {
    "led_wall": "LED Wall",
    "displays": "Displays",
    "audio": "Audio",
    "it_equipment": "Equipment",
}


# Fallback product types (key, label) in display order, used when the caller doesn't
# pass the product_types table contents. Matches the seeds of the product_types table.
DEFAULT_PRODUCT_TYPES = [
    ("led_wall", "LED Wall Panels & Accessories"),
    ("displays", "TVs & Touch Screen Displays"),
    ("audio", "Audio"),
    ("it_equipment", "Laptops & Tablets"),
    ("services", "Services"),
]


def _category_labels_and_order(quotation, product_types) -> tuple[dict, list]:
    """Category titles and display order for the line-item tables.
    Any type used by a line item but missing from product_types is appended (labelled
    with its key) before 'Other', so line items are never silently dropped."""
    if product_types is None:
        product_types = DEFAULT_PRODUCT_TYPES
    labels = {}
    order = []
    for key, label in product_types:
        if key not in labels:
            labels[key] = label
            order.append(key)
    for li in quotation.line_items:
        key = li.product_type
        if key and key not in labels:
            labels[key] = str(key)
            order.append(key)
    labels["none"] = "Other"
    order.append("none")
    return labels, order


def _service_description_headline(quotation) -> str | None:
    present_types = {
        li.product_type for li in quotation.line_items if li.product_type is not None
    }
    short_names = [
        label for key, label in CATEGORY_SHORT_NAMES.items() if key in present_types
    ]
    if not short_names:
        return None
    if len(short_names) == 1:
        joined = short_names[0]
    else:
        joined = ", ".join(short_names[:-1]) + " & " + short_names[-1]
    return f"End-to-End {joined} Rental and Setup"


def parse_terms(content: str | None) -> list[dict]:
    """Parse Terms & Conditions text (quotation.terms_content / terms_templates.content) into blocks.

    The content is plain text (never HTML; the template escapes every piece):
    - a line starting with '# ' is a section heading (rendered as <h3>);
    - consecutive lines starting with '- ' form one bullet list (<ul><li>);
    - any other non-blank line is paragraph text; consecutive ones join (with a space) into one <p>;
    - blank lines separate blocks.

    Returns a list of {'type': 'heading', 'text': ...}, {'type': 'paragraph', 'text': ...}
    and {'type': 'list', 'items': [...]}.
    """
    blocks: list[dict] = []
    current: dict | None = None  # the open paragraph or list block, if any
    for raw in (content or "").splitlines():
        line = raw.strip()
        if not line:
            current = None
        elif line.startswith("# "):
            blocks.append({"type": "heading", "text": line[2:].strip()})
            current = None
        elif line.startswith("- "):
            if current is None or current["type"] != "list":
                current = {"type": "list", "items": []}
                blocks.append(current)
            current["items"].append(line[2:].strip())
        else:
            if current is None or current["type"] != "paragraph":
                current = {"type": "paragraph", "text": line}
                blocks.append(current)
            else:
                current["text"] += " " + line
    return blocks


def drawing_data_uris(drawings) -> list[str]:
    """data: URIs for the quotation's drawings (objects with content_type and content), in order.
    Items that already are strings (data URIs) are kept as they are."""
    return [
        d if isinstance(d, str)
        else f"data:{d.content_type};base64," + base64.b64encode(d.content).decode("ascii")
        for d in (drawings or [])
    ]


def render_quotation_html(quotation, product_types=None, drawings=None) -> str:
    """product_types: list of (key, label) in display order; None falls back to the built-in types.
    drawings: image data URIs (or QuotationDrawing objects), shown above the terms."""
    template = _env.get_template("quotation.html")
    category_labels, category_order = _category_labels_and_order(quotation, product_types)
    product_names = [
        li.product.name for li in quotation.line_items if li.product is not None
    ]
    has_26mm = any(name.lower().startswith("2.6mm") for name in product_names)
    has_19mm = any(name.lower().replace(" ", "").startswith("1.9mm") for name in product_names)
    return template.render(
        quotation=quotation,
        company_name=settings.company_name,
        company_email=settings.company_email,
        company_phone=settings.company_phone,
        company_address=settings.company_address,
        has_26mm_product=has_26mm,
        has_19mm_product=has_19mm,
        service_description_headline=_service_description_headline(quotation),
        logo_data_uri=_LOGO_DATA_URI,
        category_labels=category_labels,
        category_order=category_order,
        drawings=drawing_data_uris(drawings),
        terms_blocks=parse_terms(getattr(quotation, "terms_content", None)),
    )


def render_quotation_pdf(quotation, product_types=None, drawings=None) -> bytes:
    # Imported lazily: WeasyPrint needs native GTK/Pango libs that are only
    # guaranteed present on the Linux deployment target, not on every dev machine.
    from weasyprint import HTML

    html_content = render_quotation_html(quotation, product_types, drawings)
    return HTML(string=html_content, base_url=str(TEMPLATES_DIR)).write_pdf()
