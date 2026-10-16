from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from typing import Callable, Literal

from ai_chat.application.catalog import get_capability
from ai_chat.application.business_semantics import policy_for_concept, resolve_business_concept
from ai_chat.application.qualitative_documents import qualitative_route_markers, is_supported_qualitative_request
from ai_chat.application.relationship_roles import is_role_lookup_query, resolve_relationship_role
from ai_chat.application.education import looks_like_education_request, resolve_education
from ai_chat.domain.contracts import (
    CandidateRoute,
    ExecutionPlan,
    ExecutionStep,
    Obligation,
    ProbeResult,
    RouteId,
    TurnRequest,
)
from ai_chat.domain.intent import is_valuation_snapshot_request
from clawdata.financial_facts import METRICS, resolve_metric_keys

DOCUMENT_MARKERS = ("thuyết minh", "thuyet minh", "báo cáo tài chính", "bao cao tai chinh", "bctc", "financial statements", "notes to")
DOCUMENT_COORDINATE_MARKERS = ("dư nợ", "du no", "cho vay", "tiền mặt", "tien mat", "khoản phải thu", "khoan phai thu", "hàng tồn kho", "hang ton kho", "nợ xấu", "no xau", "dự phòng", "du phong", "tài sản cố định", "tai san co dinh", "vốn chủ sở hữu", "von chu so huu", "doanh thu thuần", "doanh thu thuan")
DOCUMENT_QUALITATIVE_MARKERS = qualitative_route_markers()
_FINANCIAL_DOCUMENT_TOPIC_IDS = frozenset({
    "loan_industry_breakdown", "borrower_companies",
    "lender_debt_ranking", "collateral_assets",
})
_TICKER_RE = re.compile(r"(?<!\w)([A-Za-z]{2,5})(?!\w)")
_NON_ISSUER_SYMBOLS = frozenset({
    "HOSE", "HNX", "UPCOM", "VNINDEX", "BCTC", "ROE", "ROA", "EPS", "EBIT",
    "EBITDA", "NIM", "NPL", "FVTPL", "OCI", "CEO", "CFO", "USD", "VND",
    "GDP", "CPI", "ETF", "NAV", "YTD", "FY", "PDF", "CAPEX", "OCF", "FCF",
})
_REGISTERED_METRIC_KEYS = frozenset(metric.key for metric in METRICS)

# A latest/current request is still semantically meaningful when it has a
# governed metric, facet, or qualitative topic.  The source adapter may make a
# bounded observation of the dated corpus in that case, but the freshness
# obligation stays unresolved until the publication date is proved.
_DISCOVERY_ALLOWED_UNRESOLVED = frozenset({"latest_period_unverified"})


def coerce_probe_result(
    value: object,
    *,
    exact_reason: str,
    none_reason: str = "no_evidence_found",
    unknown_reason: str = "discovery_not_run",
) -> ProbeResult:
    """Normalize legacy repository probe values at the routing boundary.

    Document and graph adapters historically returned ``bool | None``.  New
    bounded discovery adapters return :class:`ProbeResult`; accepting a small
    mapping as well keeps test doubles and integration adapters independent of
    dataclass construction while retaining a single status vocabulary.
    """
    if isinstance(value, ProbeResult):
        return value
    if isinstance(value, dict):
        raw_status = value.get("status")
        status = getattr(raw_status, "value", raw_status)
        if status in {"exact", "partial", "unknown", "none", "error"}:
            try:
                count = value.get("candidates_found")
                count = int(count) if count is not None else None
            except (TypeError, ValueError):
                count = None
            return ProbeResult(
                status=status,
                reason_code=str(value.get("reason_code") or "").strip(),
                discovery_attempted=bool(value.get("discovery_attempted", False)),
                candidates_found=count,
                corpus_snapshot=(
                    str(value.get("corpus_snapshot")).strip()
                    if value.get("corpus_snapshot") is not None
                    else None
                ),
            )
    # Legacy probes predate the typed discovery contract.  Their boolean
    # result is enough to preserve the old route state, but it does not prove
    # that a corpus search happened or that exactly one candidate was found.
    # Keep those fields empty so callers cannot publish a false search/count
    # assertion from an adapter that may only have checked capability.
    if value is True:
        return ProbeResult("exact", exact_reason, discovery_attempted=False)
    if value is False:
        return ProbeResult("none", "source_probe_negative", discovery_attempted=False)
    return ProbeResult("unknown", unknown_reason, discovery_attempted=False)


def _probe(
    callback: Callable[[Obligation], object] | None,
    obligation: Obligation,
    *,
    exact_reason: str,
    none_reason: str = "no_evidence_found",
    unknown_reason: str = "discovery_not_run",
) -> ProbeResult:
    if not callable(callback):
        return ProbeResult("unknown", unknown_reason, discovery_attempted=False)
    try:
        value = callback(obligation)
    except Exception:
        # A coverage probe is an observability boundary.  A source planner
        # failure must not be reported as an empty corpus or trigger an
        # unguarded document execution.
        return ProbeResult("error", "coverage_probe_error", discovery_attempted=False)
    result = coerce_probe_result(
        value,
        exact_reason=exact_reason,
        none_reason=none_reason,
        unknown_reason=unknown_reason,
    )
    if not result.reason_code:
        fallback = {
            "exact": exact_reason,
            "partial": "partial_evidence_found",
            "none": none_reason,
            "unknown": unknown_reason,
            "error": "coverage_probe_error",
        }[result.status]
        result = replace(result, reason_code=fallback)
    return result


def _requirements_block_routing(obligation: Obligation) -> bool:
    """Whether unresolved requirements make source discovery unsafe.

    Latest freshness is a publication constraint and may coexist with a
    bounded dated-corpus observation. All other unresolved identity or plan
    constraints remain a pre-retrieval stop.
    """
    requirements = obligation.requirements
    if requirements is None or not requirements.unresolved:
        return False
    if not requirements.applicable:
        return True
    return not set(requirements.unresolved).issubset(_DISCOVERY_ALLOWED_UNRESOLVED)


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    return "".join(c for c in unicodedata.normalize("NFD", translated).casefold() if unicodedata.category(c) != "Mn")


