from __future__ import annotations

import re
import unicodedata
from calendar import monthrange
from dataclasses import replace
from datetime import date

from ai_knowledge.application.typed_query import (
    AnswerShape,
    FINANCIAL_QUERY_PLAN_SCHEMA_VERSION,
    FINANCIAL_QUERY_PLANNER_VERSION,
    FinancialOperandSpec,
    FinancialOperation,
    FinancialQueryPlanV2,
    QueryConstraint,
    QueryPlanningContext,
    StructuredPlannerPort,
)
from ai_knowledge.domain.financial_vocabulary import fold_financial_text


_DATE_RE = re.compile(
    r"\b(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})\b"
)
_ISO_DATE_RE = re.compile(
    r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b"
)
_LONG_DATE_RE = re.compile(
    r"\bngay\s+(?P<day>\d{1,2})\s+thang\s+"
    r"(?P<month>\d{1,2})\s+nam\s+(?P<year>\d{4})\b"
)
_MONTH_YEAR_RE = re.compile(
    r"\bthang\s+(?P<month>\d{1,2})\s+(?:nam\s+)?"
    r"(?P<year>\d{4})\b"
)
_QUARTER_RE = re.compile(r"\b(?:q|quy)\s*(?P<quarter>[1-4])\s*(?:nam\s*)?(?P<year>20\d{2})\b")
_YEAR_RE = re.compile(r"\bnam\s+(?P<year>20\d{2})\b")
_BARE_YEAR_RE = re.compile(r"(?<!\d)(?P<year>20\d{2})(?!\d)")
_TICKER_RE = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z0-9]{2,4})(?![A-Z0-9])")

_FAMILY_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "fixed_assets",
        (
            "tai san co dinh",
            "may moc va thiet bi",
            "phuong tien van tai",
            "nha cua vat kien truc",
            "phan mem vi tinh",
            "phan mem may vi tinh",
            "tai san co dinh vo hinh",
            "may moc thiet bi",
            "tai nguyen mo khoang san",
        ),
    ),
    (
        "segment_information",
        ("bao cao bo phan", "theo bo phan", "doanh thu theo bo phan"),
    ),
    (
        "cash_and_cash_equivalents",
        (
            "tien mat",
            "tien va cac khoan tuong duong tien",
            "tien va tuong duong tien",
        ),
    ),
    (
        "securities_portfolio",
        (
            "chung khoan",
            "dau tu nam giu den ngay dao han",
            "cho vay giao dich ky quy",
        ),
    ),
    (
        "customer_deposits",
        (
            "tien gui khach hang",
            "tien gui tai ngan hang nha nuoc",
            "ngan hang nha nuoc",
        ),
    ),
    (
        "equity_and_eps",
        (
            "von dieu le",
            "quy mo von",
            "von chu so huu",
            "von co phan uu dai",
        ),
    ),
    (
        "inventory",
        (
            "hang ton kho",
            "hang hoa ton kho",
            "hang hoa",
            "thanh pham",
            "san pham",
            "san pham do dang",
            "cong cu dung cu",
            "ton kho khac",
            "ton kho",
        ),
    ),
    ("receivables", ("phai thu", "no xau da xu ly")),
    ("tax", ("thue va cac khoan phai nop nha nuoc",)),
    (
        "borrowings_and_debt",
        (
            "vay va no thue tai chinh",
            "vay ngan hang",
            "vay ngan han",
            "vay dai han",
            "no vay",
        ),
    ),
    (
        "loans_and_credit_quality",
        (
            "cho vay khach hang",
            "cho vay",
            "du no",
            "nhom no",
            "du phong rui ro",
        ),
    ),
)

_MEASURE_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("accumulated_depreciation", ("hao mon luy ke", "khau hao luy ke")),
    ("carrying_amount", ("gia tri con lai", "gia tri ghi so")),
    ("fair_value", ("gia tri hop ly",)),
    ("provision", ("du phong",)),
    ("gross_amount", ("gia goc",)),
    ("cost", ("nguyen gia",)),
    ("revenue", ("doanh thu",)),
)


_fold = fold_financial_text


