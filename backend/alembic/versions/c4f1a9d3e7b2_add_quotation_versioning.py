"""add quotation versioning (superseded status, previous_version_id)

Revision ID: c4f1a9d3e7b2
Revises: b7d2e4f6a8c1
Create Date: 2026-11-30 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f1a9d3e7b2'
down_revision: Union[str, Sequence[str], None] = 'b7d2e4f6a8c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # New enum labels can't be added inside a transaction block in Postgres (see 2dfe782ec0e5).
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE quotestatus ADD VALUE IF NOT EXISTS 'superseded'")
    # SQLite stores the status column as a plain VARCHAR with no CHECK constraint: no change needed.

    with op.batch_alter_table("quotations") as batch_op:
        batch_op.add_column(sa.Column("previous_version_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_quotations_previous_version_id", "quotations", ["previous_version_id"], ["id"]
        )
        batch_op.create_index("ix_quotations_previous_version_id", ["previous_version_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("quotations") as batch_op:
        batch_op.drop_index("ix_quotations_previous_version_id")
        batch_op.drop_constraint("fk_quotations_previous_version_id", type_="foreignkey")
        batch_op.drop_column("previous_version_id")
    # The 'superseded' enum value is left in place on Postgres, as the earlier enum migrations do.
