"""add marked_done to quotations and mark old 2026 projects done

Revision ID: d5a8f2c6e9b4
Revises: b9c4e2a7d5f3
Create Date: 2026-12-01 12:00:00.000000

marked_done marks a project done by hand when its documents are not uploaded. Old 2026 projects
have no uploaded documents, so every approved 2026 project is marked done here, except the ones in
EXEMPT_QUOTE_NUMBERS.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5a8f2c6e9b4'
down_revision: Union[str, Sequence[str], None] = 'b9c4e2a7d5f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# These 2026 projects are still waiting for final payment, so they stay in progress. Matched without
# hyphens and case (quote numbers are stored like "26-090102-v2"), so "26-200501v2" also matches
# "26-200501-V2", and "2026-9029" also matches "VZW-2026-9029".
EXEMPT_QUOTE_NUMBERS = ('26-200501v2', '2026-9029')
EXEMPT_KEYS = tuple(q.replace('-', '').lower() for q in EXEMPT_QUOTE_NUMBERS) + ('vzw20269029',)


def upgrade() -> None:
    with op.batch_alter_table('quotations') as batch_op:
        batch_op.add_column(sa.Column('marked_done', sa.Boolean(), nullable=False, server_default=sa.false()))

    # The boolean goes through a bound parameter so it works on both SQLite and Postgres.
    op.get_bind().execute(
        sa.text(
            "UPDATE quotations SET marked_done = :done "
            "WHERE status = 'approved' AND project_year = 2026 "
            "AND lower(replace(quote_number, '-', '')) NOT IN :exempt"
        ).bindparams(
            sa.bindparam('done', True, type_=sa.Boolean),
            sa.bindparam('exempt', list(EXEMPT_KEYS), expanding=True),
        )
    )


def downgrade() -> None:
    with op.batch_alter_table('quotations') as batch_op:
        batch_op.drop_column('marked_done')