def _periods(query: str, folded: str) -> tuple[str, ...]:
    exact_periods = []
    for exact in (
        *_DATE_RE.finditer(query),
        *_ISO_DATE_RE.finditer(query),
        *_LONG_DATE_RE.finditer(folded),
    ):
        try:
            exact_periods.append(
                date(
                    int(exact.group("year")),
                    int(exact.group("month")),
                    int(exact.group("day")),
                ).isoformat()
            )
        except ValueError:
            continue
    if exact_periods:
        return tuple(sorted(set(exact_periods), reverse=True))
    month_year = _MONTH_YEAR_RE.search(folded)
    if month_year:
        year = int(month_year.group("year"))
        month = int(month_year.group("month"))
        if 1 <= month <= 12:
            return (
                date(
                    year,
                    month,
                    monthrange(year, month)[1],
                ).isoformat(),
            )
    quarter = _QUARTER_RE.search(folded)
    if quarter:
        year = int(quarter.group("year"))
        month = int(quarter.group("quarter")) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return (date(year, month, day).isoformat(),)
    annual = _YEAR_RE.search(folded)
    if annual:
        return (date(int(annual.group("year")), 12, 31).isoformat(),)
    if any(
        marker in folded
        for marker in ("cuoi nam", "ket thuc nam", "year end", "year-end")
    ):
        bare_year = _BARE_YEAR_RE.search(folded)
        if bare_year:
            return (date(int(bare_year.group("year")), 12, 31).isoformat(),)
    return ()


def _contains_phrase(folded: str, phrase: str) -> bool:
    return bool(
        re.search(
            rf"(?:^| ){re.escape(phrase)}(?: |$)",
            folded,
        )
    )


def _explicit_dates(query: str, folded: str) -> tuple[date, ...]:
    parsed = []
    for match in (
        *_DATE_RE.finditer(query),
        *_ISO_DATE_RE.finditer(query),
        *_LONG_DATE_RE.finditer(folded),
    ):
        try:
            parsed.append(
                date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                )
            )
        except ValueError:
            continue
    return tuple(parsed)


def _matches(
    folded: str,
    catalog: tuple[tuple[str, tuple[str, ...]], ...],
) -> tuple[str, ...]:
    return tuple(
        key
        for key, aliases in catalog
        if any(alias in folded for alias in aliases)
    )


def _ticker(query: str, context: QueryPlanningContext) -> str:
    if context.ticker:
        return context.ticker.upper()
    match = _TICKER_RE.search(query)
    return match.group(1) if match else ""


def _explicit_table_title_terms(
    folded: str,
    ticker: str,
) -> tuple[str, ...]:
    note_prefix = (
        r"(?:\d{1,3}(?:\.\d+)?[a-z]?\.?|[ivx]{1,4})"
    )
    patterns = []
    if ticker:
        patterns.append(
            re.compile(
                rf"^(?:trong|theo)\s+"
                rf"(?P<title>.+?)\s+cua\s+"
                rf"{re.escape(ticker.casefold())}\b"
            )
        )
        patterns.append(
            re.compile(
                rf"\b(?:trong|theo)\s+"
                rf"(?P<title>{note_prefix}\s+.+?)\s+cua\s+"
                rf"{re.escape(ticker.casefold())}\b"
            )
        )
        patterns.append(
            re.compile(
                rf"\b(?:bang|(?:theo|tai)\s+thuyet minh|"
                rf"tra theo|cong bo tai|tai)\s+"
                rf"(?P<title>{note_prefix}\s+.+?)\s+cua\s+"
                rf"{re.escape(ticker.casefold())}\b"
            )
        )
    patterns.append(
        re.compile(
            rf"\b(?:trong|theo)\s+bang\s+"
            rf"(?P<title>{note_prefix}\s+.+?)(?=,|$)"
        )
    )
    matches = []
    for pattern in patterns:
        for match in pattern.finditer(folded):
            title = re.sub(r"\s+", " ", match.group("title")).strip(" .")
            title = re.sub(r"^(?:bang|thuyet minh)\s+", "", title)
            title = re.sub(
                r"\b(?:kem so lieu va nguon|duoc ghi)\b.*$",
                "",
                title,
            ).strip()
            if (
                not re.match(note_prefix, title)
                and re.search(
                    r"\b(?:cong hai|gia tri|so lieu|doanh thu thuan|giam tru|la bao nhieu|cho biet)\b",
                    title,
                )
            ):
                continue
            if title and title not in matches:
                matches.append(title)
    return tuple(matches)


