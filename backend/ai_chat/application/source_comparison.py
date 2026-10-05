"""Bounded source-comparison and provenance helpers.

The request/execution contracts already carry claims and evidence receipts.
This module keeps source comparison as a small, repository-agnostic concern:
it detects explicit cross-source intent and counts only provenance-backed
publications. It does not create an answer state or render user text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit


SourceComparisonStatus = Literal["none", "single", "duplicate", "agree", "conflict", "unknown"]
SourceIdentityKind = Literal["primary", "uri", "content", "version", "locator", "projection", "unknown"]

_DERIVED_MARKERS = (
    "projection",
    "projected",
    "mirror",
    "mirrored",
    "derived",
    "inherited",
    "replica",
    "replicated",
    "local_r1",
    "local-r1",
)
_SOURCE_COMPARISON_CUES = (
    "hai nguon",
    "hai tai lieu",
    "giua hai nguon",
    "giua cac nguon",
    "giua hai tai lieu",
    "giua cac tai lieu",
    "cross source",
    "cross-source",
    "between sources",
    "between documents",
    "nguon a",
    "nguon b",
    "tai lieu a",
    "tai lieu b",
)
_SOURCE_PREFERENCE_CUES = (
    "uu tien nguon",
    "chon nguon",
    "nguon nao nen duoc uu tien",
    "nguon nao duoc uu tien",
    "nguon nao dang tin cay hon",
    "nguon nao tin cay hon",
    "giai quyet chenh lech giua cac nguon",
    "giai quyet mau thuan giua cac nguon",
    "resolve the source conflict",
    "which source should be preferred",
    "which source is more reliable",
)
_SOURCE_COUNT_WORDS = {
    "hai": 2,
    "ba": 3,
    "bon": 4,
    "nam": 5,
    "sau": 6,
}
_SOURCE_COUNT_RE = re.compile(
    r"\b(?P<count>[2-9]|hai|ba|bon|nam|sau)\s+"
    r"(?P<kind>nguon|tai lieu|sources?|documents?)\b"
)
_PRIMARY_ID_KEYS = (
    "primary_source_ref",
    "primary_source_id",
    "source_document_id",
    "publication_id",
)


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        char
        for char in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(char) != "Mn"
    )


def _clean(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def _normal_identifier(value: object) -> str:
    return _fold(_clean(value)).strip(" /")


def _normal_locator(value: object) -> str:
    """Drop page/fragment locators while preserving URI path case."""

    raw = _clean(value)
    if not raw:
        return ""
    raw = re.sub(
        r"(?i)(?::|[/#])(?:page|pages|line|lines|offset|fragment)[=:/-].*$",
        "",
        raw,
    )
    raw = raw.split("#", 1)[0]
    try:
        parsed = urlsplit(raw)
    except ValueError:
        parsed = None
    if parsed and (parsed.scheme or parsed.netloc):
        scheme = parsed.scheme.casefold()
        netloc = parsed.netloc.casefold()
        path = re.sub(r"/+", "/", parsed.path).rstrip("/")
        query = "&".join(
            pair for pair in parsed.query.split("&") if pair
            and pair.split("=", 1)[0].casefold() not in {"page", "pages", "line", "lines", "offset", "fragment"}
        )
        return urlunsplit((scheme, netloc, path, query, ""))
    return _normal_identifier(raw)


def _is_uri(value: object) -> bool:
    raw = _clean(value)
    if not raw:
        return False
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return False
    return bool(parsed.scheme and (parsed.netloc or parsed.scheme in {"urn", "knowledge", "sha256", "file"}))


def _is_content_hash(value: object) -> bool:
    normalized = _normal_identifier(value)
    return bool(
        re.fullmatch(r"(?:sha256|sha1|md5):[0-9a-f]{32,64}", normalized)
        or re.fullmatch(r"[0-9a-f]{64}", normalized)
    )


def _record(value: object) -> dict[str, Any]:
    if isinstance(value, Mapping):
        raw = dict(value)
    else:
        raw = {
            key: getattr(value, key, None)
            for key in ("evidence_id", "source_type", "source_ref", "claim_scope", "metadata")
        }
    metadata = raw.get("metadata")
    merged = dict(metadata) if isinstance(metadata, Mapping) else {}
    merged.update({key: item for key, item in raw.items() if key != "metadata" and item is not None})
    authority = merged.get("data_authority")
    if isinstance(authority, Mapping):
        for key in _PRIMARY_ID_KEYS:
            if not _clean(merged.get(key)) and _clean(authority.get(key)):
                merged[key] = authority[key]
    return merged


def _derived_source(record: Mapping[str, Any]) -> bool:
    values = [
        _fold(record.get(key))
        for key in ("source_type", "source_authority", "projection_version", "extractor", "audit_status")
        if _clean(record.get(key))
    ]
    authority = record.get("data_authority")
    if isinstance(authority, Mapping):
        values.extend(_fold(item) for item in authority.values() if _clean(item))
    return any(marker in value for value in values for marker in _DERIVED_MARKERS)


def _first(record: Mapping[str, Any], *keys: str) -> object:
    for key in keys:
        value = record.get(key)
        if isinstance(value, (list, tuple, set)):
            value = next((item for item in value if _clean(item)), None)
        if _clean(value):
            return value
    return None


@dataclass(frozen=True)
class SourceIdentity:
    """Equivalence and independence information for one evidence receipt."""

    key: str | None
    kind: SourceIdentityKind
    stable: bool
    equivalence_keys: tuple[str, ...] = ()
    locator: str | None = None
    reason: str = ""

    @property
    def independence_key(self) -> str | None:
        return self.key if self.stable else None

    @property
    def independence_known(self) -> bool:
        return self.independence_key is not None


def source_identity(value: object) -> SourceIdentity:
    """Extract source identity from a receipt-like object.

    Explicit primary publication identity and canonical source URI are stable.
    A version, chunk, cell, filename, or receipt ID is retained only as a
    duplicate/grouping hint. Derived projections and mirrors need an explicit
    primary identity before they can count as a publication.
    """

    record = _record(value)
    derived = _derived_source(record)
    primary = _clean(_first(record, *_PRIMARY_ID_KEYS))
    source_uri = _clean(_first(record, "source_uri", "source_url"))
    source_ref = _clean(record.get("source_ref"))
    version = _normal_identifier(_first(record, "document_version_id", "version_id"))
    source_locator = _clean(record.get("source_locator"))
    source_file = _clean(_first(record, "source_file", "file_path"))
    cell = _normal_identifier(_first(record, "cell_id", "source_cell_id", "source_cell"))
    chunk = _normal_identifier(_first(record, "chunk_id", "source_chunk_id"))
    evidence_id = _normal_identifier(record.get("evidence_id"))

    if primary:
        key = f"primary:{_normal_locator(primary)}"
        keys = [key]
        if _is_content_hash(version):
            keys.append(f"content:{_normal_identifier(version)}")
        if source_uri:
            keys.append(f"uri:{_normal_locator(source_uri)}")
        locator = _normal_locator(source_locator or source_uri or primary)
        if locator:
            keys.append(f"locator:{locator}")
            if _is_content_hash(locator):
                keys.append(f"content:{_normal_identifier(locator)}")
        return SourceIdentity(
            key=key,
            kind="primary",
            stable=True,
            equivalence_keys=tuple(dict.fromkeys(keys)),
            locator=locator or None,
            reason="primary_publication_identity",
        )

    if source_uri:
        uri = _normal_locator(source_uri)
        key = f"uri:{uri}"
        if derived:
            keys = [key]
            if version:
                keys.append(f"version:{version}")
            if _is_content_hash(version):
                keys.append(f"content:{_normal_identifier(version)}")
            return SourceIdentity(
                key=key,
                kind="projection",
                stable=False,
                equivalence_keys=tuple(dict.fromkeys(keys)),
                locator=uri,
                reason="derived_source_primary_missing",
            )
        keys = [key]
        if version:
            keys.append(f"version:{version}")
        if _is_content_hash(version):
            keys.append(f"content:{_normal_identifier(version)}")
        return SourceIdentity(
            key=key,
            kind="uri",
            stable=True,
            equivalence_keys=tuple(dict.fromkeys(keys)),
            locator=uri,
            reason="stable_source_uri",
        )

    if source_ref and _is_uri(source_ref):
        reference = _normal_locator(source_ref)
        key = f"uri:{reference}"
        if derived:
            keys = [key]
            if version:
                keys.append(f"version:{version}")
            if _is_content_hash(version):
                keys.append(f"content:{_normal_identifier(version)}")
            return SourceIdentity(
                key=key,
                kind="projection",
                stable=False,
                equivalence_keys=tuple(dict.fromkeys(keys)),
                locator=reference,
                reason="derived_source_primary_missing",
            )
        keys = [key]
        if _is_content_hash(version):
            keys.append(f"content:{_normal_identifier(version)}")
        if version:
            keys.append(f"version:{version}")
        return SourceIdentity(
            key=key,
            kind="uri",
            stable=True,
            equivalence_keys=tuple(dict.fromkeys(keys)),
            locator=reference,
            reason="stable_source_ref",
        )

    content = _normal_locator(source_locator)
    if content and _is_content_hash(content):
        key = f"content:{content}"
        if derived:
            keys = [key]
            if version:
                keys.append(f"version:{version}")
            if _is_content_hash(version):
                keys.append(f"content:{_normal_identifier(version)}")
            return SourceIdentity(
                key=key,
                kind="projection",
                stable=False,
                equivalence_keys=tuple(dict.fromkeys(keys)),
                locator=content,
                reason="derived_content_locator_primary_missing",
            )
        keys = [key]
        if version:
            keys.append(f"version:{version}")
        return SourceIdentity(
            key=key,
            kind="content",
            stable=True,
            equivalence_keys=tuple(dict.fromkeys(keys)),
            locator=content,
            reason="stable_content_locator",
        )

    if version:
        key = f"version:{version}"
        keys = [key]
        if _is_content_hash(version):
            keys.append(f"content:{_normal_identifier(version)}")
        return SourceIdentity(
            key=key,
            kind="version",
            stable=False,
            equivalence_keys=tuple(keys),
            locator=_normal_locator(source_locator or source_file) or None,
            reason="document_version_without_primary_identity",
        )
    if cell:
        key = f"cell:{cell}"
        return SourceIdentity(
            key=key,
            kind="locator",
            stable=False,
            equivalence_keys=(key,),
            locator=key,
            reason="cell_locator_without_primary_identity",
        )
    if chunk:
        key = f"chunk:{chunk}"
        return SourceIdentity(
            key=key,
            kind="locator",
            stable=False,
            equivalence_keys=(key,),
            locator=key,
            reason="chunk_locator_without_primary_identity",
        )
    if source_file:
        key = f"file:{_normal_identifier(source_file)}"
        return SourceIdentity(
            key=key,
            kind="locator",
            stable=False,
            equivalence_keys=(key,),
            locator=key,
            reason="source_file_without_primary_identity",
        )
    if evidence_id:
        key = f"evidence:{evidence_id}"
        return SourceIdentity(
            key=key,
            kind="unknown",
            stable=False,
            equivalence_keys=(key,),
            reason="receipt_id_without_source_identity",
        )
    return SourceIdentity(
        key=None,
        kind="unknown",
        stable=False,
        reason="source_provenance_missing",
    )


@dataclass(frozen=True)
class SourceObservation:
    evidence_id: str | None
    value: Any
    metric: str | None
    ticker: str | None
    period: str | None
    period_end: str | None
    scope: str | None
    unit: str | None
    identity: SourceIdentity
    claim_index: int | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def typed(self) -> bool:
        return bool(
            self.value is not None
            and self.metric
            and self.ticker
            and (self.period_end or self.period)
            and self.scope
            and self.unit
        )

    @property
    def fact_key(self) -> tuple[str | None, ...]:
        return tuple(
            _normal_identifier(value) if value is not None else None
            for value in (
                self.metric,
                self.ticker,
                self.period_end or self.period,
                self.scope,
                self.unit,
            )
        )


@dataclass(frozen=True)
class SourceComparison:
    status: SourceComparisonStatus
    observations: tuple[SourceObservation, ...] = ()
    source_groups: tuple[tuple[SourceObservation, ...], ...] = ()
    independent_source_count: int = 0
    known_source_keys: tuple[str, ...] = ()
    duplicate_observations: tuple[SourceObservation, ...] = ()
    conflicting_observations: tuple[SourceObservation, ...] = ()
    reason_code: str = "source_comparison_no_observations"
    required_independent_sources: int = 2

    @property
    def independent(self) -> bool:
        return self.independent_source_count >= self.required_independent_sources

    @property
    def values_agree(self) -> bool:
        return self.status == "agree"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason_code": self.reason_code,
            "independent_source_count": self.independent_source_count,
            "required_independent_sources": self.required_independent_sources,
            "known_source_keys": list(self.known_source_keys),
            "evidence_ids": [item.evidence_id for item in self.observations if item.evidence_id],
            "duplicate_evidence_ids": [item.evidence_id for item in self.duplicate_observations if item.evidence_id],
            "conflicting_evidence_ids": [item.evidence_id for item in self.conflicting_observations if item.evidence_id],
        }


def _value_token(value: object) -> tuple[str, object]:
    if value is None:
        return ("none", "")
    if isinstance(value, bool):
        return ("bool", value)
    raw = str(value).strip()
    # Do not remove commas: Vietnamese decimal/thousands conventions are
    # ambiguous without the unit parser. Equality here is deliberately safe.
    if re.fullmatch(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?", raw):
        try:
            return ("number", Decimal(raw).normalize())
        except InvalidOperation:
            pass
    return ("text", _fold(_clean(value)))


def _merge_fact_record(claim: object, receipt: object, *, allow_claim_fallback: bool) -> dict[str, Any]:
    """Use each receipt's observed slots; only single-receipt claims may fall back."""

    receipt_record = _record(receipt)
    claim_record = _record(claim)
    merged = dict(receipt_record)
    if allow_claim_fallback:
        for key in ("value", "value_scaled", "amount", "metric", "metric_key", "concept_id", "ticker", "period", "period_end", "date", "scope", "consolidated", "unit"):
            if not _clean(merged.get(key)) and claim_record.get(key) is not None:
                merged[key] = claim_record[key]
    merged["evidence_id"] = receipt_record.get("evidence_id") or claim_record.get("evidence_id")
    return merged


