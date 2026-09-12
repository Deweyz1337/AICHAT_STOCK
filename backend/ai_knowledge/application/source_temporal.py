"""Conservative source-time eligibility shared by R1 and R2 adapters."""

from datetime import date, datetime
import re

from ai_knowledge.domain.financial_vocabulary import fold_financial_text


def official_publication_date(metadata: dict | None) -> date | None:
    """Read the declared official date; internal lifecycle timestamps do not qualify.

    ``official_published_at`` is the source metadata key also consumed by graph
    staging. A missing, malformed or timezone-free timestamp cannot prove a
    historical cutoff. Date-only values explicitly describe a publication day.
    """
    raw = (metadata or {}).get("official_published_at")
    if not isinstance(raw, str):
        return None
    try:
        if len(raw) == 10:
            return date.fromisoformat(raw)
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.date()
    except ValueError:
        return None


def publication_within_cutoff(metadata: dict | None, cutoff: date) -> bool:
    published = official_publication_date(metadata)
    return published is not None and published <= cutoff


def column_matches_period_kind(path, period_kind: str) -> bool:
    """Require source-column proof of duration basis, separate from end date."""
    joined = fold_financial_text(" ".join(path))
    ytd = bool(re.search(r"\b(?:luy ke|ytd|year to date|9 thang|6 thang|chin thang|sau thang|nine months|six months)\b", joined))
    quarter = bool(re.search(r"\b(?:quy|quarter|q[1-4]|3 thang|ba thang|three months)\b", joined))
    annual = bool(re.search(r"\b(?:nam|year|annual|12 thang|muoi hai thang|twelve months)\b", joined)) and not quarter and not ytd
    return {"quarter": quarter and not ytd, "year_to_date": ytd, "annual": annual}.get(period_kind, False)