def _clean_coordinate_target(value: str) -> str:
    folded = _fold(str(value).replace("%", " percentage "))
    folded = re.sub(
        r"^(?:"
        r"co the xac dinh chac chan|"
        r"co du du lieu chac chan de tom tat|"
        r"gia tri tai dong|gia tri tai|dong"
        r")\s+",
        "",
        folded,
    )
    folded = re.sub(
        r"\s+(?:la bao nhieu|co duoc khong|khong)\b.*$",
        "",
        folded,
    )
    return folded.strip(" .,:;?")


def _explicit_coordinate_targets(
    query: str,
    *,
    allow_simple_column: bool = False,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    explicit_axes = re.search(
        r"\b(?:dòng|dong|row)\s+(?P<row>.+?)\s+"
        r"(?:và|va)\s+(?:cột|cot|column)\s+"
        r"(?P<column>.+?)(?=\s+(?:là|la)\b|\?|$)",
        query,
        flags=re.IGNORECASE,
    )
    if explicit_axes:
        return (
            (_clean_coordinate_target(explicit_axes.group("row")),),
            (_clean_coordinate_target(explicit_axes.group("column")),),
        )

    comparison_axis = re.search(
        r",\s*(?P<row>.+?)\s+"
        r"(?:thay đổi|thay doi)\s+bao\s+nhiêu\s+từ\b",
        query,
        flags=re.IGNORECASE,
    )
    if comparison_axis and ">" in comparison_axis.group("row"):
        return (
            (_clean_coordinate_target(comparison_axis.group("row")),),
            (),
        )

    markers = tuple(
        re.finditer(
            r"\b(?:tại|tai)\b",
            query,
            flags=re.IGNORECASE,
        )
    )
    if not markers:
        return (), ()
    marker = markers[-1]
    before_coordinate = query[: marker.start()]
    after_coordinate = query[marker.end() :]
    tail = before_coordinate.rsplit(",", maxsplit=1)[-1]
    if ">" not in tail:
        return (
            (),
            (
                (_clean_coordinate_target(after_coordinate),)
                if allow_simple_column
                else ()
            ),
        )
    row_targets = []
    for part in re.split(
        r"\s+(?:và|va)\s+",
        tail,
        flags=re.IGNORECASE,
    ):
        if ">" not in part:
            continue
        folded = _clean_coordinate_target(part)
        folded = re.sub(
            r"^tong (?=(?:dai han|ngan han)\b)",
            "",
            folded,
        )
        if folded and folded not in row_targets:
            row_targets.append(folded)
    column = _clean_coordinate_target(after_coordinate)
    column_targets = (column,) if column else ()
    return tuple(row_targets), column_targets


def _row_dimensions(
    folded: str,
    table_families: tuple[str, ...],
) -> tuple[QueryConstraint, ...]:
    constraints = []
    aliases = (
        ("asset_class", "phuong tien van tai truyen dan"),
        ("asset_class", "phuong tien van tai"),
        ("asset_class", "may moc va thiet bi"),
        ("asset_class", "may moc thiet bi"),
        ("asset_class", "nha cua vat kien truc"),
        ("asset_class", "tai nguyen mo khoang san"),
        ("asset_class", "phan mem vi tinh"),
        ("asset_class", "phan mem may vi tinh"),
        (
            "asset_class",
            "tai san co dinh vo hinh khac",
        ),
        ("inventory_item", "nguyen lieu vat lieu"),
        ("inventory_item", "thanh pham"),
        ("inventory_item", "hang hoa khac"),
        ("inventory_item", "hang hoa"),
        ("inventory_item", "san pham"),
        ("inventory_item", "san pham do dang"),
        ("inventory_item", "chi phi san xuat kinh doanh do dang"),
        ("inventory_item", "cong cu dung cu"),
        ("inventory_item", "khac"),
        ("cash_item", "tien mat"),
        ("capital_item", "von dieu le"),
        ("deposit_item", "vnd khong ky han"),
        ("loan_item", "cho vay khac"),
        ("financing_source", "vay ngan hang"),
        ("tax_item", "thue va cac khoan phai nop nha nuoc"),
        ("maturity", "ngan han"),
        ("debt_item", "no xau da xu ly"),
        ("balance_label", "so du dau ky"),
        ("equity_item", "quy khac"),
        ("equity_item", "von co phan uu dai"),
    )
    for dimension, value in aliases:
        if _contains_phrase(folded, value):
            if (
                dimension == "inventory_item"
                and "inventory" not in table_families
            ):
                continue
            if value == "san pham" and "san pham do dang" in folded:
                continue
            if (
                dimension == "asset_class"
                and value == "phuong tien van tai"
                and "phuong tien van tai truyen dan" in folded
            ):
                continue
            if (
                dimension == "inventory_item"
                and value in {"hang hoa", "khac"}
                and "hang hoa khac" in folded
            ):
                continue
            canonical_value = {
                "may moc thiet bi": "may moc va thiet bi",
            }.get(value, value)
            constraints.append(
                QueryConstraint(dimension, canonical_value, True)
            )
    if (
        "loans_and_credit_quality" in table_families
        and "nganh xay dung" in folded
    ):
        constraints.append(
            QueryConstraint("loan_industry", "xay dung", True)
        )
    if "dau gach" in folded:
        constraints.append(
            QueryConstraint(
                "value_status",
                "dash_ambiguous",
                True,
            )
        )
    project = re.search(
        r"\bdu an (?P<name>.+?) tai (?:ngay|dau|cuoi)\b",
        folded,
    )
    if project and "inventory" in table_families:
        constraints.append(
            QueryConstraint(
                "project",
                project.group("name").strip(),
                True,
            )
        )
    values_by_dimension: dict[str, set[str]] = {}
    for constraint in constraints:
        values_by_dimension.setdefault(
            constraint.dimension,
            set(),
        ).add(constraint.value)
    has_multiple_named_items = any(
        len(values) > 1 for values in values_by_dimension.values()
    )
    if (
        re.search(r"(?:^| )tong(?: |$)", folded)
        and not has_multiple_named_items
    ):
        constraints.append(QueryConstraint("row_role", "total", True))
    if (
        "borrowings_and_debt" in table_families
        and "khoan giam" in folded
    ):
        constraints.append(QueryConstraint("row_role", "total", True))
    if (
        "borrowings_and_debt" in table_families
        and _contains_phrase(folded, "vay ngan hang")
        and _contains_phrase(folded, "ngan han")
        and "khoan vay" not in folded
    ):
        # The phrase names the complete short-term bank-borrowing category,
        # so the answer is the table total rather than an arbitrary lender.
        constraints.append(QueryConstraint("row_role", "total", True))
    movement_aliases = (
        ("thanh ly", "thanh ly"),
        ("mua trong ky", "mua trong ky"),
        (
            "chuyen tu xay dung co ban do dang",
            "chuyen tu xay dung co ban do dang",
        ),
        (
            "dau tu xay dung co ban hoan thanh",
            "dau tu xay dung co ban hoan thanh",
        ),
        ("tang trong ky", "tang"),
        ("giam trong ky", "giam"),
        ("khoan giam", "giam"),
        ("loi nhuan trong nam", "loi nhuan trong nam"),
    )
    for phrase, movement in movement_aliases:
        if phrase in folded:
            constraints.append(
                QueryConstraint("movement", movement, True)
            )
    if "fixed_assets" in table_families and not constraints:
        constraints.append(QueryConstraint("asset_class", folded, False))
    constraints.append(QueryConstraint("query_row", folded, False))
    return tuple(constraints)


def _calculation_operator(folded: str) -> str:
    if any(
        phrase in folded
        for phrase in (
            "tang hay giam bao nhieu phan tram",
            "bao nhieu phan tram so voi",
            "toc do tang",
            "toc do giam",
            "phan tram thay doi",
        )
    ):
        return "growth_rate"
    if any(
        phrase in folded
        for phrase in (
            "co khop voi",
            "doi chieu tong",
            "co bang tong",
            "reconcile",
        )
    ):
        return "reconciliation"
    if any(
        phrase in folded
        for phrase in (
            "chenh lech giua",
            "hieu giua",
        )
    ):
        return "difference"
    if any(
        phrase in folded
        for phrase in (
            " tren lnst",
            " tren von chu so huu",
            " chia cho ",
            " ty le giua ",
        )
    ):
        return "ratio"
    if any(phrase in folded for phrase in ("lon nhat", "cao nhat", "maximum")):
        return "maximum"
    if any(phrase in folded for phrase in ("nho nhat", "thap nhat", "minimum")):
        return "minimum"
    return ""


class FinancialQueryPlannerV2:
    version = FINANCIAL_QUERY_PLANNER_VERSION

    def __init__(
        self,
        structured_planner: StructuredPlannerPort | None = None,
        *,
        structured_threshold: float = 0.75,
    ):
        self.structured_planner = structured_planner
        self.structured_threshold = structured_threshold

    def plan(
        self,
        query: str,
        context: QueryPlanningContext,
    ) -> FinancialQueryPlanV2:
        normalized = " ".join(str(query or "").split())
        if not normalized:
            raise ValueError("query must not be empty")
        folded = _fold(normalized)
        families = _matches(folded, _FAMILY_ALIASES)
        measures = _matches(folded, _MEASURE_ALIASES)
        measure = measures[0] if measures else ""
        resolved_ticker = _ticker(normalized, context)
        explicit_table_terms = _explicit_table_title_terms(
            folded,
            resolved_ticker,
        )
        row_dimensions = _row_dimensions(folded, families)
        (
            hierarchical_targets,
            hierarchical_column_targets,
        ) = _explicit_coordinate_targets(
            normalized,
            allow_simple_column=bool(explicit_table_terms),
        )
        if len(hierarchical_targets) >= 2:
            hierarchical_targets = tuple(
                re.sub(r"^tong\s+", "", target)
                for target in hierarchical_targets
            )
        if hierarchical_targets:
            row_dimensions = (
                *tuple(
                    constraint
                    for constraint in row_dimensions
                    if not constraint.required
                ),
                *tuple(
                    QueryConstraint(
                        "hierarchical_row",
                        target,
                        True,
                    )
                    for target in hierarchical_targets
                ),
            )
        if explicit_table_terms:
            semantic_query = folded
            for title in explicit_table_terms:
                before, separator, after = semantic_query.rpartition(title)
                if separator:
                    semantic_query = f"{before} {after}"
            semantic_query = re.sub(
                r"\s+",
                " ",
                semantic_query,
            ).strip()
            row_dimensions = tuple(
                (
                    QueryConstraint(
                        constraint.dimension,
                        semantic_query,
                        constraint.required,
                    )
                    if constraint.dimension == "query_row"
                    else constraint
                )
                for constraint in row_dimensions
                if (
                    constraint.dimension == "query_row"
                    or not any(
                        constraint.value in term
                        and folded.count(constraint.value)
                        <= sum(
                            title.count(constraint.value)
                            for title in explicit_table_terms
                        )
                        for term in explicit_table_terms
                    )
                )
            )
        else:
            semantic_query = folded
        if (
            not measure
            and "inventory" in families
            and any(
                constraint.dimension == "inventory_item"
                for constraint in row_dimensions
            )
        ):
            measure = "gross_amount"
        semantic_dimension_values: dict[str, set[str]] = {}
        for constraint in row_dimensions:
            if constraint.dimension != "query_row":
                semantic_dimension_values.setdefault(
                    constraint.dimension,
                    set(),
                ).add(constraint.value)
        requests_multiple_rows = any(
            len(values) > 1
            for values in semantic_dimension_values.values()
        )
        position = ""
        exact_dates = _explicit_dates(normalized, folded)
        has_explicit_opening_date = any(
            value.day == 1 and value.month == 1 for value in exact_dates
        )
        has_multiple_exact_dates = len(exact_dates) >= 2
        compares_opening_and_closing = (
            ("dau ky" in folded or "dau nam" in folded)
            and (
                "cuoi ky" in folded
                or "cuoi nam" in folded
                or "cuoi quy" in folded
                or "het quy" in folded
                or "cuoi thang" in folded
            )
        ) or has_multiple_exact_dates
        if compares_opening_and_closing:
            position = ""
        elif (
            "cuoi ky" in folded
            or "cuoi nam" in folded
            or "cuoi quy" in folded
            or "het quy" in folded
            or "cuoi thang" in folded
        ):
            position = "closing"
        elif (
            "dau ky" in folded
            or "dau nam" in folded
            or has_explicit_opening_date
        ):
            position = "opening"

        natural_comparison = (
            (
                "tang hay giam" in folded
                or "thay doi" in folded
                or "bien dong the nao" in folded
            )
            and (
                "tu dau" in folded
                or "giua dau" in folded
                or compares_opening_and_closing
            )
        )
        published_total_lookup = (
            any(
                constraint.dimension == "row_role"
                for constraint in row_dimensions
            )
            and not requests_multiple_rows
        )
        summary_requested = any(
            phrase in folded
            for phrase in (
                "tom tat",
                "tom luoc",
                "trinh bay ngan gon toan bo bang",
                "duoc trinh bay the nao",
                "trinh bay nhu the nao",
                "duoc ghi nhan the nao",
                "gom nhung gi",
            )
        )
        explicit_calculated_total = any(
            phrase in folded
            for phrase in (
                "tinh tong",
                "hay tinh tong",
                "cong lai",
            )
        ) or (
            " va " in f" {folded} "
            and (
                folded.startswith("tong cong cua ")
                or folded.startswith("cong hai ")
                or folded.startswith("theo bang nguon cong ")
                or (
                    folded.startswith("tong ")
                    and requests_multiple_rows
                )
            )
        )
        coordinate_markers = tuple(
            re.finditer(
                r"\b(?:tại|tai)\b",
                normalized.casefold(),
            )
        )
        before_coordinate = (
            normalized.casefold()[: coordinate_markers[-1].start()]
            if coordinate_markers
            else normalized.casefold()
        )
        hierarchical_row_requested = (
            ">" in before_coordinate
            or re.search(
                r"\b(?:dòng|dong|row)\b[^,?]{0,160}>",
                normalized,
                flags=re.IGNORECASE,
            )
            is not None
        )
        dash_requested = any(
            constraint.dimension == "value_status"
            and constraint.value == "dash_ambiguous"
            for constraint in row_dimensions
        )
        matrix_semantic_requested = any(
            constraint.required
            and constraint.dimension
            in {
                "movement",
                "equity_item",
                "asset_class",
            }
            for constraint in row_dimensions
        )
        calculation_operator = _calculation_operator(folded)
        comparison_requested = (
            "so sanh" in semantic_query
            or "doi chieu" in semantic_query
            or natural_comparison
        )
        force_temporal_comparison = (
            comparison_requested
            and compares_opening_and_closing
            and "co khop voi" not in folded
        )
        if calculation_operator and not force_temporal_comparison and not (
            calculation_operator == "difference"
            and comparison_requested
        ):
            operation = FinancialOperation.AGGREGATION
            answer_shape = AnswerShape.AGGREGATE
        elif comparison_requested:
            operation = FinancialOperation.COMPARISON
            answer_shape = AnswerShape.COMPARISON
        elif summary_requested:
            operation = FinancialOperation.TABLE_SUMMARY
            answer_shape = AnswerShape.TABLE
        elif (
            explicit_calculated_total
            or (
                len(hierarchical_targets) >= 2
                and re.search(r"\b(?:tong|cong)\b", folded)
                is not None
            )
            or (
                folded.startswith("cong ")
                and requests_multiple_rows
            )
        ):
            operation = FinancialOperation.AGGREGATION
            answer_shape = AnswerShape.AGGREGATE
        elif hierarchical_row_requested:
            operation = FinancialOperation.MATRIX_LOOKUP
            answer_shape = AnswerShape.SCALAR
        elif (
            "fixed_assets" in families
            or (
                dash_requested
                and matrix_semantic_requested
            )
        ):
            operation = FinancialOperation.MATRIX_LOOKUP
            answer_shape = AnswerShape.SCALAR
        elif requests_multiple_rows:
            operation = FinancialOperation.ROW_LOOKUP
            answer_shape = AnswerShape.TABLE
        else:
            operation = FinancialOperation.POINT_LOOKUP
            answer_shape = AnswerShape.SCALAR

        if (
            operation == FinancialOperation.AGGREGATION
            and explicit_calculated_total
        ):
            row_dimensions = tuple(
                constraint
                for constraint in row_dimensions
                if not (
                    constraint.dimension == "row_role"
                    and constraint.value == "total"
                )
            )

        total_column_requested = bool(
            operation == FinancialOperation.MATRIX_LOOKUP
            and re.search(r"\bcot tong(?: cong)?\b", folded)
        )
        if total_column_requested:
            row_dimensions = tuple(
                constraint
                for constraint in row_dimensions
                if not (
                    constraint.dimension == "row_role"
                    and constraint.value == "total"
                )
            )

        missing_dimensions = ()
        clarification_prompt = ""
        if (
            operation == FinancialOperation.MATRIX_LOOKUP
            and "fixed_assets" in families
            and not measure
            and not any(
                constraint.dimension == "movement"
                and constraint.required
                for constraint in row_dimensions
            )
        ):
            missing_dimensions = ("measure",)
            clarification_prompt = (
                "Bạn muốn tra nguyên giá, hao mòn lũy kế hay giá trị còn lại?"
            )

        periods = _periods(normalized, folded)
        if (
            compares_opening_and_closing
            and "dau nam" in folded
            and periods
        ):
            closing_year = date.fromisoformat(periods[0]).year
            periods = tuple(
                sorted(
                    {
                        *periods,
                        date(closing_year, 1, 1).isoformat(),
                    },
                    reverse=True,
                )
            )
        opening_year = _YEAR_RE.search(folded)
        opening_quarter = _QUARTER_RE.search(folded)
        if (
            position == "opening"
            and not exact_dates
            and "dau nam" in folded
            and (opening_year is not None or opening_quarter is not None)
        ):
            year = int(
                (
                    opening_year
                    if opening_year is not None
                    else opening_quarter
                ).group("year")
            )
            periods = (
                date(year, 1, 1).isoformat(),
            )
        report_type = context.report_type
        if (
            not report_type
            and re.search(
                r"\b(?:bctc|bao cao tai chinh|bao cao kiem toan)\b"
                r".{0,60}\bkiem toan\b",
                folded,
            )
        ):
            report_type = "annual_audited_financial_statement"
        elif not report_type and "soat xet" in folded:
            report_type = "interim_reviewed_financial_statement"
        consolidated = context.consolidated
        if "hop nhat" in folded:
            consolidated = True
        elif (
            "bao cao rieng" in folded
            or "bctc rieng" in folded
            or "bao cao tai chinh rieng le" in folded
        ):
            consolidated = False

        confidence = 0.4
        if families:
            confidence += 0.2
        if measure or operation in {
            FinancialOperation.COMPARISON,
            FinancialOperation.AGGREGATION,
            FinancialOperation.TABLE_SUMMARY,
        }:
            confidence += 0.2
        if _ticker(normalized, context):
            confidence += 0.1
        confidence = min(confidence, 1.0)

        column_dimensions = (
            tuple(
                QueryConstraint(
                    constraint.dimension,
                    constraint.value,
                    False,
                )
                for constraint in row_dimensions
            )
            + (
                (
                    QueryConstraint("position", "opening"),
                    QueryConstraint("position", "closing"),
                )
                if compares_opening_and_closing
                else (
                    (QueryConstraint("position", position),)
                    if position
                    else ()
                )
            )
        )
        if hierarchical_column_targets:
            column_dimensions += tuple(
                QueryConstraint(
                    "hierarchical_column",
                    target,
                    True,
                )
                for target in hierarchical_column_targets
            )
        if total_column_requested:
            column_dimensions += (
                QueryConstraint("row_role", "total", True),
            )

        unit_preference = (
            "percentage"
            if any(
                phrase in folded
                for phrase in ("ty trong", "ty le", "phan tram")
            )
            else "monetary"
            if (
                "du no" in folded
                and any(
                    constraint.dimension == "loan_industry"
                    for constraint in row_dimensions
                )
            )
            else ""
        )
        row_level_family_aliases = {
            "vay ngan hang",
            "vay ngan han",
            "vay dai han",
            "no vay",
        }
        table_title_terms = explicit_table_terms or tuple(
            alias
            for family, aliases in _FAMILY_ALIASES
            if family in families
            for alias in aliases
            if alias in folded and alias not in row_level_family_aliases
        )
        operand_base = {
            "table_families": families,
            "table_title_terms": table_title_terms,
            "measure": measure,
            "unit_preference": unit_preference,
        }
        if operation == FinancialOperation.COMPARISON:
            non_position_columns = tuple(
                constraint
                for constraint in column_dimensions
                if constraint.dimension != "position"
            )
            if len(exact_dates) >= 2:
                opening_periods = (exact_dates[0].isoformat(),)
                closing_periods = (exact_dates[-1].isoformat(),)
            else:
                opening_periods = tuple(
                    value for value in periods if value.endswith("-01-01")
                ) or periods
                closing_periods = tuple(
                    value
                    for value in periods
                    if not value.endswith("-01-01")
                ) or periods
            operands = (
                FinancialOperandSpec(
                    operand_id="opening",
                    row_dimensions=row_dimensions,
                    column_dimensions=(
                        *non_position_columns,
                        QueryConstraint("position", "opening"),
                    ),
                    position="opening",
                    periods=opening_periods,
                    **operand_base,
                ),
                FinancialOperandSpec(
                    operand_id="closing",
                    row_dimensions=row_dimensions,
                    column_dimensions=(
                        *non_position_columns,
                        QueryConstraint("position", "closing"),
                    ),
                    position="closing",
                    periods=closing_periods,
                    **operand_base,
                ),
            )
        elif operation == FinancialOperation.AGGREGATION:
            aggregation_targets = tuple(
                constraint
                for constraint in row_dimensions
                if constraint.required
                and constraint.dimension
                not in {"row_role", "value_status"}
            )
            operands = tuple(
                FinancialOperandSpec(
                    operand_id=f"operand-{index}",
                    row_dimensions=(constraint,),
                    column_dimensions=column_dimensions,
                    position=position,
                    periods=periods,
                    **operand_base,
                )
                for index, constraint in enumerate(
                    aggregation_targets,
                    start=1,
                )
            )
        else:
            operands = (
                FinancialOperandSpec(
                    operand_id="target",
                    row_dimensions=row_dimensions,
                    column_dimensions=column_dimensions,
                    position=position,
                    periods=periods,
                    **operand_base,
                ),
            )
        deterministic = FinancialQueryPlanV2(
            schema_version=FINANCIAL_QUERY_PLAN_SCHEMA_VERSION,
            planner_version=self.version,
            operation=operation,
            answer_shape=answer_shape,
            ticker=resolved_ticker,
            periods=periods,
            report_type=report_type,
            consolidated=consolidated,
            table_families=families,
            table_title_terms=table_title_terms,
            explicit_table_title_terms=explicit_table_terms,
            row_dimensions=row_dimensions,
            column_dimensions=column_dimensions,
            measure=measure,
            position=position,
            unit_preference=unit_preference,
            aggregation=(
                (calculation_operator or "sum")
                if operation == FinancialOperation.AGGREGATION
                else ""
            ),
            required_fields=("ticker", "table_family"),
            missing_dimensions=missing_dimensions,
            clarification_required=bool(missing_dimensions),
            clarification_prompt=clarification_prompt,
            confidence=confidence,
            reasons=("deterministic_plan",),
            operands=operands,
        )
        if (
            self.structured_planner is None
            or deterministic.confidence >= self.structured_threshold
        ):
            return deterministic
        try:
            payload = self.structured_planner.plan(normalized, deterministic)
            planned = FinancialQueryPlanV2.from_dict(payload)
            if planned.ticker and deterministic.ticker and (
                planned.ticker != deterministic.ticker
            ):
                raise ValueError("structured planner changed ticker")
            return planned
        except (KeyError, TypeError, ValueError):
            return replace(
                deterministic,
                reasons=deterministic.reasons + ("structured_planner_rejected",),
            )
