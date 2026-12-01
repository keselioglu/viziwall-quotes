"""
Restores a backup zip (downloaded from the app's Backup page / GET /api/backup) into a NEW, EMPTY
database: a local SQLite file or a fresh Postgres.

The target must already be at alembic head. Either run `python -m alembic upgrade head` against it
first (with DATABASE_URL set to the target), or pass --upgrade and this script runs it through the
alembic API. The script refuses (exit code 1, nothing written) when any business table in the target
already has rows, so it can never overwrite data. The rows that migrations seed (product types,
default terms) are replaced by the backup's.

Usage (run from backend/):
    python scripts/restore_backup.py <backup.zip> <target DATABASE_URL> [--upgrade]
    python scripts/restore_backup.py viziwall-backup-20261201-120000.zip sqlite:///./restored.db --upgrade
"""
import argparse
import os
import sys
import warnings
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Restore a Viziwall backup zip into an empty database.")
    parser.add_argument("backup", type=Path, help="backup zip file")
    parser.add_argument("database_url", help="target database URL (must be a new, empty database)")
    parser.add_argument("--upgrade", action="store_true",
                        help="run `alembic upgrade head` on the target first if it is behind")
    args = parser.parse_args(argv)

    # app.config reads DATABASE_URL at import time; point it at the target so alembic's env.py
    # (which uses app.config.settings) migrates the target and nothing else.
    os.environ["DATABASE_URL"] = args.database_url
    os.environ.setdefault("SECRET_KEY", "restore-script")
    sys.path.insert(0, str(BACKEND_DIR))

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, func, inspect, select, text

    from app.backup import SEED_TABLES, RestoreError, restore_backup
    from app.database import Base

    if not args.backup.is_file():
        print(f"Backup file not found: {args.backup}", file=sys.stderr)
        return 1

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()

    engine = create_engine(args.database_url)
    try:
        with engine.connect() as conn:
            insp = inspect(conn)
            names = set(insp.get_table_names())
            current = (conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                       if "alembic_version" in names else None)
            # Check for existing data before touching the schema at all.
            non_empty = [t.name for t in Base.metadata.sorted_tables
                         if t.name in names and t.name not in SEED_TABLES
                         and conn.execute(select(func.count()).select_from(t)).scalar()]
        if non_empty:
            print(f"Refusing: target database is not empty ({', '.join(non_empty)} have rows). "
                  "Nothing was written.", file=sys.stderr)
            return 1

        if current != head:
            if not args.upgrade:
                print(f"Target is at alembic revision {current!r}, head is {head!r}.\n"
                      "Run `python -m alembic upgrade head` with DATABASE_URL set to the target, "
                      "or re-run this script with --upgrade.", file=sys.stderr)
                return 1
            print(f"Upgrading target from {current!r} to {head!r} ...")
            command.upgrade(cfg, "head")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            counts = restore_backup(args.backup.read_bytes(), engine)
        for w in caught:
            print(f"WARNING: {w.message}", file=sys.stderr)
    except RestoreError as exc:
        print(f"Refusing: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    for name, count in counts.items():
        print(f"  {name}: {count}")
    print(f"Restored {sum(counts.values())} rows into {len(counts)} tables.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