def _make_observation(claim: object, receipt: object, claim_index: int, *, allow_claim_fallback: bool) -> SourceObservation:
    receipt_record = _record(receipt)
    record = _merge_fact_record(claim, receipt, allow_claim_fallback=allow_claim_fallback)
    metadata = receipt_record.get("metadata")
    return SourceObservation(
        evidence_id=_clean(receipt_record.get("evidence_id")) or None,
        value=_first(record, "value", "value_scaled", "amount"),
        metric=_clean(_first(record, "metric", "metric_key", "concept_id")) or None,
        ticker=_clean(record.get("ticker")).upper() or None,
        period=_clean(record.get("period")) or None,
        period_end=_clean(_first(record, "period_end", "date")) or None,
        scope=_clean(record.get("scope")) or (
            "consolidated" if record.get("consolidated") is True
            else "separate" if record.get("consolidated") is False
            else None
        ),
        unit=_clean(record.get("unit")) or None,
        identity=source_identity(receipt),
        claim_index=claim_index,
        metadata=dict(metadata) if isinstance(metadata, Mapping) else {},
    )


def source_observations(
    claims: Iterable[object] = (),
    receipts: Iterable[object] = (),
) -> tuple[SourceObservation, ...]:
    """Join grounded claims to receipts without cloning multi-source claims."""

    claim_items = tuple(claims or ())
    receipt_items = tuple(receipts or ())
    by_id = {
        _clean(_record(receipt).get("evidence_id")): receipt
        for receipt in receipt_items
        if _clean(_record(receipt).get("evidence_id"))
    }
    output: list[SourceObservation] = []
    for index, claim in enumerate(claim_items):
        record = _record(claim)
        raw_ids = record.get("evidence_ids") or record.get("source_evidence_ids") or record.get("evidence_id")
        if isinstance(raw_ids, (str, bytes)):
            evidence_ids = (raw_ids,)
        elif isinstance(raw_ids, Iterable):
            evidence_ids = tuple(raw_ids)
        else:
            evidence_ids = ()
        allow_fallback = len(evidence_ids) == 1
        for raw_id in evidence_ids:
            evidence_id = _clean(raw_id)
            receipt = by_id.get(evidence_id)
            if receipt is None:
                continue
            output.append(_make_observation(claim, receipt, index, allow_claim_fallback=allow_fallback))
    if not claim_items:
        output.extend(
            _make_observation({}, receipt, index, allow_claim_fallback=False)
            for index, receipt in enumerate(receipt_items)
        )
    return tuple(output)


