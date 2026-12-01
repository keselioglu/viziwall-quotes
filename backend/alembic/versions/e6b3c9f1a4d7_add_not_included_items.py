"""add not_included_items list and per-quotation copies

Revision ID: e6b3c9f1a4d7
Revises: d5a8f2c6e9b4
Create Date: 2026-12-01 12:00:00.000000

A reusable "Not Included items & services" list (not_included_items) and each quotation's own copy
of the items it uses (quotation_not_included_items). quotation_not_included_items.item_id is a plain
string (no FK) so a list item can be deleted without touching quotations. No seed rows.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e6b3c9f1a4d7'
down_revision: Union[str, Sequence[str], None] = 'd5a8f2c6e9b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'not_included_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'quotation_not_included_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('quotation_id', sa.String(length=36), nullable=False),
        sa.Column('item_id', sa.String(length=36), nullable=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
        sa.ForeignKeyConstraint(['quotation_id'], ['quotations.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_quotation_not_included_items_quotation_id'), 'quotation_not_included_items', ['quotation_id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_quotation_not_included_items_quotation_id'), table_name='quotation_not_included_items')
    op.drop_table('quotation_not_included_items')
    op.drop_table('not_included_items')
