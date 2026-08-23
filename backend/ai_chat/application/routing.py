from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Literal

from ai_chat.application.catalog import get_capability
from ai_chat.application.qualitative_documents import qualitative_route_markers, is_supported_qualitative_request
from ai_chat.domain.contracts import CandidateRoute, ExecutionPlan, ExecutionStep, Obligation, RouteId, TurnRequest

DOCUMENT_MARKERS = ("thuyết minh", "thuyet minh", "báo cáo tài chính", "bao cao tai chinh", "bctc", "financial statements", "notes to")
DOCUMENT_COORDINATE_MARKERS = ("dư nợ", "du no", "cho vay", "tiền mặt", "tien mat", "khoản phải thu", "khoan phai thu", "hàng tồn kho", "hang ton kho", "nợ xấu", "no xau", "dự phòng", "du phong", "tài sản cố định", "tai san co dinh", "vốn chủ sở hữu", "von chu so huu", "doanh thu thuần", "doanh thu thuan")
DOCUMENT_QUALITATIVE_MARKERS = qualitative_route_markers()
_TICKER_RE = re.compile(r"(?<!\w)([A-Za-z]{2,5})(?!\w)")


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    return "".join(c for c in unicodedata.normalize("NFD", translated).casefold() if unicodedata.category(c) != "Mn")


class InputNormalizer:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False):
        # Production must inject the live company universe.  An empty fallback
        # intentionally resolves only explicit request.ticker values and does
        # not guess lowercase words from a hardcoded symbol list.
        self._universe = universe or ()
        self._legacy_uppercase = legacy_uppercase

    def text(self, value: str) -> str:
        return " ".join(str(value or "").strip().split())

    def tickers(self, value: str) -> tuple[str, ...]:
        matches = tuple(dict.fromkeys(m.group(1) for m in _TICKER_RE.finditer(self.text(value))))
        universe = self._known_universe()
        return tuple(token.upper() for token in matches if token.upper() in universe or (self._legacy_uppercase and token.isupper()))

    def _known_universe(self) -> set[str]:
        try:
            source = self._universe() if callable(self._universe) else self._universe
        except Exception:
            # Universe lookup is an optional enrichment; never turn a normal
            # chat request into a 500 when the backing symbol DB is unavailable.
            source = ()
        return {str(item).upper() for item in (source or ())}


class EntityResolver:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False):
        self.normalizer = InputNormalizer(universe, legacy_uppercase=legacy_uppercase)

    def resolve_tickers(self, text: str, explicit: str | None = None) -> tuple[str, ...]:
        values = ((explicit,) if explicit else ()) + self.normalizer.tickers(text)
        return tuple(dict.fromkeys(str(value).upper() for value in values if value))


class ObligationCompiler:
    def compile(self, request: TurnRequest, *, tickers: tuple[str, ...] = ()) -> tuple[Obligation, ...]:
        text, lowered = request.text.strip(), _fold(request.text)
        obligations: list[Obligation] = []
        if any(token in lowered for token in ("la gi", "what is", "define", "dinh nghia")):
            obligations.append(Obligation("education-1", "education", concept_id=self._concept(lowered), operation="define"))
        corporate = any(token in lowered for token in ("co tuc", "cổ tức", "corporate action", "chia co tuc", "quyen mua", "phat hanh"))
        if corporate:
            actions = ("cash_dividend", "stock_dividend") if any(token in lowered for token in ("co tuc", "cổ tức")) else ()
            obligations.append(Obligation("corporate-action-1", "corporate_action", tickers, operation="history", evidence_requirement="structured", action_types=actions, fetch_all=any(token in lowered for token in ("toan bo", "toàn bộ", "lich su", "lịch sử"))))
        document_obligation = self._looks_document(lowered)
        if not corporate and self._looks_structured(lowered) and not document_obligation:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, concept_id=self._concept(lowered), evidence_requirement="structured"))
        if document_obligation:
            obligations.append(Obligation("document-1", "document_fact", tickers, concept_id=self._concept(lowered), operation="coordinate", evidence_requirement="document", period=self._period(text)))
        if not obligations:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, evidence_requirement="structured"))
        return tuple(obligations)

    @staticmethod
    def _looks_document(lowered: str) -> bool:
        explicit = any(marker in lowered for marker in DOCUMENT_MARKERS)
        coordinate = any(marker in lowered for marker in DOCUMENT_COORDINATE_MARKERS)
        qualitative = any(marker in lowered for marker in DOCUMENT_QUALITATIVE_MARKERS) and is_supported_qualitative_request(lowered)
        has_period = bool(re.search(r"\b(?:20\d{2}|q[1-4]|quy\s*[1-4]|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b", lowered))
        return explicit or qualitative or (coordinate and has_period)

    @staticmethod
    def _looks_structured(lowered: str) -> bool:
        return any(token in lowered for token in ("roe", "roa", "p/e", "pe", "p/b", "lnst", "doanh thu", "net income", "eps"))

    @staticmethod
    def _concept(lowered: str) -> str | None:
        for concept, tokens in (("roe", ("roe",)), ("roa", ("roa",)), ("pe", ("p/e", "pe")), ("cash", ("tien mat", "tiền mặt")), ("loans", ("du no", "dư nợ", "cho vay"))):
            if any(token in lowered for token in tokens):
                return concept
        return None

    @staticmethod
    def _period(text: str) -> str | None:
        match = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|20\d{2})\b", text)
        return match.group(1) if match else None