def _group_observations(observations: tuple[SourceObservation, ...]) -> tuple[tuple[SourceObservation, ...], ...]:
    groups: list[list[SourceObservation]] = []
    keys: list[set[str]] = []
    for observation in observations:
        observation_keys = set(observation.identity.equivalence_keys)
        matches = [index for index, group_keys in enumerate(keys) if observation_keys and observation_keys.intersection(group_keys)]
        if not matches:
            groups.append([observation])
            keys.append(set(observation_keys))
            continue
        first = matches[0]
        groups[first].append(observation)
        keys[first].update(observation_keys)
        for index in reversed(matches[1:]):
            groups[first].extend(groups.pop(index))
            keys[first].update(keys.pop(index))
    return tuple(tuple(group) for group in groups)


def compare_sources(
    observations: Iterable[SourceObservation],
    *,
    require_independent: int = 2,
) -> SourceComparison:
    """Compare one typed fact across provenance-backed source groups."""

    if isinstance(require_independent, bool) or require_independent < 1:
        raise ValueError("require_independent must be a positive integer")
    items = tuple(observations or ())
    if not items:
        return SourceComparison(status="none", required_independent_sources=require_independent)
    groups = _group_observations(items)
    independent_groups = tuple(
        group for group in groups if any(item.identity.independence_known for item in group)
    )
    independent_keys = tuple(dict.fromkeys(
        item.identity.independence_key
        for group in independent_groups
        for item in group
        if item.identity.independence_key
    ))
    independent_count = len(independent_groups)
    duplicate = tuple(item for group in groups if len(group) > 1 for item in group[1:])
    common_fact = items[0].fact_key
    if any(not item.typed for item in items):
        status = "single" if len(items) == 1 else "unknown"
        return SourceComparison(
            status=status,
            observations=items,
            source_groups=groups,
            independent_source_count=independent_count,
            known_source_keys=independent_keys,
            duplicate_observations=duplicate,
            reason_code="source_comparison_observation_incomplete",
            required_independent_sources=require_independent,
        )
    if any(item.fact_key != common_fact for item in items):
        return SourceComparison(
            status="unknown",
            observations=items,
            source_groups=groups,
            independent_source_count=independent_count,
            known_source_keys=independent_keys,
            duplicate_observations=duplicate,
            reason_code="source_comparison_mismatched_facts",
            required_independent_sources=require_independent,
        )
    if independent_count >= require_independent:
        values = {_value_token(item.value) for item in items}
        if len(values) == 1:
            return SourceComparison(
                status="agree",
                observations=items,
                source_groups=groups,
                independent_source_count=independent_count,
                known_source_keys=independent_keys,
                duplicate_observations=duplicate,
                reason_code="source_comparison_sources_agree",
                required_independent_sources=require_independent,
            )
        return SourceComparison(
            status="conflict",
            observations=items,
            source_groups=groups,
            independent_source_count=independent_count,
            known_source_keys=independent_keys,
            duplicate_observations=duplicate,
            conflicting_observations=items,
            reason_code="source_comparison_sources_conflict",
            required_independent_sources=require_independent,
        )
    if len(items) == 1:
        return SourceComparison(
            status="single",
            observations=items,
            source_groups=groups,
            independent_source_count=independent_count,
            known_source_keys=independent_keys,
            reason_code="source_comparison_single_source",
            required_independent_sources=require_independent,
        )
    if len(groups) == 1:
        same_values = len({_value_token(item.value) for item in items}) == 1
        return SourceComparison(
            status="duplicate",
            observations=items,
            source_groups=groups,
            independent_source_count=independent_count,
            known_source_keys=independent_keys,
            duplicate_observations=duplicate,
            conflicting_observations=() if same_values else items,
            reason_code=(
                "source_comparison_duplicate_source"
                if same_values else "source_comparison_same_source_conflict"
            ),
            required_independent_sources=require_independent,
        )
    return SourceComparison(
        status="unknown",
        observations=items,
        source_groups=groups,
        independent_source_count=independent_count,
        known_source_keys=independent_keys,
        duplicate_observations=duplicate,
        reason_code="source_comparison_independence_unknown",
        required_independent_sources=require_independent,
    )