def _financial_document_topics(text: str) -> tuple[str, ...]:
    """Read every closed document topic without making it a routing policy."""
    try:
        from ai_chat.application.financial_document_discovery import (
            classify_financial_document_topics,
        )
        raw_topics = classify_financial_document_topics(str(text or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        try:
            from ai_chat.application.financial_document_discovery import (
                classify_financial_document_request,
            )
            raw_topics = (classify_financial_document_request(str(text or "")),)
        except (ImportError, AttributeError, TypeError, ValueError):
            return ()
    if raw_topics is None or isinstance(raw_topics, (str, bytes)):
        raw_topics = (raw_topics,)
    values: list[str] = []
    for topic in raw_topics:
        value = getattr(topic, "value", topic)
        value = str(value or "").strip().casefold()
        if value in _FINANCIAL_DOCUMENT_TOPIC_IDS and value not in values:
            values.append(value)
    return tuple(values)


def _financial_document_topic(text: str) -> str | None:
    """Return one topic only; mixed clauses must be split before routing."""

    topics = _financial_document_topics(text)
    return topics[0] if len(topics) == 1 else None


def _financial_document_operation(topic: str | None) -> str:
    if not topic:
        return "coordinate"
    try:
        from ai_chat.application.financial_document_discovery import topic_spec
        spec = topic_spec(topic)
        if spec is not None:
            return str(spec.operation)
    except (ImportError, AttributeError, TypeError, ValueError):
        pass
    return {
        "loan_industry_breakdown": "breakdown",
        "borrower_companies": "list",
        "lender_debt_ranking": "ranking",
        "collateral_assets": "list",
    }.get(topic, "coordinate")


class InputNormalizer:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False, preserve_uncovered: bool = False):
        # Production must inject the live company universe.  An empty fallback
        # intentionally resolves only explicit request.ticker values and does
        # not guess lowercase words from a hardcoded symbol list.
        self._universe = universe or ()
        self._legacy_uppercase = legacy_uppercase
        self._preserve_uncovered = preserve_uncovered

    def text(self, value: str) -> str:
        return " ".join(str(value or "").strip().split())

    def tickers(self, value: str) -> tuple[str, ...]:
        text = self.text(value)
        uncovered = set()
        if self._preserve_uncovered:
            for match in _TICKER_RE.finditer(text):
                token = match.group(1)
                prefix = _fold(text[:match.start()])
                suffix = _fold(text[match.end():])
                explicit_position = (
                    match.start() == 0 and not text.isupper()
                    or re.search(r"\b(?:cua|ma|phieu|ctck|ty)\s+$", prefix)
                    or re.search(r"(?:,|\bva)\s*$", prefix)
                    or re.match(r"\s*(?:,|va\b)", suffix)
                )
                if token.isupper() and len(token) == 3 and explicit_position:
                    uncovered.add(token)
        matches = tuple(dict.fromkeys(
            m.group(1) for m in _TICKER_RE.finditer(text)
            # TRA is a valid symbol, but the verb phrase "tra cứu" is not an
            # issuer mention. Filter the occurrence, never the whole symbol.
            if not (m.group(1).casefold() == "tra" and re.match(r"\s+(?:cứu|cuu)\b", text[m.end():], re.IGNORECASE))
        ))
        universe = self._known_universe()
        return tuple(dict.fromkeys(token.upper() for token in matches
            if token.upper() not in _NON_ISSUER_SYMBOLS and (
                token.upper() in universe or (self._legacy_uppercase and token.isupper())
                # Retain explicitly written symbol candidates as requested
                # entities, not as proof that a company or its data exists.
                or token in uncovered)))

    def _known_universe(self) -> set[str]:
        try:
            source = self._universe() if callable(self._universe) else self._universe
        except Exception:
            # Universe lookup is an optional enrichment; never turn a normal
            # chat request into a 500 when the backing symbol DB is unavailable.
            source = ()
        return {str(item).upper() for item in (source or ())}


class EntityResolver:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False, preserve_uncovered: bool = False):
        self.normalizer = InputNormalizer(universe, legacy_uppercase=legacy_uppercase, preserve_uncovered=preserve_uncovered)

    @staticmethod
    def _ts05_source_scoped_tickers(
        text: str, tickers: tuple[str, ...], explicit: str | None,
    ) -> tuple[str, ...] | None:
        """Ignore ticker-like words only inside an exact approved TS05 project name.

        A company universe can contain a symbol such as NAM. In a question
        about “Nam Đồ Sơn”, that token is part of the cited project's name,
        not a second issuer. Every occurrence outside the registered project
        name, and every separately supplied ticker, remains in scope.
        """
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
            from ai_chat.infrastructure.ts05_policy_chat_contract import (
                fold_text,
                is_policy_assertion_question,
            )
            rules = approved_chat_unit_rules_for_code(business_code="TS05")
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None

        matches = [
            rule for rule in rules
            if is_policy_assertion_question(text, rule, tickers=())
        ]
        if len(matches) != 1:
            return None
        rule = matches[0]
        spec = rule.get("ts05_policy_assertion_rule")
        if not isinstance(spec, dict):
            return None
        folded = fold_text(text)
        project_spans = []
        for name in (spec.get("object_name_vi"), spec.get("object_name")):
            folded_name = fold_text(name)
            if not folded_name:
                continue
            start = 0
            while True:
                start = folded.find(folded_name, start)
                if start < 0:
                    break
                project_spans.append((start, start + len(folded_name)))
                start += len(folded_name)

        # Include an explicit request ticker first, then retain any symbol
        # found elsewhere in the question. Only text occurrences wholly
        # inside the approved project-name span may be omitted.
        explicit_values = (str(explicit).upper(),) if explicit else ()
        retained = list(explicit_values)
        for symbol in tickers:
            folded_symbol = fold_text(symbol)
            if not folded_symbol:
                retained.append(symbol)
                continue
            occurrences = [
                match.span()
                for match in re.finditer(
                    rf"(?<![a-z0-9]){re.escape(folded_symbol)}(?![a-z0-9])",
                    folded,
                )
            ]
            entirely_in_project_name = bool(occurrences) and all(
                any(start <= occurrence_start and occurrence_end <= end for start, end in project_spans)
                for occurrence_start, occurrence_end in occurrences
            )
            if not entirely_in_project_name:
                retained.append(symbol)
        effective = tuple(dict.fromkeys(str(value).upper() for value in retained if value))
        if not is_policy_assertion_question(text, rule, tickers=effective):
            return None
        return effective or (str(rule.get("ticker") or "").upper(),)

    @staticmethod
    def _qt06_source_scoped_tickers(
        text: str, tickers: tuple[str, ...], explicit: str | None,
    ) -> tuple[str, ...] | None:
        """Infer only the UI partition for a uniquely matched QT06 source role.

        The registered source/native ticker remains null. Symbols inside the
        source's pinned identity names are treated as names; unrelated or
        explicitly supplied symbols remain part of the request and prevent
        this source-scoped routing rule from replacing them.
        """
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
            from ai_chat.infrastructure.qt06_source_role_chat_contract import (
                fold_text,
                is_source_role_question,
                rule_details,
            )
            rules = approved_chat_unit_rules_for_code(business_code="QT06")
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None

        matches = [
            rule for rule in rules
            if rule_details(rule) is not None
            and is_source_role_question(
                text, rule, allow_out_of_scope_for_routing=True,
            )
        ]
        if len(matches) != 1:
            return None
        rule = matches[0]
        details = rule_details(rule)
        if details is None:
            return None
        partition = details["ui_partition_ticker"]
        folded = fold_text(text)
        identity_spans = []
        for name in (
            details["reporter_name"], details["subject_name"],
            details["object_name"], details["role_raw"],
        ):
            folded_name = fold_text(name)
            if not folded_name:
                continue
            start = 0
            while True:
                start = folded.find(folded_name, start)
                if start < 0:
                    break
                identity_spans.append((start, start + len(folded_name)))
                start += len(folded_name)

        retained = [str(explicit).upper()] if explicit else []
        for symbol in tickers:
            folded_symbol = fold_text(symbol)
            occurrences = [
                match.span()
                for match in re.finditer(
                    rf"(?<![a-z0-9]){re.escape(folded_symbol)}(?![a-z0-9])",
                    folded,
                )
            ] if folded_symbol else []
            contained_in_identity = bool(occurrences) and all(
                any(start <= occurrence_start and occurrence_end <= end for start, end in identity_spans)
                for occurrence_start, occurrence_end in occurrences
            )
            if not contained_in_identity:
                retained.append(str(symbol).upper())
        effective = tuple(dict.fromkeys(value for value in retained if value))
        if effective and effective != (partition,):
            return None
        if not is_source_role_question(
            text, rule, tickers=effective, allow_out_of_scope_for_routing=True,
        ):
            return None
        return (partition,)

    @staticmethod
    def _qt07_source_scoped_tickers(
        text: str, tickers: tuple[str, ...], explicit: str | None,
    ) -> tuple[str, ...] | None:
        """Infer the UI partition for an exact reviewed QT07 source-pair question.

        The resolution identifier can contain an uppercase ticker-shaped token
        (for example, ``NQ``). Ignore such a token only when every occurrence
        is inside a hash-pinned source-document mention that contains that
        token. Separately supplied symbols and occurrences elsewhere remain
        normal requested entities.
        """
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
            from ai_chat.infrastructure.qt07_pair_chat_contract import (
                is_source_pair_intent,
                is_source_pair_question,
                load_manifest_for_rule,
                rule_details,
            )
            rules = approved_chat_unit_rules_for_code(business_code="QT07")
            from ai_chat.application.executor import DeterministicExecutor
            legacy_tickers = tuple(DeterministicExecutor._extract_tickers(text))
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None

        matches = []
        for rule in rules:
            manifest = load_manifest_for_rule(rule)
            if manifest is not None and is_source_pair_intent(text, manifest, rule):
                matches.append((rule, manifest))
        if len(matches) != 1:
            return None
        rule, manifest = matches[0]
        details = rule_details(manifest, rule)
        if details is None:
            return None
        partition = details["ui_partition_ticker"]
        if not partition:
            return None
        explicit_value = str(explicit or "").strip().upper()
        if explicit_value and explicit_value != partition:
            return None

        question = details["question"]
        document_mentions = question.get("required_document_mentions")
        source_phrases = []
        if isinstance(document_mentions, list):
            for mention in document_mentions:
                terms = mention.get("terms_any_of") if isinstance(mention, dict) else None
                if isinstance(terms, list):
                    source_phrases.extend(str(term) for term in terms if term)

        def fold_with_offsets(value: str) -> tuple[str, list[tuple[int, int]]]:
            folded_chars: list[str] = []
            offsets: list[tuple[int, int]] = []
            for index, raw_char in enumerate(value):
                translated = raw_char.translate({0x0110: "D", 0x0111: "d"}).casefold()
                for char in unicodedata.normalize("NFD", translated):
                    if unicodedata.category(char) == "Mn":
                        continue
                    if "a" <= char <= "z" or "0" <= char <= "9":
                        folded_chars.append(char)
                        offsets.append((index, index + 1))
                    elif folded_chars and folded_chars[-1] != " ":
                        folded_chars.append(" ")
                        offsets.append((index, index + 1))
            while folded_chars and folded_chars[-1] == " ":
                folded_chars.pop()
                offsets.pop()
            return "".join(folded_chars), offsets

        folded_text, offsets = fold_with_offsets(text)
        allowed_spans: list[tuple[int, int, str]] = []
        for phrase in source_phrases:
            folded_phrase, _ = fold_with_offsets(phrase)
            if not folded_phrase:
                continue
            cursor = 0
            while True:
                start = folded_text.find(folded_phrase, cursor)
                if start < 0:
                    break
                end = start + len(folded_phrase)
                if end <= len(offsets):
                    allowed_spans.append((offsets[start][0], offsets[end - 1][1], folded_phrase))
                cursor = start + 1

        candidates = tuple(dict.fromkeys(
            str(value).strip().upper()
            for value in (*tickers, *legacy_tickers)
            if value
        ))
        retained = [explicit_value] if explicit_value else []
        for symbol in candidates:
            if symbol == partition:
                retained.append(symbol)
                continue
            occurrences = [
                match.span()
                for match in re.finditer(rf"(?<!\w){re.escape(symbol)}(?!\w)", text)
            ]
            token = symbol.casefold()
            context_spans = [
                (start, end)
                for start, end, phrase in allowed_spans
                if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", phrase)
            ]
            confined_to_source_mention = bool(occurrences) and bool(context_spans) and all(
                any(start <= occurrence_start and occurrence_end <= end for start, end in context_spans)
                for occurrence_start, occurrence_end in occurrences
            )
            if not confined_to_source_mention:
                retained.append(symbol)

        effective = tuple(dict.fromkeys(value for value in retained if value))
        if effective and effective != (partition,):
            return None
        if not is_source_pair_question(
            text, manifest, rule, requested_tickers=effective,
        ):
            return None
        return (partition,)

    def _ftel20_source_scoped_tickers(
        self, text: str, text_tickers: tuple[str, ...], explicit: str | None,
    ) -> tuple[str, ...] | None:
        """Keep FPT names inside the approved counterparty sentence as an object."""
        try:
            from ai_chat.infrastructure.ftel20_chat_contract import (
                resolve_exact_caller,
                reporter_partition,
                runtime_packet,
            )

            _helper, packet = runtime_packet()
            partition = reporter_partition(packet)
            if explicit and str(explicit).upper() != partition:
                return None
            _helper, _packet, unit = resolve_exact_caller(
                text, ticker=partition, operation="lookup", fetch_all=False,
            )
        except Exception:
            return None
        query = unit.query
        allowed_source_names = tuple(
            str(query.get(key) or "")
            for key in ("subject_name", "counterparty_name")
            if query.get(key)
        )
        for symbol in tuple(dict.fromkeys(str(value).upper() for value in text_tickers if value)):
            if symbol == partition:
                continue
            occurrences = list(re.finditer(
                rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", text, re.IGNORECASE,
            ))
            allowed_spans = []
            for name in allowed_source_names:
                for match in re.finditer(re.escape(name), text, re.IGNORECASE):
                    allowed_spans.append((match.start(), match.end()))
            if not occurrences or any(
                not any(start <= match.start() and match.end() <= end for start, end in allowed_spans)
                for match in occurrences
            ):
                return None
        return (partition,)

    def resolve_tickers(self, text: str, explicit: str | None = None) -> tuple[str, ...]:
        text_tickers = self.normalizer.tickers(text)
        source_scoped = self._ts05_source_scoped_tickers(text, text_tickers, explicit)
        if source_scoped is None:
            source_scoped = self._qt06_source_scoped_tickers(text, text_tickers, explicit)
        if source_scoped is None:
            source_scoped = self._qt07_source_scoped_tickers(text, text_tickers, explicit)
        if source_scoped is None and ObligationCompiler._g2_snapshot_flag_enabled():
            source_scoped = self._ftel20_source_scoped_tickers(text, text_tickers, explicit)
        values = source_scoped if source_scoped is not None else ((explicit,) if explicit else ()) + text_tickers
        return tuple(dict.fromkeys(str(value).upper() for value in values if value and str(value).upper() not in _NON_ISSUER_SYMBOLS))


