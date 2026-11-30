"""add project year and remaining payment to quotations

Revision ID: a6d3f1c9e8b4
Revises: f3a8c6d2b9e1
Create Date: 2026-11-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a6d3f1c9e8b4'
down_revision: Union[str, Sequence[str], None] = 'f3a8c6d2b9e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("quotations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("project_year", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("remaining_payment_amount", sa.Numeric(precision=10, scale=2), nullable=True))

    # Existing approved projects get the year label 2026. The status column stores the enum
    # name ('approved') on SQLite and on Postgres (quotestatus), so the plain literal works on both.
    op.execute(sa.text(
        "UPDATE quotations SET project_year = 2026 WHERE status = 'approved' AND project_year IS NULL"
    ))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("quotations", schema=None) as batch_op:
        batch_op.drop_column("remaining_payment_amount")
        batch_op.drop_column("project_year")
