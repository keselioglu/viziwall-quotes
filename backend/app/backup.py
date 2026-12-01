"""Full logical backup of the database as a zip of JSON files.

The zip holds manifest.json plus tables/<table>.json for every table in Base.metadata (parents
before children, so a restore can insert them in file order). Each table file is a list of
{column: value} objects. Values are made JSON-safe: datetime/date/time as ISO strings, Decimal as
str, Enum as its .value, None as null and bytes (LargeBinary, e.g. drawings, stored PDFs and
project documents) as base64 strings. The manifest's "column_types" map tells a restore which
columns hold base64 bytes, Decimals or dates.
"""
import base64
import datetime as dt
import decimal
import enum
import io
import json
import os
import zipfile

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.database import Base

FORMAT_VERSION = 1
_BATCH_SIZE = 500


def encode_value(value):
    """One column value as a JSON-safe value."""
    if value is None:
        return None
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    return value


def _column_type_name(column) -> str:
    """Short type label for the manifest, e.g. "LargeBinary", "Numeric", "DateTime"."""
    for cls in type(column.type).__mro__:
        if cls.__module__.startswith("sqlalchemy.sql.sqltypes"):
            return cls.__name__
    return type(column.type).__name__


def _alembic_revision(db: Session):
    if not inspect(db.connection()).has_table("alembic_version"):
        return None
    return db.execute(text("SELECT version_num FROM alembic_version")).scalar()


def build_backup(db: Session) -> bytes:
    """Export every table in Base.metadata into a zip and return the zip bytes."""
    tables = Base.metadata.sorted_tables
    row_counts: dict[str, int] = {}
    column_types: dict[str, dict[str, str]] = {}

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for table in tables:
            columns = list(table.columns)
            column_types[table.name] = {c.name: _column_type_name(c) for c in columns}
            pk = list(table.primary_key.columns) or columns
            result = db.execute(select(table).order_by(*pk).execution_options(yield_per=_BATCH_SIZE))
            count = 0
            # Rows are written one at a time so large binary columns are not all held as JSON at once.
            with zf.open(f"tables/{table.name}.json", "w") as fh:
                fh.write(b"[")
                for row in result:
                    mapping = row._mapping
                    record = {c.name: encode_value(mapping[c]) for c in columns}
                    fh.write((b",\n" if count else b"\n") + json.dumps(record, ensure_ascii=False).encode("utf-8"))
                    count += 1
                fh.write(b"\n]\n" if count else b"]\n")
            row_counts[table.name] = count

        manifest = {
            "format_version": FORMAT_VERSION,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "alembic_revision": _alembic_revision(db),
            "app_commit": os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "unknown",
            "dialect": db.get_bind().dialect.name,
            "tables": [t.name for t in tables],
            "row_counts": row_counts,
            "column_types": column_types,
            "binary_encoding": "base64",
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))

    return buffer.getvalue()