class ObligationCompiler:
    @staticmethod
    def _g2_associate_subject_scope_only(
        lowered: str, tickers: tuple[str, ...], predicates: tuple[str, ...],
    ) -> bool:
        """Treat a group's subsidiaries as subject scope, not another ask.

        This is deliberately limited to the G2 trial profile. A subsidiary
        predicate is retained whenever the text independently asks which
        subsidiaries, lists them, or otherwise names them as a deliverable.
        """
        if not ObligationCompiler._g2_snapshot_flag_enabled():
            return False
        symbols = tuple(dict.fromkeys(str(value).upper() for value in tickers if value))
        if symbols != ("MSN",) or not {"HAS_SUBSIDIARY", "HAS_ASSOCIATE"}.issubset(predicates):
            return False
        try:
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules

            if not approved_chat_unit_rules(ticker="MSN", business_code="SH02"):
                return False
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return False
        has_group_scope = re.search(
            r"\bnhom\s+masan\b[^,;?.!]{0,48}\bva cac\s+cong ty con\b",
            lowered,
        ) is not None
        if not has_group_scope or not any(alias in lowered for alias in (
            "cong ty lien ket", "cty lien ket", "cong ty lien doanh",
            "cty lien doanh", "lien doanh lien ket", "associate", "joint venture",
        )):
            return False
        subsidiary_is_deliverable = ObligationCompiler._g2_explicit_subsidiary_target(lowered)
        explicit_population = any(marker in lowered for marker in (
            "toan bo", "day du", "tat ca", "complete list", "entire population",
        ))
        return not subsidiary_is_deliverable and not explicit_population

    @staticmethod
    def _g2_explicit_subsidiary_target(lowered: str) -> bool:
        return any(re.search(pattern, lowered) for pattern in (
            r"\bcong ty con\s+(?:nao|gi|which|what)\b",
            r"\bsubsidiaries\s+(?:which|what)\b",
            r"\b(?:liet ke|danh sach|list)\b[^?.!;]{0,80}\b(?:cong ty con|subsidiaries)\b",
            r"\bcong ty con\b[^?.!;]{0,60}\b(?:va|and)\b[^?.!;]{0,60}"
            r"\b(?:cong ty lien ket|cty lien ket|associates?)\s+(?:nao|gi|which|what)\b",
        ))

    @staticmethod
    def _g2_snapshot_flag_enabled() -> bool:
        try:
            from django.conf import settings

            return bool(getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False))
        except Exception:
            return False

    @staticmethod
    def _g2_ts04_operations_lookup(text: str, tickers: tuple[str, ...]) -> bool:
        """Recognize only the staged VSH plant-operation source shape."""
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return False
        except Exception:
            return False
        if tuple(dict.fromkeys(str(value).upper() for value in tickers if value)) != ("VSH",):
            return False
        lowered = _fold(text)
        has_operation = any(term in lowered for term in ("van hanh", "operat"))
        has_plant_target = any(term in lowered for term in (
            "nha may", "hydropower plant", "power plant", "plant",
        ))
        return has_operation and has_plant_target

    @staticmethod
    def _g2_mht_visual_ownership_rule(text: str, tickers: tuple[str, ...]) -> dict | None:
        """Resolve one named MHT chart edge to its approved storage rule."""
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules
            rules = approved_chat_unit_rules(ticker="MHT", business_code="SH04")
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None
        symbols = tuple(dict.fromkeys(str(value or "").upper() for value in tickers if value))
        if symbols and symbols != ("MHT",):
            return None
        folded = _fold(text)
        if not folded or not any(term in folded for term in ("so huu", "nam giu", "ownership")):
            return None
        matches = []
        for rule in rules:
            subject = str(rule.get("selected_subject_name") or "").strip()
            object_name = str(rule.get("selected_object_name") or "").strip()
            folded_subject, folded_object = _fold(subject), _fold(object_name)
            subject_at, object_at = folded.find(folded_subject), folded.find(folded_object)
            if subject and object_name and subject_at >= 0 and object_at > subject_at:
                matches.append(rule)
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _g2_mht_visual_ownership_request(text: str, tickers: tuple[str, ...]) -> bool:
        """Route a named forward MHT chart question into its fail-closed selector."""
        return ObligationCompiler._g2_mht_visual_ownership_rule(text, tickers) is not None

    @staticmethod
    def _g2_ts05_policy_assertion_rule(text: str, tickers: tuple[str, ...]) -> dict | None:
        """Resolve one request to an approved source-local TS05 rule."""
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
            from ai_chat.infrastructure.ts05_policy_chat_contract import is_policy_assertion_question
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None
        symbols = tuple(dict.fromkeys(str(value or "").upper() for value in tickers if value))
        if len(symbols) > 1:
            return None
        try:
            rules = approved_chat_unit_rules_for_code(business_code="TS05")
        except (AttributeError, TypeError, ValueError):
            return None
        matches = [
            rule for rule in rules
            if is_policy_assertion_question(text, rule, tickers=symbols)
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _g2_qt06_source_role_rule(text: str, tickers: tuple[str, ...]) -> dict | None:
        """Resolve one manifest-bound source-disclosed role request.

        Out-of-scope variants are routed to the QT06 selector so it can refuse
        currentness, date, history, or population requests before Native runs.
        """
        try:
            from django.conf import settings
            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
            from ai_chat.infrastructure.qt06_source_role_chat_contract import (
                is_source_role_question,
                rule_details,
            )
            rules = approved_chat_unit_rules_for_code(business_code="QT06")
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            return None
        symbols = tuple(dict.fromkeys(str(value or "").strip().upper() for value in tickers if value))
        if len(symbols) > 1:
            return None
        matches = [
            rule for rule in rules
            if rule_details(rule) is not None
            and is_source_role_question(
                text, rule, tickers=symbols, allow_out_of_scope_for_routing=True,
            )
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _g2_source_transaction_code(text: str, tickers: tuple[str, ...]) -> str | None:
        """Recognize a registered source-disclosed transaction only in G2 test mode."""
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_test_financial_snapshot_repository import (
                _SUPPORTED_TICKER_CODE,
                _request_code,
            )
        except (ImportError, RuntimeError, AttributeError):
            return None
        symbols = tuple(dict.fromkeys(str(value or "").upper() for value in tickers if value))
        if len(symbols) != 1:
            return None
        ticker = symbols[0]
        allowed = _SUPPORTED_TICKER_CODE.get(ticker)
        allowed_codes = {allowed} if isinstance(allowed, str) else set(allowed or ())
        code = _request_code(text, ticker)
        # Only TC10 is a source transaction. Balance families retain their
        # separate requirement and validation contract.
        return code if code == "TC10" and code in allowed_codes else None

    @staticmethod
    def _g2_msn_annual_total_case(text: str, tickers: tuple[str, ...]) -> str | None:
        """Recognize one of the six source-locked MSN annual rows in G2 mode."""
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
            from ai_chat.infrastructure.g2_test_financial_snapshot_repository import _msn_annual_total_intent
        except (ImportError, RuntimeError, AttributeError):
            return None
        symbols = tuple(dict.fromkeys(str(value or "").upper() for value in tickers if value))
        if symbols != ("MSN",):
            return None
        return _msn_annual_total_intent(text, "MSN")

    @staticmethod
    def _g2_two_role_lookup(text: str, tickers: tuple[str, ...], predicates: tuple[str, ...], operation: str) -> bool:
        """Gate the one supported same-issuer, point-dated two-role lookup.

        This compiler repair is available only in the disposable G2 UI profile.
        It deliberately declines broad rosters, counts, current-role claims,
        multiple issuers, and ambiguous/multiple dates.
        """
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return False
        except Exception:
            return False
        if set(predicates) != {"HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT"} or operation != "lookup":
            return False
        if len(tuple(dict.fromkeys(str(ticker).upper() for ticker in tickers if ticker))) != 1:
            return False

        folded = _fold(text)
        # Require an explicit observation-day frame. A publication/knowledge
        # cutoff or an undated/current query is not interchangeable with it.
        if not any(marker in folded for marker in ("tai ngay", "vao ngay", "as of", "on date")):
            return False
        if any(marker in folded for marker in (
            "hien tai", "hien nay", "bay gio", "moi nhat", "current", "today", "currently",
            "known as of", "as known", "duoc biet den", "cong bo den", "published as of",
        )):
            return False
        if not re.search(r"\b(?:va|and)\b", folded) or not re.search(r"\b(?:ai|who)\b", folded):
            return False

        # This slice supports a general-director title plus chief accountant,
        # not deputy/director variants or a third relation hidden in the text.
        if not any(term in folded for term in ("tong giam doc", "general director", "chief executive", "ceo")):
            return False
        if any(term in folded for term in ("pho tong giam doc", "pho tgd", "pho ceo", "deputy general director", "deputy ceo")):
            return False
        if not any(term in folded for term in ("ke toan truong", "chief accountant")):
            return False

        day_patterns = (
            r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)",
            r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)",
        )
        matches = [match for pattern in day_patterns for match in re.finditer(pattern, text)]
        if len(matches) != 1:
            return False
        match = matches[0]
        try:
            if match.re.pattern == day_patterns[0]:
                date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            else:
                date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        except ValueError:
            return False
        return True

    @staticmethod
    def _g2_cross_issuer_role_clauses(
        text: str,
        tickers: tuple[str, ...],
        predicates: tuple[str, ...],
        operation: str,
    ) -> tuple[Obligation, ...] | None:
        """Split two explicit G2 role clauses only when each names one issuer.

        This is deliberately limited to the approved QT01/QT05 shape. The
        clause text is retained independently so a point day on the QT05
        observation cannot become a membership date for the QT01 source table.
        """
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return None
        except Exception:
            return None

        allowed = {"HAS_BOARD_MEMBER", "HAS_CHIEF_ACCOUNTANT"}
        if set(predicates) != allowed or len(predicates) != 2 or operation not in {"lookup", "list", "complete_set"}:
            return None
        issuer_symbols = tuple(dict.fromkeys(str(value).upper() for value in tickers if value))
        if len(issuer_symbols) != 2:
            return None

        folded = _fold(text)
        if any(marker in folded for marker in (
            "known as of", "as known", "published as of", "published up to",
            "duoc biet den", "duoc cong bo den", "cong bo den", "tinh den",
        )):
            return None
        if any(marker in folded for marker in (
            "hien tai", "hien nay", "bay gio", "moi nhat", "duong nhiem",
            "current", "currently", "today", "now",
        )):
            return None
        if re.search(r"\b(?:bao nhieu|so luong|how many|number of|count|total)\b", folded):
            return None

        def evaluate_separator(separator):
            clauses = (
                text[:separator.start()].strip(" \t\r\n,;"),
                text[separator.end():].strip(" \t\r\n,;"),
            )
            local_predicates: list[str] = []
            local_tickers: list[str] = []
            for clause in clauses:
                found_predicates = ObligationCompiler._relationship_predicates(_fold(clause))
                if len(found_predicates) != 1 or found_predicates[0] not in allowed:
                    return None
                found_tickers = tuple(dict.fromkeys(
                    match.group(1).upper()
                    for match in _TICKER_RE.finditer(clause)
                    if match.group(1).upper() in issuer_symbols
                ))
                if len(found_tickers) != 1:
                    return None
                local_predicates.append(found_predicates[0])
                local_tickers.append(found_tickers[0])
            if set(local_predicates) != allowed or local_tickers[0] == local_tickers[1]:
                return None
            return clauses, tuple(local_predicates), tuple(local_tickers)

        # Prefer an explicit semicolon, which can disambiguate a conjunction
        # inside a clause such as “members and roles”; otherwise accept one
        # conjunction only when it yields a unique issuer/role partition.
        semicolons = tuple(re.finditer(r";", text))
        separators = semicolons or tuple(re.finditer(r"(?i)(?<!\w)(?:và|and)(?!\w)", text))
        valid_partitions = tuple(
            (separator, *partition)
            for separator in separators
            if (partition := evaluate_separator(separator)) is not None
        )
        if len(valid_partitions) != 1:
            return None
        _separator, raw_clauses, clause_predicates, clause_tickers = valid_partitions[0]

        # A cutoff is not an observed role date. Multiple dates are ambiguous
        # for this bounded clause splitter, so leave the original combined ask
        # to the existing fail-closed route.
        day_matches = []
        for pattern in (
            r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)",
            r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)",
        ):
            for match in re.finditer(pattern, text):
                try:
                    if pattern.startswith("(?<!\\d)(20"):
                        date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
                    else:
                        date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
                except ValueError:
                    return None
                day_matches.append(match)
        if len(day_matches) != 1:
            return None

        # A date before the first issuer in the first clause may be a shared
        # frame (or an ambiguously associated date). Do not rewrite the user's
        # wording by moving it to QT05 or stripping it from QT01; fail closed.
        date_match = day_matches[0] if day_matches else None
        date_clause_index = 0 if date_match.start() < _separator.start() else 1
        if clause_predicates[date_clause_index] != "HAS_CHIEF_ACCOUNTANT":
            return None
        if date_match and date_match.start() < _separator.start():
            first_clause_tickers = tuple(
                match for match in _TICKER_RE.finditer(text[:_separator.start()])
                if match.group(1).upper() == clause_tickers[0]
            )
            if not first_clause_tickers or date_match.start() < first_clause_tickers[0].start():
                return None

        result: list[Obligation] = []
        for predicate, ticker, clause in zip(clause_predicates, clause_tickers, raw_clauses):
            role_key = "qt01" if predicate == "HAS_BOARD_MEMBER" else "qt05"
            local_operation = ObligationCompiler._relationship_operation(_fold(clause), (predicate,))
            result.append(Obligation(
                f"relationship-g2-cross-{role_key}",
                "relationship",
                (ticker,),
                concept_id="relationship_graph",
                period=ObligationCompiler._period(clause),
                operation=local_operation,
                evidence_requirement="any_authoritative",
                fetch_all=local_operation in {"complete_set", "set_intersection", "set_difference", "count_compare", "temporal_diff"},
                query_text=clause,
                relation_predicates=(predicate,),
            ))
        return tuple(result)

    def compile(self, request: TurnRequest, *, tickers: tuple[str, ...] = ()) -> tuple[Obligation, ...]:
        text, lowered = request.text.strip(), _fold(request.text)
        obligations: list[Obligation] = []
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
                    source_tickerless_context_profile as _tc07_source_profile,
                    build_source_obligation as _tc07_build_source_obligation,
                )
                if _tc07_source_profile(request) is not None:
                    _tc07_obligation, _tc07_note = _tc07_build_source_obligation(request)
                    return (_tc07_obligation,)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.domain.contracts import AnswerRequirements as _AnswerRequirements
                from ai_chat.infrastructure.vsh8_current_chat_contract import (
                    CONCEPT_ID as _VSH8_CONCEPT_ID,
                    source_tickerless_context_profile as _vsh8_source_profile,
                )

                if _vsh8_source_profile(request) is not None:
                    _day = date(2025, 12, 31)
                    _requirements = _AnswerRequirements(
                        required_concepts=(_VSH8_CONCEPT_ID,),
                        operation="lookup",
                        requested_period=_day,
                        period_kind="point",
                        requested_scope="consolidated",
                        qualitative_concept=_VSH8_CONCEPT_ID,
                        requested_unit="VND",
                    )
                    return (Obligation(
                        "vsh8-source-point-1",
                        "document_fact",
                        (),
                        concept_id=_VSH8_CONCEPT_ID,
                        period=_day.isoformat(),
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        query_text=str(request.text),
                        requirements=_requirements,
                    ),)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
                    CONCEPT_ID as _TC08_CONCEPT_ID,
                    source_tickerless_context_profile as _tc08_source_profile,
                )
                from ai_chat.domain.contracts import AnswerRequirements as _AnswerRequirements

                if _tc08_source_profile(request) is not None:
                    _requirements = _AnswerRequirements(
                        required_concepts=(_TC08_CONCEPT_ID,),
                        operation="lookup",
                        qualitative_concept=_TC08_CONCEPT_ID,
                    )
                    return (Obligation(
                        "tc08-source-agent-1",
                        "document_fact",
                        (),
                        concept_id=_TC08_CONCEPT_ID,
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        # Keep the caller's original bytes through the
                        # repository/worker boundary; validate its
                        # NFKC/case/whitespace equivalence before the worker
                        # selects the pinned Native query.
                        query_text=str(request.text),
                        requirements=_requirements,
                    ),)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
                    CONCEPT_ID as _MEDCO_TC04_CONCEPT_ID,
                    source_tickerless_context_profile as _medco_tc04_source_profile,
                )
                from ai_chat.domain.contracts import AnswerRequirements as _AnswerRequirements

                if _medco_tc04_source_profile(request) is not None:
                    _requirements = _AnswerRequirements(
                        required_concepts=(_MEDCO_TC04_CONCEPT_ID,),
                        operation="lookup",
                        qualitative_concept=_MEDCO_TC04_CONCEPT_ID,
                    )
                    return (Obligation(
                        "medco-tc04-source-guarantee-1",
                        "document_fact",
                        (),
                        concept_id=_MEDCO_TC04_CONCEPT_ID,
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        query_text=str(request.text),
                        requirements=_requirements,
                    ),)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
                    CONCEPT_ID as _TC03_CONCEPT_ID,
                    source_tickerless_context_profile,
                )
                from ai_chat.domain.contracts import AnswerRequirements as _AnswerRequirements

                _tc03_pair = source_tickerless_context_profile(request)
                if _tc03_pair is not None:
                    _tc03_rule, _tc03_profile = _tc03_pair
                    _tc03_query = _tc03_profile["manifest"]["approved_native_query"]
                    _tc03_day = date.fromisoformat(str(_tc03_query["as_of"]))
                    _tc03_requirements = _AnswerRequirements(
                        required_concepts=(_TC03_CONCEPT_ID,),
                        operation="lookup",
                        requested_period=_tc03_day,
                        period_kind="point",
                        requested_scope=None,
                        requested_unit="VND",
                        qualitative_concept=_TC03_CONCEPT_ID,
                    )
                    return (Obligation(
                        "tc03-source-point-1",
                        "document_fact",
                        (),
                        concept_id=_TC03_CONCEPT_ID,
                        period=_tc03_day.isoformat(),
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        query_text=text,
                        requirements=_tc03_requirements,
                    ),)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import (
                    CONCEPT_ID as _TC02_CONCEPT_ID,
                    source_tickerless_context_packet,
                )
                from ai_chat.domain.contracts import AnswerRequirements as _AnswerRequirements

                if source_tickerless_context_packet(request) is not None:
                    _rule, _packet = source_tickerless_context_packet(request)
                    _day = date.fromisoformat(str(_packet.manifest["query_template"]["as_of"]))
                    _requirements = _AnswerRequirements(
                        required_concepts=(_TC02_CONCEPT_ID,),
                        operation="lookup",
                        requested_period=_day,
                        period_kind="point",
                        requested_scope="consolidated",
                        qualitative_concept=_TC02_CONCEPT_ID,
                    )
                    return (Obligation(
                        "tc02-source-point-1",
                        "document_fact",
                        (),
                        concept_id=_TC02_CONCEPT_ID,
                        period=_day.isoformat(),
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        query_text=text,
                        requirements=_requirements,
                    ),)
        except Exception:
            pass
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.ftel20_chat_contract import (
                    CONCEPT_ID as _FTEL20_CONCEPT_ID,
                    is_ftel20_obligation,
                    resolve_exact_caller,
                    reporter_partition,
                    runtime_packet,
                )
                _helper, _packet = runtime_packet()
                partition = reporter_partition(_packet)
                if tuple(str(value).upper() for value in tickers if value) in ((), (partition,)):
                    _helper, packet, unit = resolve_exact_caller(
                        text,
                        requested_tickers=tickers,
                        operation="lookup",
                        fetch_all=False,
                        knowledge_as_of=request.known_as_of,
                        requested_scope="consolidated",
                    )
                    from ai_chat.domain.contracts import AnswerRequirements
                    point = date.fromisoformat(str(unit.query["as_of"]))
                    requirements = AnswerRequirements(
                        required_concepts=(_FTEL20_CONCEPT_ID,),
                        operation="lookup",
                        requested_period=point,
                        period_kind="point",
                        requested_scope="consolidated",
                        qualitative_concept=_FTEL20_CONCEPT_ID,
                    )
                    obligation = Obligation(
                        "ftel20-point-1",
                        "document_fact",
                        entities=(reporter_partition(packet),),
                        concept_id=_FTEL20_CONCEPT_ID,
                        period=point.isoformat(),
                        operation="lookup",
                        evidence_requirement="document",
                        fetch_all=False,
                        query_text=text,
                        requirements=requirements,
                    )
                    if is_ftel20_obligation(obligation):
                        return (obligation,)
        except Exception:
            pass
        g2_msn_annual_case = self._g2_msn_annual_total_case(text, tickers)
        g2_mht_visual_rule = self._g2_mht_visual_ownership_rule(text, tickers)
        g2_mht_visual = g2_mht_visual_rule is not None
        g2_ts05_policy_rule = self._g2_ts05_policy_assertion_rule(text, tickers)
        g2_ts05_policy_assertion = g2_ts05_policy_rule is not None
        g2_qt06_role_rule = self._g2_qt06_source_role_rule(text, tickers)
        g2_qt06_role = g2_qt06_role_rule is not None
        g2_qt07_pair_rule = None
        try:
            from django.conf import settings
            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
                from ai_chat.infrastructure.qt07_pair_chat_contract import is_source_pair_intent, load_manifest_for_rule

                matched_qt07 = []
                for rule in approved_chat_unit_rules_for_code(business_code="QT07"):
                    manifest = load_manifest_for_rule(rule)
                    if manifest is not None and is_source_pair_intent(
                        text, manifest, rule,
                    ):
                        matched_qt07.append(rule)
                if len(matched_qt07) == 1:
                    g2_qt07_pair_rule = matched_qt07[0]
        except Exception:
            g2_qt07_pair_rule = None
        relationship_tickers = tickers
        if (g2_ts05_policy_assertion or g2_qt06_role or g2_qt07_pair_rule or g2_mht_visual_rule) and not relationship_tickers:
            selected_rule = (
                g2_ts05_policy_rule if g2_ts05_policy_assertion
                else g2_qt06_role_rule if g2_qt06_role
                else g2_qt07_pair_rule if g2_qt07_pair_rule
                else g2_mht_visual_rule
            )
            relationship_tickers = (str(selected_rule.get("ticker") or "").upper(),)
        relation_predicates = (
            ("CONCURRENT_ROLES",) if g2_qt07_pair_rule
            else ("HAS_OTHER_ROLE",) if g2_qt06_role
            else
            ("INVESTS_IN_PROJECT",) if g2_ts05_policy_assertion
            else ("HOLDS_EQUITY_IN",) if g2_mht_visual
            else self._relationship_predicates(lowered)
        )
        if g2_msn_annual_case:
            # “Masan Group and its subsidiaries” identifies the reporting
            # group for a numeric disclosure row; it is not a subsidiary-list
            # deliverable. Keep other requests on the ordinary graph route.
            relation_predicates = ()
        if not relation_predicates and self._g2_ts04_operations_lookup(text, tickers):
            relation_predicates = ("OPERATES",)
        if not relation_predicates:
            relation_predicates = self._context_relationship_predicates(request)
        g2_associate_scope_only = self._g2_associate_subject_scope_only(
            lowered, tickers, relation_predicates,
        )
        if g2_associate_scope_only:
            relation_predicates = tuple(
                predicate for predicate in relation_predicates
                if predicate != "HAS_SUBSIDIARY"
            )
        curated_education = bool(looks_like_education_request(text) and resolve_education(text, request.locale).topic_ids)
        if not relation_predicates and (curated_education or any(
            token in lowered for token in ("la gi", "what is", "define", "dinh nghia")
        )):
            obligations.append(Obligation("education-1", "education", concept_id=self._concept(lowered), operation="define", query_text=text))
            if curated_education and not tickers and not self._looks_document(lowered):
                return tuple(obligations)
        corporate = any(token in lowered for token in ("co tuc", "cổ tức", "corporate action", "chia co tuc", "quyen mua", "phat hanh"))
        if corporate and 'dividends_paid' in resolve_metric_keys(None, user_message=text)[0] and any(
            marker in lowered for marker in ('bao cao', 'bctc', 'luu chuyen tien', 'cash flow', 'financial statement')
        ):
            corporate = False
        if corporate:
            actions = ("cash_dividend", "stock_dividend") if any(token in lowered for token in ("co tuc", "cổ tức")) else ()
            obligations.append(Obligation("corporate-action-1", "corporate_action", tickers, operation="history", evidence_requirement="structured", action_types=actions, fetch_all=any(token in lowered for token in ("toan bo", "toàn bộ", "lich su", "lịch sử")), query_text=text))
        g2_source_transaction_code = self._g2_source_transaction_code(text, tickers)
        document_topics = _financial_document_topics(text)
        document_topic = document_topics[0] if len(document_topics) == 1 else None
        # A bounded document topic is a stronger identity than the broad
        # ``loans`` business alias.  Retain the finite topic id so the source
        # adapter can choose the correct table/direction and validation can
        # reject an unrelated aggregate loan value.
        concept = (
            "g2_qt07_concurrent_roles"
            if g2_qt07_pair_rule
            else "g2_source_annual_total"
            if g2_msn_annual_case
            else "g2_source_disclosed_transaction"
            if g2_source_transaction_code == "TC10"
            else document_topic or (None if document_topics else self._concept(lowered))
        )
        # Source words express user context, not an unconditional route.  The
        # governed concept policy decides whether a BCTC can directly answer
        # the concept or is only supporting evidence.
        policy = policy_for_concept(concept)
        document_obligation = (bool(document_topics) or self._looks_document(lowered) or bool(g2_source_transaction_code) or bool(g2_msn_annual_case)) and (
            policy is None or policy.document_answer_supported
        )
        margin_fact = (
            resolve_metric_keys(None, user_message=text)[0] == ["margin_lending"]
            and not is_supported_qualitative_request(text)
            and not any(cue in lowered for cue in ("gia tri hop ly", "fair value", "chinh sach", "tai san dam bao", "tai san bao dam"))
        )
        if margin_fact:
            concept = "margin_lending"
            document_obligation = False
        if not corporate and relation_predicates:
            operation = self._relationship_operation(lowered, relation_predicates)
            if g2_mht_visual or g2_ts05_policy_assertion or g2_qt07_pair_rule:
                operation = "lookup"
            if g2_associate_scope_only and operation == "complete_set":
                # The source-scoped question asks which associates are
                # recorded; it does not certify an exhaustive population.
                operation = "lookup"
            cross_issuer_roles = self._g2_cross_issuer_role_clauses(
                text, relationship_tickers, relation_predicates, operation,
            )
            if cross_issuer_roles is not None:
                obligations.extend(cross_issuer_roles)
            elif self._g2_two_role_lookup(text, relationship_tickers, relation_predicates, operation):
                # Keep the two source predicates as independent obligations;
                # the existing execution-plan path executes each step and
                # merges only their separately verified claims and receipts.
                obligations.extend((
                    Obligation(
                        "relationship-qt02",
                        "relationship",
                        tickers,
                        concept_id="relationship_graph",
                        period=self._period(text),
                        operation="lookup",
                        evidence_requirement="any_authoritative",
                        query_text=text,
                        relation_predicates=("HAS_EXECUTIVE",),
                    ),
                    Obligation(
                        "relationship-qt05",
                        "relationship",
                        tickers,
                        concept_id="relationship_graph",
                        period=self._period(text),
                        operation="lookup",
                        evidence_requirement="any_authoritative",
                        query_text=text,
                        relation_predicates=("HAS_CHIEF_ACCOUNTANT",),
                    ),
                ))
            else:
                obligations.append(Obligation(
                    "relationship-1",
                    "relationship",
                    relationship_tickers,
                    concept_id="g2_qt07_concurrent_roles" if g2_qt07_pair_rule else "relationship_graph",
                    period=None if (g2_mht_visual or g2_qt07_pair_rule) else self._period(text),
                    operation=operation,
                    evidence_requirement="any_authoritative",
                    fetch_all=operation in {"complete_set", "set_intersection", "set_difference", "count_compare", "temporal_diff"},
                    query_text=text,
                    relation_predicates=relation_predicates,
                ))
        elif not corporate and (margin_fact or self._looks_structured(lowered)) and not document_obligation:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, concept_id=concept, evidence_requirement="structured", query_text=text))
        if document_obligation and not relation_predicates:
            # Mixed document clauses are independent deliverables.  Emit one
            # typed obligation per closed topic so a borrower table cannot be
            # reused as a lender ranking (or vice versa).
            topics = document_topics or (None,)
            for index, topic in enumerate(topics, 1):
                obligations.append(Obligation(
                    f"document-{index}",
                    "document_fact",
                    tickers,
                    concept_id=topic or concept,
                    operation=_financial_document_operation(topic),
                    evidence_requirement="document",
                    period=self._period(text),
                    query_text=text,
                ))
        elif relation_predicates and self._requires_relationship_document_fusion(lowered):
            obligations.append(Obligation(
                "document-1",
                "document_fact",
                tickers,
                concept_id=concept,
                operation=_financial_document_operation(document_topic),
                evidence_requirement="document",
                period=self._period(text),
                query_text=text,
            ))
        if not obligations:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, evidence_requirement="structured", query_text=text))
        return tuple(obligations)

    @staticmethod
    def _relationship_predicates(lowered: str) -> tuple[str, ...]:
        markers = (
            ("HAS_BOARD_MEMBER", ("hoi dong quan tri", "hdqt", "board of directors")),
            ("HAS_EXECUTIVE", ("ban tong giam doc", "ban dieu hanh", "tong giam doc", "executive management", "ceo")),
            ("HAS_SUBSIDIARY", ("cong ty con", "cty con", "subsidiary", "subsidiaries")),
            ("HAS_ASSOCIATE", ("cong ty lien ket", "cty lien ket", "cong ty lien doanh", "cty lien doanh", "lien doanh lien ket", "associate", "joint venture")),
        )
        try:
            from django.conf import settings

            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                markers = (*markers,
                    ("HAS_CHIEF_ACCOUNTANT", ("ke toan truong", "chief accountant")),
                    ("HAS_OVERSIGHT_MEMBER", ("ban kiem soat", "supervisory board")),
                    ("HAS_LEGAL_REPRESENTATIVE", (
                        "nguoi dai dien phap luat", "nguoi dai dien theo phap luat",
                        "dai dien phap luat", "legal representative",
                    )),
                    ("INDIRECT_CONTROL_PATH", (
                        "kiem soat gian tiep", "duong di kiem soat", "indirect control", "control path",
                    )),
                    ("COMMON_CONTROL", (
                        "cung ben kiem soat", "cung nguoi kiem soat", "chung ben kiem soat",
                        "common control", "under common control", "same controlling party",
                    )),
                )
        except Exception:
            pass
        direct = tuple(
            predicate
            for predicate, aliases in markers
            if any(alias in lowered for alias in aliases)
        )
        if direct:
            return direct
        role = resolve_relationship_role(lowered)
        if role is not None and is_role_lookup_query(lowered):
            return role.predicates
        if any(term in lowered for term in ("giu vai tro gi", "dang giu vai tro", "vai tro gi tai")):
            return "HAS_BOARD_MEMBER", "HAS_EXECUTIVE"
        if (
            "quan he giua" in lowered
            and any(term in lowered for term in ("phan loai", "cong ty con", "lien ket"))
        ) or any(term in lowered for term in (
            "xep don vi nay vao nhom nao",
            "xep cong ty nay vao nhom nao",
            "quyen bieu quyet",
        )):
            return "HAS_SUBSIDIARY", "HAS_ASSOCIATE"
        if "co cau dieu hanh" in lowered:
            return "HAS_EXECUTIVE",
        return ()

    @staticmethod
    def _requires_relationship_document_fusion(lowered: str) -> bool:
        return any(term in lowered for term in (
            "phan loai",
            "xep don vi nay vao nhom nao",
            "xep cong ty nay vao nhom nao",
            "quyen bieu quyet",
            "ngay lap bao cao",
            "theo thuyet minh",
        ))

    @staticmethod
    def _context_relationship_predicates(request: TurnRequest) -> tuple[str, ...]:
        context = request.context if isinstance(request.context, dict) else {}
        if context.get("capability_id") != "relationship_graph":
            return ()
        allowed = {"HAS_BOARD_MEMBER", "HAS_EXECUTIVE", "HAS_SUBSIDIARY", "HAS_ASSOCIATE"}
        try:
            from django.conf import settings

            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                allowed.add("HAS_CHIEF_ACCOUNTANT")
                allowed.add("COMMON_CONTROL")
        except Exception:
            pass
        predicates: list[str] = []
        for claim in context.get("claims") or ():
            value = str(claim.get("predicate") or "") if isinstance(claim, dict) else ""
            for candidate in value.replace("&", " ").split():
                if candidate in allowed and candidate not in predicates:
                    predicates.append(candidate)
        return tuple(predicates)

    @staticmethod
    def _relationship_operation(lowered: str, predicates: tuple[str, ...]) -> str:
        if predicates == ("OPERATES",):
            if (
                any(term in lowered for term in (
                    "nhung nha may", "cac nha may", "nha may thuy dien nao",
                    "which plants", "which hydropower plants",
                ))
                or "which " in lowered and "plant" in lowered
            ):
                return "list"
            return "lookup"
        if (
            any(term in lowered for term in ("khong dong thoi", "ngoai tru", "ngoai ra tru", "set difference"))
            or re.search(r"(?:^| )tru(?: |$)", lowered) is not None
        ):
            return "set_difference"
        if len(predicates) > 1 and any(
            term in lowered for term in ("dong thoi", "vua", "giao nhau", "both", "intersection")
        ):
            return "set_intersection"
        if any(term in lowered for term in ("nhieu hon", "bao nhieu nguoi", "bao nhieu cong ty", "dem", "count")):
            return "count_compare" if len(predicates) > 1 else "count"
        if any(term in lowered for term in ("thay doi", "phan biet", "bo nhiem", "mien nhiem", "tu nhiem", "gia nhap", "roi hdqt")):
            return "temporal_diff"
        if any(term in lowered for term in (
            "toan bo", "day du", "danh sach", "liet ke", "gom nhung ai",
            "co nhung ai", "co nhung cong ty", "co nhung cty", "tach truc tiep",
            "cac cong ty con", "nhung cong ty con", "cac cong ty lien ket",
            "nhung cong ty lien ket",
            "complete list", "all subsidiaries",
        )):
            return "complete_set"
        return "lookup"

    @staticmethod
    def _looks_document(lowered: str) -> bool:
        if _financial_document_topics(lowered):
            return True
        explicit = any(marker in lowered for marker in DOCUMENT_MARKERS)
        coordinate = any(marker in lowered for marker in DOCUMENT_COORDINATE_MARKERS)
        qualitative = any(marker in lowered for marker in DOCUMENT_QUALITATIVE_MARKERS) and is_supported_qualitative_request(lowered)
        has_period = bool(re.search(r"\b(?:20\d{2}|q[1-4]|quy\s*[1-4]|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b", lowered))
        return explicit or qualitative or (coordinate and has_period)

    @staticmethod
    def _looks_structured(lowered: str) -> bool:
        return is_valuation_snapshot_request(lowered) or any(token in lowered for token in (
            "roe", "roa", "p/e", "pe", "p/b", "lnst", "loi nhuan sau thue",
            "doanh thu", "net income", "eps",
        ))

    @staticmethod
    def _concept(lowered: str) -> str | None:
        policy = resolve_business_concept(lowered)
        if policy is not None:
            metrics = resolve_metric_keys(None, user_message=lowered)[0]
            if policy.concept_id in _REGISTERED_METRIC_KEYS and len(metrics) == 1:
                return metrics[0]
            return policy.concept_id
        if is_valuation_snapshot_request(lowered):
            return "valuation_snapshot"
        return None

    @staticmethod
    def _period(text: str) -> str | None:
        match = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|20\d{2})\b", text)
        return match.group(1) if match else None


