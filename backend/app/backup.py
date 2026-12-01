"""Full logical backup of the database as a zip of JSON files.

The zip holds manifest.json plus tables/<table>.json for every table in Base.metadata (parents
before children, so a restore can insert them in file order). Each table file is a list of
{column: value} objects. Values are made JSON-safe: datetime/date/time as ISO strings, Decimal as
str, Enum as its .value, None as null and bytes (LargeBinary, e.g. drawings, stored PDFs and
project documents) as base64 strings. The manifest's "column_types" map tells a restore which
columns hold base64 bytes, Decimals or dates.

restore_backup() loads such a zip into an EMPTY database that is already at alembic head (see
scripts/restore_backup.py). It never overwrites business data: it refuses when any table holds rows,
except the tables that migrations seed with defaults (SEED_TABLES), whose seed rows are replaced by
the backup's rows.
"""
import base64
import datetime as dt
import decimal
import enum
import io
import json
import os
import warnings
import zipfile

from sqlalchemy import func, inspect, select, text
from sqlalchemy import types as sqltypes
from sqlalchemy.orm import Session

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.database import Base

FORMAT_VERSION = 1
SUPPORTED_FORMAT_VERSIONS = {1}
_BATCH_SIZE = 500

# Tables that `alembic upgrade head` fills with default rows (product categories, default terms).
# A fresh target is still "empty" when only these hold rows; restore replaces their rows.
SEED_TABLES = {"product_types", "terms_templates"}


class RestoreError(Exception):
    """The backup cannot be restored into the target; nothing was written."""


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


def decode_value(column, value):
    """Turn a JSON value from encode_value() back into the Python type of `column`."""
    if value is None:
        return None
    col_type = column.type
    if isinstance(col_type, sqltypes.Enum) and col_type.enum_class is not None:
        return col_type.enum_class(value)
    if isinstance(col_type, sqltypes.LargeBinary):
        return base64.b64decode(value)
    if isinstance(col_type, sqltypes.DateTime):
        return dt.datetime.fromisoformat(value)
    if isinstance(col_type, sqltypes.Date):
        return dt.date.fromisoformat(value)
    if isinstance(col_type, sqltypes.Time):
        return dt.time.fromisoformat(value)
    if isinstance(col_type, sqltypes.Numeric) and not isinstance(col_type, sqltypes.Float):
        return decimal.Decimal(str(value))
    return value


def read_manifest(zf: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(zf.read("manifest.json"))
    except KeyError:
        raise RestoreError("Not a backup zip: manifest.json is missing.") from None
    version = manifest.get("format_version")
    if version not in SUPPORTED_FORMAT_VERSIONS:
        raise RestoreError(f"Unknown backup format_version {version!r} (supported: {sorted(SUPPORTED_FORMAT_VERSIONS)}).")
    return manifest


def _target_revision(conn):
    if not inspect(conn).has_table("alembic_version"):
        return None
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _reset_pg_sequences(conn, tables) -> None:
    """After explicit-id inserts, move Postgres serial sequences past the highest id.
    Only autoincrement integer PKs have sequences (most PKs here are String(36) UUIDs)."""
    for table in tables:
        col = table.autoincrement_column
        if col is None:
            continue
        seq = conn.execute(text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": table.name, "c": col.name}).scalar()
        if seq is None:
            continue
        max_id = conn.execute(select(func.max(col))).scalar()
        conn.execute(text("SELECT setval(:s, :v, :called)"),
                     {"s": seq, "v": max_id if max_id is not None else 1, "called": max_id is not None})


def restore_backup(zip_bytes: bytes, engine) -> dict[str, int]:
    """Insert every table of a backup zip into the database behind `engine`, in one transaction.

    Raises RestoreError (writing nothing) when the zip is not a known backup format, the target is
    missing tables (not at alembic head) or any non-seed table in the target already has rows.
    Warns when the backup's alembic revision differs from the target's. Returns rows per table.
    """
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    manifest = read_manifest(zf)
    tables = Base.metadata.sorted_tables
    known = {t.name for t in tables}
    unknown = [name for name in manifest.get("tables", []) if name not in known]
    if unknown:
        raise RestoreError(f"Backup has tables this code does not know: {', '.join(unknown)}.")

    restored: dict[str, int] = {}
    with engine.begin() as conn:
        existing = set(inspect(conn).get_table_names())
        missing = [t.name for t in tables if t.name not in existing]
        if missing:
            raise RestoreError(
                f"Target is missing tables ({', '.join(missing)}). Run `alembic upgrade head` on it first.")

        non_empty = [t.name for t in tables if t.name not in SEED_TABLES
                     and conn.execute(select(func.count()).select_from(t)).scalar()]
        if non_empty:
            raise RestoreError(
                f"Target database is not empty ({', '.join(non_empty)} have rows). "
                "Restore only into a new, empty database; nothing was written.")

        target_rev = _target_revision(conn)
        if manifest.get("alembic_revision") != target_rev:
            warnings.warn(
                f"Backup alembic revision {manifest.get('alembic_revision')!r} differs from the target's "
                f"{target_rev!r}; continuing.", stacklevel=2)

        # Children first, so seed rows can be replaced without breaking foreign keys.
        for table in reversed(tables):
            if table.name in SEED_TABLES:
                conn.execute(table.delete())

        for table in tables:
            name = f"tables/{table.name}.json"
            if name not in zf.namelist():
                restored[table.name] = 0
                continue
            rows = json.loads(zf.read(name))
            batch = []
            for row in rows:
                extra = set(row) - set(table.columns.keys())
                if extra:
                    raise RestoreError(f"{table.name}: backup has unknown columns {sorted(extra)}.")
                batch.append({key: decode_value(table.columns[key], value) for key, value in row.items()})
            for start in range(0, len(batch), _BATCH_SIZE):
                conn.execute(table.insert(), batch[start:start + _BATCH_SIZE])
            restored[table.name] = len(batch)

        if conn.dialect.name == "postgresql":
            _reset_pg_sequences(conn, tables)
    return restored
