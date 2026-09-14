"""Conservative source-time eligibility shared by R1 and R2 adapters."""

from datetime import date, datetime
from calendar import monthrange
import re

from ai_knowledge.domain.financial_vocabulary import fold_financial_text


def explicit_quarter_period(path) -> date | None:
    """Resolve only one explicitly named quarter and year, including Roman quarters."""
    if isinstance(path, str):
        path = (path,)
    joined = fold_financial_text(" ".join(str(part) for part in path))
    roman = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
    quarters = {
        roman[token] if token in roman else int(token)
        for token in re.findall(r"\b(?:quy|quarter|q)\s*(iv|iii|ii|i|[1-4])\b", joined)
    }
    years = set(re.findall(r"\b20\d{2}\b", joined))
    if len(quarters) != 1 or len(years) != 1:
        return None
    year, month = int(next(iter(years))), next(iter(quarters)) * 3
    return date(year, month, monthrange(year, month)[1])


def column_period_conflicts(path, period: date | None) -> bool:
    """Reject a demonstrable contradiction; absence of a label is not proof."""
    stated = explicit_quarter_period(path)
    return stated is not None and period is not None and stated != period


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