class CoverageResolver:
    def __init__(
        self,
        document_probe: Callable[[Obligation], object] | None = None,
        corpus_snapshot: str | None = None,
        *,
        structured_probe: Callable[[Obligation], object] | None = None,
        relationship_probe: Callable[[Obligation], object] | None = None,
    ):
        self.document_probe = document_probe
        self.structured_probe = structured_probe
        self.relationship_probe = relationship_probe
        self.corpus_snapshot = corpus_snapshot

    def candidates(self, obligation: Obligation) -> tuple[CandidateRoute, ...]:
        required = obligation.requirements
        if _requirements_block_routing(obligation):
            route, capability = ('R3', 'relationship_graph') if obligation.kind == 'relationship' else ('R2', 'document_explanation') if obligation.kind == 'document_fact' else ('R1', 'financial_fact')
            # Preserve the specific request/plan reason so execution and the
            # final answer can distinguish an unresolved identity from an
            # unsupported operation or an empty source.
            reason = next(
                (
                    value for value in (required.unresolved if required else ())
                    if value != "latest_period_unverified"
                ),
                "requirements_unresolved",
            )
            return (CandidateRoute(obligation.obligation_id, route, capability, 'none', 0.0, reason),)
        if obligation.kind == 'comparison' and not obligation.entities:
            return (CandidateRoute(obligation.obligation_id, 'R1', 'financial_fact', 'none', 0.0, 'missing_input_entity'),)
        if obligation.kind == "document_fact":
            result = _probe(
                self.document_probe,
                obligation,
                exact_reason="document_coordinate_coverage",
            )
            state = result.status
            if state == 'exact' and required and required.qualitative_concept:
                state = 'partial'
            return (CandidateRoute(
                obligation.obligation_id,
                "R2",
                "document_explanation",
                state,
                1.0 if state == "exact" else 0.9 if state == "partial" else 0.35 if state == "unknown" else 0.0,
                result.reason_code,
                result.corpus_snapshot or self.corpus_snapshot,
            ),)
        if obligation.kind == "research":
            return (CandidateRoute(obligation.obligation_id, "R4", "directional_outlook", "none", 0.0, "runtime_gated"),)
        if obligation.kind == "relationship":
            graph_result = _probe(
                self.relationship_probe,
                obligation,
                exact_reason="graph_relation_covered",
            )
            graph_state = graph_result.status
            candidates = [CandidateRoute(
                obligation.obligation_id,
                "R3",
                "relationship_graph",
                graph_state,
                1.0 if graph_state == "exact" else 0.35 if graph_state == "unknown" else 0.0,
                graph_result.reason_code,
                graph_result.corpus_snapshot or self.corpus_snapshot,
            )]
            if self.document_probe is not None:
                document_result = _probe(
                    self.document_probe,
                    replace(
                        obligation,
                        kind="document_fact",
                        concept_id=None,
                        operation="coordinate",
                        evidence_requirement="document",
                    ),
                    exact_reason="relationship_document_fallback_covered",
                )
                document_state = document_result.status
                if document_state == 'exact' and required and required.qualitative_concept:
                    document_state = 'partial'
                candidates.append(CandidateRoute(
                    obligation.obligation_id,
                    "R2",
                    "document_explanation",
                    document_state,
                    0.85 if document_state in {'exact', 'partial'} else 0.45 if document_state == "unknown" else 0.0,
                    document_result.reason_code,
                    document_result.corpus_snapshot or self.corpus_snapshot,
                ))
            return tuple(candidates)
        concept_policy = policy_for_concept(obligation.concept_id)
        capability = (
            "corporate_action_history"
            if obligation.kind == "corporate_action"
            else "stable_education"
            if obligation.kind == "education"
            else concept_policy.capability_id
            if obligation.kind == "structured_fact" and concept_policy is not None
            else "financial_fact"
        )
        if obligation.kind not in {"structured_fact", "comparison"}:
            return (CandidateRoute(obligation.obligation_id, "R1", capability, "exact", 1.0, "structured_capability_coverage"),)
        # Without an injected structured catalog probe, preserve the legacy
        # deterministic contract. Production adapters inject the real probe.
        # The injected financial-fact probe only knows statement metrics.  A
        # governed R1 concept owned by another deterministic repository (for
        # example market-cap -> valuation_snapshot) is still valid R1
        # capability coverage; row availability is decided by that handler.
        structured_result = (
            ProbeResult("exact", "structured_capability_coverage", discovery_attempted=False)
            if concept_policy is not None
            and concept_policy.primary_route == "R1"
            and concept_policy.capability_id != "financial_fact"
            # A missing structured probe is the legacy capability contract:
            # the deterministic R1 handler remains eligible and decides row
            # availability during execution.  Only an injected probe can
            # report ``unknown``/``none`` here.
            else (
                ProbeResult("exact", "structured_capability_coverage", discovery_attempted=False)
                if self.structured_probe is None
                else _probe(
                    self.structured_probe,
                    obligation,
                    exact_reason="structured_metric_covered",
                )
            )
        )
        structured_state = structured_result.status
        candidates = [CandidateRoute(
            obligation.obligation_id,
            "R1",
            capability,
            structured_state,
            1.0 if structured_state == "exact" else 0.35 if structured_state == "unknown" else 0.0,
            structured_result.reason_code,
            structured_result.corpus_snapshot,
        )]
        if (
            structured_state != "exact"
            and self.document_probe is not None
            and (concept_policy is None or concept_policy.document_answer_supported)
        ):
            document_obligation = replace(
                obligation,
                kind="document_fact",
                evidence_requirement="document",
                operation="coordinate",
            )
            document_result = _probe(
                self.document_probe,
                document_obligation,
                exact_reason="document_fallback_covered",
            )
            document_state = document_result.status
            candidates.append(CandidateRoute(
                obligation.obligation_id,
                "R2",
                "document_explanation",
                document_state,
                0.9 if document_state == "exact" else 0.45 if document_state == "unknown" else 0.0,
                document_result.reason_code,
                document_result.corpus_snapshot or self.corpus_snapshot,
            ))
        return tuple(candidates)


