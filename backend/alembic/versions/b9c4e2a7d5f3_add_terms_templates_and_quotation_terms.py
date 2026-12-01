"""add terms_templates table and per-quotation terms

Revision ID: b9c4e2a7d5f3
Revises: c2e8d4a7f5b3
Create Date: 2026-12-01 10:00:00.000000

Terms & Conditions become data: a terms_templates table, seeded with the text that used to be
hard-coded in templates/quotation.html as the single default template, and three columns on
quotations holding each quotation's own copy (terms_template_id, terms_title, terms_content).
Every existing quotation gets the seeded text, so its PDF looks the same as before.
The content markup is described in app.pdf.parse_terms.
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b9c4e2a7d5f3'
down_revision: Union[str, Sequence[str], None] = 'c2e8d4a7f5b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEED_ID = "6f1d2c3b-8a4e-4b7f-9c21-0d5e7a9b3c11"
SEED_NAME = "Standard LED rental terms"
SEED_TITLE = "Viziwall – LED Screen General Rental Terms & Conditions"
SEED_CONTENT = """# 1. Scope of Services
Viziwall provides supply, delivery, installation, commissioning, dismantling, and removal of LED screen systems, including technical support, as defined in the accepted quotation.

Audio systems and dynamic content changes are not included unless explicitly agreed in advance.

# 2. Customer Responsibilities
- In hanging led wall rentals the costs related to hanging services provided by the exhibition organizer are to be covered by the client.
- The Customer is responsible for ensuring the installation site is suitable, safe, accessible, level, and equipped with sufficient power.
- All images and video content must be delivered in correct format and resolution at least 7 days before the event.
- The Customer must ensure representatives are present during installation and commissioning.
- The Customer must provide entrance ticket for the event days for 2 technicians of Viziwall.

# 3. Changes & Additional Services
Any changes or additional services must be requested in writing and are subject to Viziwall’s approval and additional charges.

# 4. Prices & Payment Terms
- All prices and payment terms are based on the accepted quotation.
- Payments must be made by bank transfer only.
- Late payments incur 1.5% monthly interest.

# 5. Installation Site Requirements
The installation site must be fully prepared at least 2 days before the event, including:
- Clear access for transport
- Level and stable surfaces
- Adequate electrical supply

Viziwall is not liable for delays or issues caused by inadequate site conditions.

# 6. Installation, Support & Response Time
- Viziwall installs and commissions the systems using its own or subcontracted technicians.
- A technician will be available within the event region and reach the site within 2 hours after notification of a malfunction.
- Additional services beyond the agreed scope are subject to extra charges.

# 7. Risk, Ownership & Insurance
- All LED systems remain the property of Viziwall.
- Risk transfers to the Customer from installation until dismantling.
- The Customer must insure the equipment against fire, theft, vandalism, and accidental damage unless agreed as an additional service of Viziwall in the quotation.

# 8. Defects
Any defects must be reported immediately. Viziwall will remedy defects within 2 hours where reasonably possible.

# 9. Liability
- Viziwall’s maximum liability is limited to 100% of the net contract value.
- Viziwall is not liable for indirect or consequential damages, including loss of profit.

# 10. Force Majeure
Neither party is liable for failure or delay caused by force majeure events such as war, strikes, natural disasters, epidemics, power failures, or transport accidents.

# 11. Assignment
The Customer may not transfer this contract to third parties without Viziwall’s written approval.
"""


def upgrade() -> None:
    """Upgrade schema."""
    terms_templates = op.create_table(
        "terms_templates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    now = datetime.utcnow()
    op.bulk_insert(terms_templates, [{
        "id": SEED_ID, "name": SEED_NAME, "title": SEED_TITLE, "content": SEED_CONTENT,
        "is_default": True, "sort_order": 0, "created_at": now, "updated_at": now,
    }])

    with op.batch_alter_table("quotations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("terms_template_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("terms_title", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("terms_content", sa.Text(), nullable=True))

    # Existing quotations keep the terms they were printed with.
    op.execute(
        sa.text(
            "UPDATE quotations SET terms_template_id = :tid, terms_title = :title, terms_content = :content"
        ).bindparams(tid=SEED_ID, title=SEED_TITLE, content=SEED_CONTENT)
    )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("quotations", schema=None) as batch_op:
        batch_op.drop_column("terms_content")
        batch_op.drop_column("terms_title")
        batch_op.drop_column("terms_template_id")
    op.drop_table("terms_templates")
