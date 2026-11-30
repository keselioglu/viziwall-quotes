"""add invoice details and second contact to customers

Revision ID: d7e2b5c8a1f4
Revises: c4f1a9d3e7b2
Create Date: 2026-11-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd7e2b5c8a1f4'
down_revision: Union[str, Sequence[str], None] = 'c4f1a9d3e7b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("customers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("invoice_address", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("vat_number", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("company_reg_number", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("contact2_name", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("contact2_email", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("contact2_phone", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("customers", schema=None) as batch_op:
        batch_op.drop_column("contact2_phone")
        batch_op.drop_column("contact2_email")
        batch_op.drop_column("contact2_name")
        batch_op.drop_column("company_reg_number")
        batch_op.drop_column("vat_number")
        batch_op.drop_column("invoice_address")