@dataclass(frozen=True)
class RouteDecision:
    route_id: RouteId
    capability_id: str | None
    reason: str
    mode: Literal["automatic", "explicit"]
    requires_ticker: bool = False
    execution_plan: ExecutionPlan | None = None


class AutomaticRoutePlanner:
    def __init__(self, coverage_resolver: CoverageResolver | None = None):
        self.coverage, self.compiler, self.entities = coverage_resolver or CoverageResolver(), ObligationCompiler(), EntityResolver()

    def plan(
        self,
        request: TurnRequest,
        *,
        has_ticker: bool,
        obligations_override: tuple[Obligation, ...] | None = None,
    ) -> RouteDecision:
        if request.capability_id:
            descriptor = get_capability(request.capability_id)
            route_id = descriptor.release_train if descriptor else "R1"
            if obligations_override and request.capability_id in {
                "document_explanation", "financial_fact", "financial_ratio", "cash_flow", "comparison",
            }:
                obligations = tuple(item for item in obligations_override if item.kind != "education")
                candidates = tuple(
                    CandidateRoute(item.obligation_id, route_id, request.capability_id, "unknown", 0.9, "explicit_capability")
                    for item in obligations
                )
                if route_id == "R2":
                    candidates = tuple(
                        next((candidate for candidate in self.coverage.candidates(item) if candidate.route_id == "R2"), fallback)
                        for item, fallback in zip(obligations, candidates)
                    )
                plan = ExecutionPlan(
                    "request-execution/v3", "explicit_debug", obligations,
                    tuple(ExecutionStep(f"step-{index}", item.obligation_id, route_id, request.capability_id) for index, item in enumerate(obligations, 1)),
                    candidates, confidence=0.9, corpus_snapshot=self.coverage.corpus_snapshot,
                )
                return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", not has_ticker, plan)
            if request.capability_id == "document_explanation":
                obligations = self.compiler.compile(request, tickers=self.entities.resolve_tickers(request.text, request.ticker))
                document = next((item for item in obligations if item.kind == "document_fact"), Obligation("document-1", "document_fact", self.entities.resolve_tickers(request.text, request.ticker), operation="coordinate", evidence_requirement="document"))
                candidate = self.coverage.candidates(document)[0]
                plan = ExecutionPlan("coverage-first-v1", "explicit_debug", (document,), (ExecutionStep("step-1", document.obligation_id, "R2", "document_explanation"),), (candidate,), confidence=0.9, corpus_snapshot=self.coverage.corpus_snapshot)
                return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", not has_ticker, plan)
            if route_id in {"R3", "R4"}:
                compiled = self.compiler.compile(
                    request,
                    tickers=self.entities.resolve_tickers(request.text, request.ticker),
                )
                obligation = next(
                    (
                        item for item in compiled
                        if item.kind == ("research" if route_id == "R4" else "relationship")
                    ),
                    Obligation("gated-1", "research" if route_id == "R4" else "relationship"),
                )
                candidate = next(
                    (
                        item for item in self.coverage.candidates(obligation)
                        if item.route_id == route_id
                    ),
                    CandidateRoute(obligation.obligation_id, route_id, request.capability_id, "none", 0.0, "runtime_gated"),
                )
                plan = ExecutionPlan("coverage-first-v2", "explicit_debug", (obligation,), (ExecutionStep("step-1", obligation.obligation_id, route_id, request.capability_id),), (candidate,), confidence=candidate.authority_score)
                return RouteDecision(route_id, request.capability_id, "runtime_gated", "explicit", False, plan)
            return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", False)
        tickers = self.entities.resolve_tickers(request.text, request.ticker)
        obligations = obligations_override or self.compiler.compile(request, tickers=tickers)
        candidates = tuple(candidate for obligation in obligations for candidate in self.coverage.candidates(obligation))
        coverage_rank = {"exact": 4, "partial": 3, "unknown": 2, "none": 1, "error": 0}
        selected = tuple(
            max(
                (candidate for candidate in candidates if candidate.obligation_id == obligation.obligation_id),
                key=lambda candidate: (coverage_rank[candidate.coverage], candidate.authority_score),
            )
            for obligation in obligations
        )
        clarification = "Cần mã cổ phiếu cụ thể để xác định tài liệu cần tra cứu." if any(c.route_id == "R2" for c in selected) and not has_ticker else None
        steps = tuple(ExecutionStep(f"step-{index}", obligation.obligation_id, candidate.route_id, candidate.capability_id) for index, (obligation, candidate) in enumerate(zip(obligations, selected), 1))
        plan = ExecutionPlan("coverage-first-v2", "automatic", obligations, steps, candidates, clarification, min((candidate.authority_score for candidate in selected), default=0.0), corpus_snapshot=self.coverage.corpus_snapshot)
        first = next((candidate for candidate in selected if candidate.route_id == "R2"), selected[0])
        return RouteDecision(first.route_id, first.capability_id, first.reason_code, "automatic", clarification is not None, plan)


automatic_route_planner = AutomaticRoutePlanner()


def has_document_obligation(text: str) -> bool:
    return ObligationCompiler._looks_document(_fold(text))
