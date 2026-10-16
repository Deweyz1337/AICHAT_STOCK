from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from django.conf import settings

from ai_chat.models import LocalStructuredFinancialFact
from ai_chat.domain.intent import narrow_metric_obligations
from ai_knowledge.infrastructure.repository import source_versions_within_cutoff
from ai_knowledge.application.source_temporal import column_matches_period_kind, column_period_conflicts, explicit_quarter_period
from clawdata.financial_facts import METRICS, FinancialMetric, resolve_metric_keys


PROJECTION_VERSION = "local-r1-projection/v2"
_METRICS = {metric.key: metric for metric in METRICS}
_STATEMENT_FAMILY = {
    "balance_sheet": "balance_sheet",
    "income_statement": "income_statement",
    "cash_flow": "cash_flow",
}
_COMPARISON_MARKERS = (
    "so sanh",
    "chenh lech",
    "tang giam",
    "thay doi %",
    "% tang",
    "% giam",
)

# The R1 projection intentionally stores the accepted numeric cell and its
# provenance, but not the typed-table coordinate contract (measure/table
# title/row and column paths).  Margin lending is governed by the carrying
# amount coordinate in the note table; sending it through R1 would therefore
# expose a correct number without enough basis metadata for publication.  Let
# the canonical R2 note executor resolve this metric so its claim and receipt
# retain the source coordinate instead of manufacturing it at the R1 boundary.
_NOTE_COORDINATE_METRICS = frozenset({"margin_lending"})


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(char) != "Mn"
    )
    return re.sub(r"[^a-z0-9%]+", " ", normalized).strip()


def _metric_for_row(row_label: str, table_family: str) -> FinancialMetric | None:
    """Map a source row only when one longest governed alias wins.

    Longest-match preference prevents a broad alias such as ``doanh thu``
    from stealing ``doanh thu thuần``.  A tie is ambiguous and is rejected.
    """

    folded_row = _fold(row_label)
    if not folded_row:
        return None
    matches: list[tuple[int, FinancialMetric]] = []
    for metric in METRICS:
        expected_family = _STATEMENT_FAMILY.get(metric.statement_type or "")
        if table_family == "loans_and_credit_quality":
            # Margin balances are disclosed in loan notes; don't project
            # unrelated bank loans, advances or totals as margin lending.
            if metric.key != "margin_lending":
                continue
            expected_family = "loans_and_credit_quality"
        if metric.source != "statement" or expected_family != table_family:
            continue
        for raw_alias in (metric.label, *metric.aliases):
            alias = _fold(raw_alias)
            if not alias:
                continue
            if (
                folded_row == alias
                or folded_row.startswith(f"{alias} ")
                or folded_row.endswith(f" {alias}")
            ):
                matches.append((len(alias), metric))
    if not matches:
        return None
    best_length = max(length for length, _metric in matches)
    winners = {metric.key: metric for length, metric in matches if length == best_length}
    return next(iter(winners.values())) if len(winners) == 1 else None


