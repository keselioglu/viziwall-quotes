"""add moved_to_past to quotations and move every currently done project to Past projects

Revision ID: a7c3e9d2f5b8
Revises: e6b3c9f1a4d7
Create Date: 2026-12-07 12:00:00.000000

Owner request 2026-12-07: empty the Approved Projects "Done" list once by moving every project that
is done now to Past projects; projects finished after this show in Done as normal. A project is done
when it is marked done by hand OR all its required document steps have a file, the same rule as
app.routers.projects._build_summaries: quotation PDF, approval proof, final invoice and final payment
proof always; advance invoice and advance payment proof only when advance_payment_percent is not
null and not 0. The flag only hides a project from Done; Past projects still lists it.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7c3e9d2f5b8'
down_revision: Union[str, Sequence[str], None] = 'e6b3c9f1a4d7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_doc(doc_type: str) -> str:
    return (
        "EXISTS (SELECT 1 FROM project_documents d "
        f"WHERE d.quotation_id = quotations.id AND d.doc_type = '{doc_type}')"
    )


HAS_PDF = "EXISTS (SELECT 1 FROM quotation_pdfs p WHERE p.quotation_id = quotations.id)"
ALL_STEPS_DONE = (
    f"({HAS_PDF} AND {_has_doc('approval_proof')} AND {_has_doc('final_invoice')} "
    f"AND {_has_doc('final_payment_proof')} "
    f"AND (COALESCE(advance_payment_percent, 0) = 0 "
    f"OR ({_has_doc('advance_invoice')} AND {_has_doc('advance_payment_proof')})))"
)


def upgrade() -> None:
    with op.batch_alter_table('quotations') as batch_op:
        batch_op.add_column(sa.Column('moved_to_past', sa.Boolean(), nullable=False, server_default=sa.false()))

    # Booleans go through bound parameters so this works on both SQLite and Postgres.
    op.get_bind().execute(
        sa.text(
            "UPDATE quotations SET moved_to_past = :yes "
            f"WHERE status = 'approved' AND (marked_done = :yes OR {ALL_STEPS_DONE})"
        ).bindparams(sa.bindparam('yes', True, type_=sa.Boolean))
    )


def downgrade() -> None:
    with op.batch_alter_table('quotations') as batch_op:
        batch_op.drop_column('moved_to_past')
