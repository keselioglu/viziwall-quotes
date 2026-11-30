"""add product_types table, make products.product_type a plain string

Revision ID: f3a8c6d2b9e1
Revises: d7e2b5c8a1f4
Create Date: 2026-11-30 10:00:00.000000

Product types become data: a product_types table (seeded with the 5 built-in types)
and products.product_type changes from the producttype enum to VARCHAR(64) holding a
product_types.key. The API validates the key (no DB foreign key).
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3a8c6d2b9e1'
down_revision: Union[str, Sequence[str], None] = 'd7e2b5c8a1f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


BUILTIN_TYPES = [
    ("led_wall", "LED Wall Panels & Accessories", 10),
    ("displays", "TVs & Touch Screen Displays", 20),
    ("audio", "Audio", 30),
    ("it_equipment", "Laptops & Tablets", 40),
    ("services", "Services", 50),
]
BUILTIN_KEYS = tuple(key for key, _, _ in BUILTIN_TYPES)
INDEX_NAME = "ix_products_product_type"


def upgrade() -> None:
    """Upgrade schema."""
    product_types = op.create_table(
        "product_types",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )
    now = datetime.utcnow()
    op.bulk_insert(
        product_types,
        [{"key": key, "label": label, "sort_order": order, "created_at": now} for key, label, order in BUILTIN_TYPES],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "products",
            "product_type",
            existing_nullable=False,
            type_=sa.String(length=64),
            postgresql_using="product_type::text",
        )
        # The column no longer depends on the enum type, so it can go.
        op.execute("DROP TYPE IF EXISTS producttype")
    else:
        with op.batch_alter_table("products", schema=None) as batch_op:
            batch_op.alter_column(
                "product_type",
                existing_type=sa.Enum(*BUILTIN_KEYS, name="producttype"),
                existing_nullable=False,
                type_=sa.String(length=64),
            )

    op.create_index(INDEX_NAME, "products", ["product_type"], unique=False)


def downgrade() -> None:
    """Downgrade schema. Lossy: products with a custom type are moved to 'services'."""
    keys_sql = ", ".join(f"'{key}'" for key in BUILTIN_KEYS)
    op.execute(f"UPDATE products SET product_type = 'services' WHERE product_type NOT IN ({keys_sql})")

    op.drop_index(INDEX_NAME, table_name="products")

    bind = op.get_bind()
    enum_type = sa.Enum(*BUILTIN_KEYS, name="producttype")
    if bind.dialect.name == "postgresql":
        enum_type.create(bind, checkfirst=True)
        op.alter_column(
            "products",
            "product_type",
            existing_type=sa.String(length=64),
            existing_nullable=False,
            type_=enum_type,
            postgresql_using="product_type::producttype",
        )
    else:
        with op.batch_alter_table("products", schema=None) as batch_op:
            batch_op.alter_column(
                "product_type",
                existing_type=sa.String(length=64),
                existing_nullable=False,
                type_=enum_type,
            )

    op.drop_table("product_types")