def _period_from_cell(cell: dict[str, Any]) -> date | None:
    stated_quarter = explicit_quarter_period(cell.get("column_path") or ())
    if stated_quarter:
        return stated_quarter
    raw_column = " ".join(str(item) for item in (cell.get("column_path") or ()))
    column = _fold(raw_column)
    quarter = re.search(r"(?:^| )(?:q|quy)\s*([1-4])(?: |/|-)*(?:nam )?(20\d{2})(?: |$)", column)
    if quarter:
        month = int(quarter.group(1)) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(int(quarter.group(2)), month, day)
    # Preserve separators until date parsing. Folding punctuation first made
    # 31/12/2024 invisible and silently reused the document's current period.
    explicit_dates = re.findall(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", raw_column)
    explicit_dates += [(d,m,y) for y,m,d in re.findall(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)",raw_column)]
    explicit_dates += re.findall(r"\bngay (\d{1,2}) thang (\d{1,2}) nam (20\d{2})\b",column)
    if explicit_dates:
        try:
            dates = {date(int(y), int(m), int(d)) for d,m,y in explicit_dates}
            return next(iter(dates)) if len(dates) == 1 else None
        except ValueError:
            return None
    annual = re.search(r"(?:^| )nam (20\d{2})(?: |$)", column)
    if annual:
        return date(int(annual.group(1)), 12, 31)
    try:
        return date.fromisoformat(str(cell.get("period") or ""))
    except ValueError:
        return None


def _cell_is_primary_value(cell: dict[str, Any]) -> bool:
    if cell.get("role") != "data" or cell.get("status") != "numeric":
        return False
    if str(cell.get("position") or "").casefold() == "opening":
        return False
    column = _fold(" ".join(str(item) for item in (cell.get("column_path") or ())))
    return not any(marker in column for marker in _COMPARISON_MARKERS)


def statement_row_codes(contract):
    codes = {}
    if contract.get('table_family') != 'balance_sheet':
        return codes
    for cell in contract.get('cells') or ():
        if not isinstance(cell, dict):
            continue
        # Some parsers retain the code in the row axis; others retain a
        # separate reference column. Both refer to the same source dimension.
        for part in cell.get('row_path') or ():
            if re.fullmatch(r'\d{3}', str(part).strip()):
                codes.setdefault(cell.get('row_index'), set()).add(str(part).strip())
        if cell.get('role') == 'reference' and _fold(' '.join(cell.get('column_path') or ())) in {'ma so','code'}:
            codes.setdefault(cell.get('row_index'), set()).add(str(cell.get('raw_value') or '').strip())
    return codes


def inventory_equation_failures(contract, codes):
    groups = defaultdict(dict)
    for cell in contract.get('cells') or ():
        if not isinstance(cell, dict) or cell.get('role') != 'data' or cell.get('status') != 'numeric':
            continue
        code = codes.get(cell.get('row_index'), set())
        if len(code) != 1 or next(iter(code)) not in {'140','141','149'}:
            continue
        key = (tuple(cell.get('column_path') or ()), cell.get('period'), cell.get('unit'))
        groups[key].setdefault(next(iter(code)), []).append(cell)
    rejected = set()
    for group in groups.values():
        if not all(len(group.get(code, [])) == 1 for code in ('140','141','149')):
            continue
        try:
            net, gross, allowance = [Decimal(group[code][0]['normalized_value']) for code in ('140','141','149')]
        except (KeyError, InvalidOperation):
            continue
        if net != gross + allowance or allowance > 0:
            rejected.update(c['cell_id'] for cells in group.values() for c in cells)
    return rejected


def project_typed_contract(
    *,
    contract: dict[str, Any],
    tenant_key: str,
    corpus_id: str,
    ticker: str,
    document_period_end: date,
    report_type: str,
    consolidated: bool,
    document_version_id: str,
    source_uri: str,
    source_file: str,
    source_sha256: str,
    chunk_id: str,
    page_start: int | None,
    page_end: int | None,
) -> list[LocalStructuredFinancialFact]:
    """Convert one eligible typed table into conservative R1 facts."""

    if not contract.get("searchable") or contract.get("validation_issues"):
        return []
    table_family = str(contract.get("table_family") or "")
    if table_family not in {*_STATEMENT_FAMILY.values(), "loans_and_credit_quality"}:
        return []
    contract_unit = str(contract.get("unit") or "")
    contract_unit_folded = _fold(contract_unit)
    table_id = str(contract.get("table_id") or "")
    if not table_id:
        return []
    output: list[LocalStructuredFinancialFact] = []
    statement_codes = statement_row_codes(contract)
    inconsistent_inventory = inventory_equation_failures(contract, statement_codes)
    for cell in contract.get("cells") or ():
        if not isinstance(cell, dict) or not _cell_is_primary_value(cell):
            continue
        if cell.get('cell_id') in inconsistent_inventory:
            continue
        if table_family == "loans_and_credit_quality" and cell.get("measure") != "carrying_amount":
            continue
        confidence = Decimal(str(cell.get("confidence") or "0"))
        if confidence < Decimal("0.90"):
            continue
        row_label = " / ".join(str(item) for item in (cell.get("row_path") or ()) if str(item).strip())
        metric = _metric_for_row(row_label, table_family)
        codes = statement_codes.get(cell.get('row_index'), set())
        if len(codes) == 1 and metric and metric.key in {'net_inventories', 'inventory_at_cost', 'inventory_allowance'}:
            # Statement rows 140 and 141 may both be labelled "Hàng tồn kho".
            # A governed source code distinguishes the subtotal from gross cost;
            # never select one of conflicting values by magnitude.
            inventory_key = {'140': 'net_inventories', '141': 'inventory_at_cost', '149': 'inventory_allowance'}.get(next(iter(codes)))
            if inventory_key:
                metric = _METRICS[inventory_key]
        if metric is None:
            continue
        cell_unit = str(cell.get("unit") or contract_unit)
        effective_unit = _fold(cell_unit or contract_unit)
        # A monetary metric projected from a percent table is a parser/type
        # mismatch.  Reject it instead of returning a plausible wrong number.
        if metric.unit != "%" and ("%" in effective_unit or "%" in contract_unit_folded):
            continue
        if metric.unit.startswith("VND") and effective_unit and not any(
            marker in effective_unit
            for marker in ("vnd", "dong", "nghin", "trieu", "ty", "co phieu", "share")
        ):
            continue
        period_end = _period_from_cell(cell)
        if period_end is None:
            continue
        try:
            value = Decimal(str(cell.get("normalized_value")))
        except (InvalidOperation, TypeError, ValueError):
            continue
        cell_id = str(cell.get("cell_id") or "")
        if not cell_id:
            continue
        output.append(LocalStructuredFinancialFact(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            ticker=ticker.upper(),
            metric_key=metric.key,
            period_end=period_end,
            document_period_end=document_period_end,
            value=value,
            unit=metric.unit,
            currency=str(cell.get("currency") or contract.get("currency") or ""),
            consolidated=consolidated,
            report_type=report_type,
            table_family=table_family,
            row_label=row_label[:500],
            column_label=" / ".join(str(item) for item in (cell.get("column_path") or ()))[:500],
            position=str(cell.get("position") or "")[:24],
            confidence=confidence,
            document_version_id=document_version_id,
            chunk_id=chunk_id,
            table_id=table_id,
            cell_id=cell_id,
            source_uri=source_uri,
            source_file=source_file,
            source_locator=str(contract.get("source_locator") or "")[:1000],
            source_sha256=source_sha256,
            page_start=page_start,
            page_end=page_end,
            projection_version=PROJECTION_VERSION,
        ))
    return output


class LocalStructuredFinancialRepository:
    """R1 financial port backed by the local, provenance-preserving projection."""

    def __init__(self, *, tenant_key: str = "public", corpus_id: str | None = None, database_alias: str = "default"):
        self.tenant_key = tenant_key
        self.corpus_id = corpus_id or str(getattr(settings, "AI_KNOWLEDGE_CORPUS_ID", ""))
        self.database_alias = database_alias

    def _base(self):
        return LocalStructuredFinancialFact.objects.using(self.database_alias).filter(
            tenant_key=self.tenant_key,
            corpus_id=self.corpus_id,
        )

    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]:
        return resolve_metric_keys(None, user_message=text)

    def ticker_universe(self) -> set[str]:
        from ai_knowledge.db_router import knowledge_database_alias
        from ai_knowledge.models import KnowledgeDocument
        # A recognized issuer need not already have a normalized financial
        # cell. Keep issuer identity independent from R1 metric coverage.
        issuers = KnowledgeDocument.objects.using(knowledge_database_alias()).filter(
            tenant_key=self.tenant_key, corpus_id=self.corpus_id,
            versions__is_active=True, versions__lifecycle="published",
        ).values_list("ticker", flat=True).distinct()
        return set(self._base().values_list("ticker", flat=True).distinct()) | set(issuers)

    def probe_coverage(self, obligation, *, tenant_key: str = "public") -> bool:
        query = str(getattr(obligation, "query_text", "") or "")
        requirements = getattr(obligation, "requirements", None)
        if requirements is not None:
            if requirements.unresolved:
                return False
            metrics = requirements.metric_keys
        else:
            metrics, _unknown = self.resolve_metric_keys(query)
            metrics = narrow_metric_obligations(query, metrics)
        # A source-specific coordinate is part of the accepted answer for
        # margin lending (carrying amount, closing row/column).  The local R1
        # projection has no typed-table measure or table title, so its numeric
        # coverage must not outrank the canonical note-coordinate path.
        if _NOTE_COORDINATE_METRICS.intersection(metrics):
            return False
        entities = tuple(str(item).upper() for item in (getattr(obligation, "entities", ()) or ()))
        if not metrics or not entities:
            return False
        rows = self._base().filter(ticker__in=entities, metric_key__in=metrics)
        raw_period = "" if requirements is not None else str(getattr(obligation, "period", "") or "").strip()
        exact_period = None
        if re.fullmatch(r"20\d{2}", raw_period):
            exact_period = date(int(raw_period), 12, 31)
        else:
            for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
                try:
                    exact_period = datetime.strptime(raw_period, fmt).date()
                    break
                except ValueError:
                    continue
        if exact_period is not None:
            rows = rows.filter(period_end=exact_period)
        if requirements is not None:
            periods = requirements.requested_periods or (
                (requirements.requested_period,) if requirements.requested_period else ()
            )
            if periods:
                rows = rows.filter(period_end__in=periods)
            scope = requirements.requested_scope
            if scope is not None:
                rows = rows.filter(consolidated=scope == "consolidated")
            if requirements.knowledge_as_of:
                try:
                    cutoff = date.fromisoformat(requirements.knowledge_as_of)
                except ValueError:
                    return False
                admitted = source_versions_within_cutoff(
                    tenant_key=self.tenant_key, corpus_id=self.corpus_id,
                    cutoff=cutoff,
                    version_ids=rows.values_list("document_version_id", flat=True).distinct(),
                )
                rows = rows.filter(document_version_id__in=tuple(admitted))
            if requirements.period_kind:
                eligible_cells = [cell_id for cell_id, key, column in rows.values_list("cell_id", "metric_key", "column_label") if (
                    _METRICS.get(key) is not None and (
                        _METRICS[key].statement_type not in {"income_statement", "cash_flow"}
                        or column_matches_period_kind((column,), requirements.period_kind)
                    )
                )]
                rows = rows.filter(cell_id__in=eligible_cells)
        eligible_cells = [cell_id for cell_id, column, period in rows.values_list("cell_id", "column_label", "period_end")
                          if not column_period_conflicts((column,), period)]
        rows = rows.filter(cell_id__in=eligible_cells)
        available = set(
            rows
            .values_list("ticker", "metric_key")
            .distinct()
        )
        if requirements is not None and periods:
            available_periods = set(rows.values_list("ticker", "metric_key", "period_end").distinct())
            return all((ticker, metric, period) in available_periods for ticker in entities for metric in metrics for period in periods)
        return all((ticker, metric) in available for ticker in entities for metric in metrics)

    @staticmethod
    def _period_label(row: LocalStructuredFinancialFact) -> str:
        if "annual" in row.report_type:
            return "FY"
        return f"Q{((row.period_end.month - 1) // 3) + 1}"

    @staticmethod
    def _select_one(rows: Iterable[LocalStructuredFinancialFact]) -> LocalStructuredFinancialFact | None:
        rows = list(rows)
        if not rows:
            return None
        latest_period = max(row.period_end for row in rows)
        rows = [row for row in rows if row.period_end == latest_period]
        consolidated = [row for row in rows if row.consolidated]
        if consolidated:
            rows = consolidated
        exact_document_period = [row for row in rows if row.document_period_end == row.period_end]
        if exact_document_period:
            rows = exact_document_period
        values = {row.value for row in rows}
        if len(values) != 1:
            return None
        return max(rows, key=lambda row: (row.document_period_end, row.confidence, row.chunk_id))

    def _rows_for(self, ticker: str, metric_keys: Iterable[str], as_of: date, *, knowledge_as_of: date | None = None, scope: str | None = None, period_kind: str | None = None) -> dict[str, list[LocalStructuredFinancialFact]]:
        grouped: dict[str, list[LocalStructuredFinancialFact]] = defaultdict(list)
        rows = self._base().filter(
            ticker=ticker.upper(),
            metric_key__in=tuple(metric_keys),
            period_end__lte=as_of,
        )
        if scope is not None:
            if scope not in {"consolidated", "separate"}:
                return grouped
            rows = rows.filter(consolidated=scope == "consolidated")
        publications = {}
        if knowledge_as_of is not None:
            publications = source_versions_within_cutoff(
                tenant_key=self.tenant_key, corpus_id=self.corpus_id, ticker=ticker,
                cutoff=knowledge_as_of,
                version_ids=rows.values_list("document_version_id", flat=True).distinct(),
            )
            rows = rows.filter(document_version_id__in=tuple(publications))
        for row in rows.order_by("-period_end", "-document_period_end", "-consolidated"):
            if column_period_conflicts((row.column_label,), row.period_end):
                continue
            spec = _METRICS.get(row.metric_key)
            if period_kind and spec and spec.statement_type in {"income_statement", "cash_flow"} and not column_matches_period_kind((row.column_label,), period_kind):
                continue
            row._official_published_at = publications.get(row.document_version_id)
            grouped[row.metric_key].append(row)
        return grouped

    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str, *, knowledge_as_of: str | None = None, scope: str | None = None, period_kind: str | None = None) -> dict[str, Any]:
        requested_as_of = datetime.fromisoformat(str(as_of)[:10]).date()
        cutoff = date.fromisoformat(knowledge_as_of) if knowledge_as_of else None
        specs = [_METRICS[key] for key in metric_keys if key in _METRICS]
        operand_keys = {
            operand
            for spec in specs
            if spec.source == "derived"
            for operand in spec.operand_keys
            if operand in _METRICS and _METRICS[operand].source == "statement"
        }
        direct_keys = {spec.key for spec in specs if spec.source == "statement"}
        grouped = self._rows_for(ticker, direct_keys | operand_keys, requested_as_of, knowledge_as_of=cutoff, scope=scope, period_kind=period_kind)
        selected = {key: self._select_one(rows) for key, rows in grouped.items()}
        facts: list[dict[str, Any]] = []
        missing: list[str] = []

        def direct_payload(metric: FinancialMetric, row: LocalStructuredFinancialFact) -> dict[str, Any]:
            return {
                "metric": metric.key,
                "label": metric.label,
                "value": str(row.value),
                "unit": metric.unit,
                "year": row.period_end.year,
                "period": self._period_label(row),
                "field_code": None,
                "period_end": row.period_end.isoformat(),
                "statement_type": row.table_family,
                "source": row.source_uri,
                "source_authority": "published_r2_typed_cell_projection",
                "document_version_id": row.document_version_id,
                "chunk_id": row.chunk_id,
                "cell_id": row.cell_id,
                "source_locator": row.source_locator,
                "page_start": row.page_start,
                "page_end": row.page_end,
                "consolidated": row.consolidated,
                "report_type": row.report_type,
                "projection_version": row.projection_version,
                "official_published_at": getattr(row, "_official_published_at", None),
                "period_kind": period_kind if row.table_family in {"income_statement", "cash_flow"} else "instant",
            }

        for spec in specs:
            if spec.source == "statement":
                row = selected.get(spec.key)
                if row is None:
                    missing.append(spec.key)
                else:
                    facts.append(direct_payload(spec, row))
                continue
            if spec.source != "derived":
                missing.append(spec.key)
                continue
            operands = {key: selected.get(key) for key in spec.operand_keys}
            if not operands or any(row is None for row in operands.values()):
                missing.append(spec.key)
                continue
            operand_rows = list(operands.values())
            if len({row.period_end for row in operand_rows}) != 1 or len({row.consolidated for row in operand_rows}) != 1:
                missing.append(spec.key)
                continue
            values = {key: row.value for key, row in operands.items()}
            try:
                if spec.key == "free_cash_flow":
                    value = values["operating_cash_flow"] + values["capital_expenditure_cash_outflow"]
                elif spec.key == "non_current_assets_ratio":
                    value = values["non_current_assets"] / values["total_assets"] * Decimal("100")
                elif spec.key == "debt_to_assets":
                    value = values["total_liabilities"] / values["total_assets"] * Decimal("100")
                else:
                    missing.append(spec.key)
                    continue
            except (InvalidOperation, ZeroDivisionError):
                missing.append(spec.key)
                continue
            anchor = operand_rows[0]
            payload = direct_payload(spec, anchor)
            payload.update({
                "value": str(value.quantize(Decimal("0.01")) if spec.unit == "%" else value),
                "statement_type": "derived",
                "source_authority": "calculated_from_published_r2_typed_cells",
                "claim_type": "derived",
                "formula": spec.formula,
                "operands": {key: str(item) for key, item in values.items()},
                "operand_sources": {
                    key: {
                        "document_version_id": row.document_version_id,
                        "cell_id": row.cell_id,
                        "official_published_at": getattr(row, "_official_published_at", None),
                    }
                    for key, row in operands.items()
                },
                "cell_id": [row.cell_id for row in operand_rows],
            })
            facts.append(payload)

        actual_periods = sorted({(fact["year"], fact["period"]) for fact in facts}, reverse=True)
        return {
            "ok": True,
            "ticker": ticker.upper(),
            "curr_date": requested_as_of.isoformat(),
            "period_resolution": {
                "requested_as_of": requested_as_of.isoformat(),
                "fallback_applied": any(fact.get("period_end") != requested_as_of.isoformat() for fact in facts),
                "actual_periods": [f"{period} {year}" for year, period in actual_periods],
                "policy": "latest_verified_period_on_or_before_requested_date",
            },
            "facts": facts,
            "missing_metrics": list(dict.fromkeys(missing)),
            "knowledge_as_of": knowledge_as_of,
            "scope": scope,
            "period_kind": period_kind,
            "constraint_status": (
                "official_source_cutoff_applied" if cutoff is not None and facts
                else "source_cutoff_unverifiable_or_unavailable" if cutoff is not None
                else "scope_applied" if scope is not None else "legacy"
            ),
            "available_metrics": sorted(set(self._base().values_list("metric_key", flat=True).distinct())),
        }