class CoverageResolver:
    def __init__(self, document_probe: Callable[[Obligation], bool | None] | None = None, corpus_snapshot: str | None = None):
        self.document_probe, self.corpus_snapshot = document_probe, corpus_snapshot

    def candidates(self, obligation: Obligation) -> tuple[CandidateRoute, ...]:
        if obligation.kind == "document_fact":
            coverage = self.document_probe(obligation) if self.document_probe else None
            state = "exact" if coverage is True else "none" if coverage is False else "unknown"
            return (CandidateRoute(obligation.obligation_id, "R2", "document_explanation", state, 1.0, "document_coordinate_coverage", self.corpus_snapshot),)
        if obligation.kind == "research":
            return (CandidateRoute(obligation.obligation_id, "R4", "directional_outlook", "none", 0.0, "runtime_gated"),)
        if obligation.kind == "relationship":
            return (CandidateRoute(obligation.obligation_id, "R3", None, "none", 0.0, "runtime_unavailable"),)
        capability = "corporate_action_history" if obligation.kind == "corporate_action" else "stable_education" if obligation.kind == "education" else "financial_fact"
        return (CandidateRoute(obligation.obligation_id, "R1", capability, "exact", 1.0, "structured_capability_coverage"),)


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

    def plan(self, request: TurnRequest, *, has_ticker: bool) -> RouteDecision:
        if request.capability_id:
            descriptor = get_capability(request.capability_id)
            route_id = descriptor.release_train if descriptor else "R1"
            if request.capability_id == "document_explanation":
                obligations = self.compiler.compile(request, tickers=self.entities.resolve_tickers(request.text, request.ticker))
                document = next((item for item in obligations if item.kind == "document_fact"), Obligation("document-1", "document_fact", self.entities.resolve_tickers(request.text, request.ticker), operation="coordinate", evidence_requirement="document"))
                candidate = self.coverage.candidates(document)[0]
                plan = ExecutionPlan("coverage-first-v1", "explicit_debug", (document,), (ExecutionStep("step-1", document.obligation_id, "R2", "document_explanation"),), (candidate,), confidence=0.9, corpus_snapshot=self.coverage.corpus_snapshot)
                return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", not has_ticker, plan)
            if route_id in {"R3", "R4"}:
                document = Obligation("gated-1", "research" if route_id == "R4" else "relationship")
                candidate = self.coverage.candidates(document)[0]
                plan = ExecutionPlan("coverage-first-v1", "explicit_debug", (document,), (ExecutionStep("step-1", document.obligation_id, route_id, request.capability_id),), (candidate,), confidence=0.0)
                return RouteDecision(route_id, request.capability_id, "runtime_gated", "explicit", False, plan)
            return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", False)
        tickers = self.entities.resolve_tickers(request.text, request.ticker)
        obligations = self.compiler.compile(request, tickers=tickers)
        candidates = tuple(candidate for obligation in obligations for candidate in self.coverage.candidates(obligation))
        selected = tuple(next(candidate for candidate in candidates if candidate.obligation_id == obligation.obligation_id) for obligation in obligations)
        clarification = "Cần mã cổ phiếu cụ thể để xác định tài liệu cần tra cứu." if any(c.route_id == "R2" for c in selected) and not has_ticker else None
        steps = tuple(ExecutionStep(f"step-{index}", obligation.obligation_id, candidate.route_id, candidate.capability_id) for index, (obligation, candidate) in enumerate(zip(obligations, selected), 1))
        plan = ExecutionPlan("coverage-first-v1", "automatic", obligations, steps, selected, clarification, 0.9, corpus_snapshot=self.coverage.corpus_snapshot)
        first = next((candidate for candidate in selected if candidate.route_id == "R2"), selected[0])
        return RouteDecision(first.route_id, first.capability_id, first.reason_code, "automatic", clarification is not None, plan)


automatic_route_planner = AutomaticRoutePlanner()


def has_document_obligation(text: str) -> bool:
    return ObligationCompiler._looks_document(_fold(text))