def source_comparison_requested(text: object) -> bool:
    """Recognize explicit source comparison; reference wording alone is false."""

    folded = _fold(text)
    return bool(
        required_source_count(folded)
        or any(cue in folded for cue in (*_SOURCE_COMPARISON_CUES, *_SOURCE_PREFERENCE_CUES))
    )


def required_source_count(text: object) -> int | None:
    """Return an explicitly requested source count, without guessing one.

    A count is carried by the request text so downstream validation can keep
    ``three sources`` distinct from the default two-source comparison.  This
    helper intentionally does not infer a count from receipt cardinality.
    """

    folded = _fold(text)
    match = _SOURCE_COUNT_RE.search(folded)
    if not match:
        return None
    raw = match.group("count")
    return int(raw) if raw.isdigit() else _SOURCE_COUNT_WORDS[raw]


def source_preference_requested(text: object) -> bool:
    folded = _fold(text)
    return any(cue in folded for cue in _SOURCE_PREFERENCE_CUES)


has_source_comparison_intent = source_comparison_requested
requires_source_preference = source_preference_requested


__all__ = [
    "SourceComparison",
    "SourceComparisonStatus",
    "SourceIdentity",
    "SourceObservation",
    "compare_sources",
    "has_source_comparison_intent",
    "requires_source_preference",
    "source_comparison_requested",
    "source_identity",
    "source_observations",
    "source_preference_requested",
    "required_source_count",
]
