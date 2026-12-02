import re
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Quotation

STARTING_NUMBER = 9017

# A version number is "<base number>-V<n>": the original keeps its plain number (VZW-2026-9017) and
# its new versions are VZW-2026-9017-V1, -V2, ... Legacy imported numbers with a lowercase "-v<n>"
# (e.g. 24102501-v4) count as versions too; new numbers always use an uppercase V.
_VERSION_RE = re.compile(r"^(.*)-V(\d+)$", re.IGNORECASE)


def generate_quote_number(db: Session) -> str:
    """Format: VZW-YYYY-0001, sequential per year, starting from STARTING_NUMBER.

    Version numbers (VZW-YYYY-NNNN-V2, ...) and any other non-numeric suffixes are ignored.
    """
    year = datetime.utcnow().year
    prefix = f"VZW-{year}-"
    numbers = (
        db.query(Quotation.quote_number)
        .filter(Quotation.quote_number.like(f"{prefix}%"))
        .all()
    )
    suffixes = [n[len(prefix):] for (n,) in numbers]
    highest_number = max((int(s) for s in suffixes if s.isdigit()), default=0)
    next_number = max(highest_number + 1, STARTING_NUMBER)
    return f"{prefix}{next_number:04d}"


def base_quote_number(number: str) -> str:
    """Strip a trailing -V<n> (or legacy -v<n>) version suffix: 'VZW-2026-9017-V3' -> 'VZW-2026-9017'."""
    match = _VERSION_RE.match(number)
    return match.group(1) if match else number


def generate_version_number(db: Session, source_number: str) -> str:
    """Next version number for the quotation numbered source_number (itself possibly a version).

    Always derived from the base number: the first version is <base>-V1, and later ones take the
    highest existing version + 1, whichever version they are made from. Existing numbers are never
    reused or backfilled (a base that only has -V2 from the old scheme gets -V3 next).
    """
    base = base_quote_number(source_number)
    existing = []
    # ilike: Postgres LIKE is case-sensitive, and legacy versions may use a lowercase "-v".
    for (number,) in db.query(Quotation.quote_number).filter(Quotation.quote_number.ilike(f"{base}-V%")).all():
        match = _VERSION_RE.match(number)
        if match and match.group(1).upper() == base.upper():
            existing.append(int(match.group(2)))
    return f"{base}-V{max(existing, default=0) + 1}"
