"""Versioned, deterministic finance education registry and renderer.

``stable_education`` is deliberately independent from every LLM/provider.  The
curated registry is the source of truth; an eventual LLM-backed education
synthesis capability must be admitted and metered separately.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import Answer, EvidenceReceipt


SUPPORTED_EDUCATION_LOCALES = ("vi", "en", "zh-CN", "zh-TW")
EDUCATION_AUTHORITY = "product.curated.education.v1"
_CONTENT_FIELDS = ("definition", "formula", "interpretation", "caveats")


def _default_registry_path() -> Path:
    return Path(__file__).resolve().parents[1] / "content" / "education" / "v1" / "topics.json"


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _contains_alias(text: str, alias: str) -> bool:
    if any("\u3400" <= char <= "\u9fff" for char in alias):
        return alias in text
    return re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text, flags=re.UNICODE) is not None


def _has_marker(text: str, markers: tuple[str, ...]) -> bool:
    return any(_contains_alias(text, _normalize(marker)) for marker in markers)


def _select_locale(locale: str | None) -> str:
    folded = str(locale or "vi").replace("_", "-").casefold()
    if folded.startswith("en"):
        return "en"
    if folded in {"zh-tw", "zh-hant", "tw"}:
        return "zh-TW"
    if folded.startswith("zh") or folded == "cn":
        return "zh-CN"
    return "vi"


class EducationRegistry:
    """Validated immutable-by-convention view over a registry mapping."""

    def __init__(self, raw: Mapping[str, Any] | None = None, *, path: Path | None = None):
        if raw is not None and path is not None:
            raise ValueError("provide either raw or path, not both")
        if raw is None:
            source = path or _default_registry_path()
            try:
                raw = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"education registry is unavailable: {source}") from exc
        self._raw = self._validate(raw)

    @staticmethod
    def _validate(raw: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, Mapping):
            raise ValueError("education registry must be an object")
        data = dict(raw)
        if data.get("schema_version") != "education_registry.v1":
            raise ValueError("unsupported education registry schema_version")
        if data.get("authority") != EDUCATION_AUTHORITY:
            raise ValueError("unexpected education registry authority")
        if data.get("review_status") not in {"pending_product_review", "approved"}:
            raise ValueError("education registry has invalid review_status")
        if not isinstance(data.get("content_version"), str) or not data["content_version"].strip():
            raise ValueError("education registry has no content_version")
        topics = data.get("topics")
        if not isinstance(topics, Mapping) or not topics:
            raise ValueError("education registry topics must be a non-empty object")
        seen_aliases: dict[tuple[str, str], str] = {}
        validated_topics: dict[str, dict[str, Any]] = {}
        for topic_key, value in topics.items():
            if not isinstance(value, Mapping):
                raise ValueError(f"topic {topic_key!r} must be an object")
            topic = dict(value)
            if topic.get("topic_id") != topic_key:
                raise ValueError(f"topic id mismatch for {topic_key!r}")
            if not isinstance(topic.get("content_revision"), str) or not topic["content_revision"]:
                raise ValueError(f"topic {topic_key!r} has no content_revision")
            aliases = topic.get("aliases")
            if not isinstance(aliases, Mapping):
                raise ValueError(f"topic {topic_key!r} has invalid aliases")
            for locale in SUPPORTED_EDUCATION_LOCALES:
                values = aliases.get(locale)
                if not isinstance(values, list) or not values or not all(isinstance(item, str) and item.strip() for item in values):
                    raise ValueError(f"topic {topic_key!r} has invalid {locale} aliases")
                for alias in values:
                    normalized = _normalize(alias)
                    alias_key = (locale, normalized)
                    previous = seen_aliases.get(alias_key)
                    if previous is not None and previous != topic_key:
                        raise ValueError(f"duplicate {locale} alias {alias!r}: {previous}, {topic_key}")
                    seen_aliases[alias_key] = topic_key
            labels = topic.get("label")
            if not isinstance(labels, Mapping) or any(
                not isinstance(labels.get(locale), str) or not labels[locale].strip()
                for locale in SUPPORTED_EDUCATION_LOCALES
            ):
                raise ValueError(f"topic {topic_key!r} has incomplete label")
            for field in _CONTENT_FIELDS:
                localized = topic.get(field)
                if not isinstance(localized, Mapping):
                    raise ValueError(f"topic {topic_key!r} has invalid {field}")
                if any(not isinstance(localized.get(locale), str) or not localized[locale].strip() for locale in SUPPORTED_EDUCATION_LOCALES):
                    raise ValueError(f"topic {topic_key!r} has incomplete {field}")
            validated_topics[str(topic_key)] = topic
        data["topics"] = validated_topics
        return data

    @property
    def schema_version(self) -> str:
        return str(self._raw["schema_version"])

    @property
    def content_version(self) -> str:
        return str(self._raw["content_version"])

    @property
    def topics(self) -> Mapping[str, Mapping[str, Any]]:
        return self._raw["topics"]

    def as_dict(self) -> dict[str, Any]:
        return self._raw

    def match(self, text: str, locale: str | None = None) -> tuple[str, ...]:
        normalized_text = _normalize(text)
        preferred = _select_locale(locale)
        locale_order = (preferred, *(item for item in SUPPORTED_EDUCATION_LOCALES if item != preferred))
        matches: list[tuple[int, int, str]] = []
        for topic_id, topic in self.topics.items():
            best = 0
            first_position = len(normalized_text) + 1
            for candidate_locale in locale_order:
                for raw_alias in topic["aliases"][candidate_locale]:
                    alias = _normalize(raw_alias)
                    if _contains_alias(normalized_text, alias):
                        best = max(best, len(alias))
                        first_position = min(first_position, normalized_text.find(alias))
            if best:
                matches.append((first_position, -best, topic_id))
        matches.sort()
        return tuple(topic_id for _position, _length, topic_id in matches[:2])

    def ticker_tokens(self, topic_ids: tuple[str, ...]) -> frozenset[str]:
        """Return acronym-shaped alias components for context-aware routing.

        This keeps the registry as the source of truth: adding a topic such as
        PEG must not require another executor stop-word edit.
        """

        tokens: set[str] = set()
        for topic_id in topic_ids:
            topic = self.topics.get(topic_id)
            if not topic:
                continue
            for aliases in topic["aliases"].values():
                for alias in aliases:
                    compact = alias.strip()
                    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,4}", compact):
                        tokens.add(compact.upper())
                    elif not any(char.isspace() for char in compact) and any(
                        separator in compact for separator in ("/", "-")
                    ):
                        tokens.update(
                            part.upper()
                            for part in re.split(r"[/\-]", compact)
                            if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,4}", part)
                        )
        return frozenset(tokens)


@dataclass(frozen=True)
class EducationResolution:
    state: str
    topic_ids: tuple[str, ...]
    sections: tuple[str, ...]
    comparison: bool
    locale: str
    text: str
    degradation: str | None = None


_DEFINITION_MARKERS = ("là gì", "định nghĩa", "khái niệm", "what is", "definition", "什么是", "什麼是", "是什么", "是什麼", "是什么意思", "是什麼意思")
_FORMULA_MARKERS = ("công thức", "tính như", "how to calculate", "formula", "怎么算", "如何计算", "怎麼算", "如何計算")
_CAVEAT_MARKERS = ("luôn tốt", "luôn xấu", "hạn chế", "nhược điểm", "có chắc", "chưa chắc", "rủi ro", "caveat", "limitation", "always good", "局限", "一定好吗", "一定好嗎")
_INTERPRETATION_MARKERS = ("phản ánh", "ý nghĩa", "diễn giải", "interpret", "mean", "说明什么", "代表什么", "反映什麼", "代表什麼")
_COMPARISON_MARKERS = ("khác", "so sánh", "versus", " vs ", "compare", "区别", "差异", "差異")


def looks_like_education_request(text: str) -> bool:
    lowered = _normalize(text)
    return _has_marker(
        lowered,
        (
            *_DEFINITION_MARKERS,
            *_FORMULA_MARKERS,
            *_CAVEAT_MARKERS,
            *_INTERPRETATION_MARKERS,
            *_COMPARISON_MARKERS,
            "giải thích",
            "explain",
            "解释",
            "解釋",
        ),
    )


def has_education_explanation_request(text: str) -> bool:
    """Whether a mixed request explicitly asks for explanatory content.

    Pure structured comparisons such as ``so sánh ROE FPT và HPG`` must not
    gain an education obligation merely because they contain a glossary alias.
    """

    lowered = _normalize(text)
    return _has_marker(
        lowered,
        (
            *_DEFINITION_MARKERS,
            *_FORMULA_MARKERS,
            *_CAVEAT_MARKERS,
            *_INTERPRETATION_MARKERS,
            "giải thích",
            "explain",
            "解释",
            "解釋",
        ),
    )


class EducationResolver:
    def __init__(self, registry: EducationRegistry | None = None):
        self.registry = registry or default_education_registry()

    def resolve(self, text: str, locale: str | None = None) -> EducationResolution:
        selected_locale = _select_locale(locale)
        topic_ids = self.registry.match(text, selected_locale)
        lowered = _normalize(text)
        comparison = len(topic_ids) > 1 and _has_marker(lowered, _COMPARISON_MARKERS)
        requested: list[str] = []
        if _has_marker(lowered, _DEFINITION_MARKERS):
            requested.extend(_CONTENT_FIELDS)
        if _has_marker(lowered, _FORMULA_MARKERS):
            requested.extend(("definition", "formula"))
        if _has_marker(lowered, _INTERPRETATION_MARKERS):
            requested.extend(("definition", "interpretation", "caveats"))
        if _has_marker(lowered, _CAVEAT_MARKERS):
            requested.extend(("definition", "interpretation", "caveats"))
        if comparison:
            requested.extend(_CONTENT_FIELDS)
        sections = tuple(dict.fromkeys(requested or _CONTENT_FIELDS))
        if not topic_ids:
            return EducationResolution(
                state="out_of_scope",
                topic_ids=(),
                sections=sections,
                comparison=False,
                locale=selected_locale,
                text=self._unsupported_copy(selected_locale),
                degradation="unsupported_concept",
            )
        return EducationResolution(
            state="full",
            topic_ids=topic_ids,
            sections=sections,
            comparison=comparison,
            locale=selected_locale,
            text=self._render(topic_ids, sections, comparison, selected_locale),
        )

    def answer(self, text: str, locale: str | None = None, *, topic_ids: tuple[str, ...] | None = None) -> Answer:
        result = self.resolve(text, locale)
        if topic_ids is not None:
            selected = tuple(topic for topic in topic_ids if topic in self.registry.topics)
            if not selected:
                return Answer('insufficient', self._unsupported_copy(result.locale), 'stable_education', degradation='education_topic_unsupported')
            comparison = result.comparison and len(selected) > 1
            result = replace(result, state='full', topic_ids=selected, comparison=comparison,
                text=self._render(selected, result.sections, comparison, result.locale), degradation=None)
        return self.to_answer(result)

    def capability_mismatch_answer(self, locale: str | None = None) -> Answer:
        selected_locale = _select_locale(locale)
        text = {
            "vi": "Capability kiến thức nền chỉ nhận câu hỏi định nghĩa, công thức, cách diễn giải hoặc so sánh khái niệm; yêu cầu dữ liệu theo mã cần dùng capability structured.",
            "en": "The education capability accepts definitions, formulas, interpretation or concept comparisons; issuer-specific data must use a structured capability.",
            "zh-CN": "知识教育功能仅处理定义、公式、解读或概念比较；证券代码相关数据应使用结构化数据功能。",
            "zh-TW": "知識教育功能僅處理定義、公式、解讀或概念比較；股票代碼相關資料應使用結構化資料功能。",
        }[selected_locale]
        return Answer(
            state="out_of_scope",
            capability_id="stable_education",
            text=text,
            degradation="capability_mismatch",
        )

    def to_answer(self, result: EducationResolution) -> Answer:
        evidence = tuple(
            EvidenceReceipt(
                evidence_id=f"education:{topic_id}:{self.registry.content_version}",
                source_type="curated_education",
                source_ref=EDUCATION_AUTHORITY,
                claim_scope=topic_id,
                metadata={
                    "schema_version": self.registry.schema_version,
                    "content_version": self.registry.content_version,
                    "content_revision": self.registry.topics[topic_id]["content_revision"],
                    "review_status": self.registry.as_dict()["review_status"],
                    "display_source": False,
                },
            )
            for topic_id in result.topic_ids
        )
        claims = tuple(
            {
                "topic_id": topic_id,
                "registry_version": self.registry.content_version,
                "content_revision": self.registry.topics[topic_id]["content_revision"],
                "output_type": "education",
            }
            for topic_id in result.topic_ids
        )
        return Answer(
            state=result.state,
            capability_id="stable_education",
            text=result.text,
            claims=claims,
            evidence=evidence,
            degradation=result.degradation,
        )

    def _render(self, topic_ids: tuple[str, ...], sections: tuple[str, ...], comparison: bool, locale: str) -> str:
        headings = {
            "vi": {"definition": "Định nghĩa", "formula": "Công thức", "interpretation": "Cách đọc", "caveats": "Lưu ý", "compare": "So sánh"},
            "en": {"definition": "Definition", "formula": "Formula", "interpretation": "Interpretation", "caveats": "Caveats", "compare": "Comparison"},
            "zh-CN": {"definition": "定义", "formula": "公式", "interpretation": "解读", "caveats": "注意", "compare": "比较"},
            "zh-TW": {"definition": "定義", "formula": "公式", "interpretation": "解讀", "caveats": "注意", "compare": "比較"},
        }[locale]
        blocks: list[str] = []
        for topic_id in topic_ids:
            topic = self.registry.topics[topic_id]
            lines = [str(topic["label"][locale])]
            for section in sections:
                lines.append(f"- {headings[section]}: {topic[section][locale]}")
            blocks.append("\n".join(lines))
        if comparison:
            labels = [str(self.registry.topics[item]["label"][locale]) for item in topic_ids]
            connector = {
                "vi": f"{labels[0]} và {labels[1]} đo hai khía cạnh khác nhau; chỉ nên so sánh sau khi thống nhất mục tiêu, ngành và kỳ dữ liệu.",
                "en": f"{labels[0]} and {labels[1]} measure different dimensions; compare them only with a consistent objective, industry and period.",
                "zh-CN": f"{labels[0]}与{labels[1]}衡量不同维度；比较前应统一目标、行业和数据期间。",
                "zh-TW": f"{labels[0]}與{labels[1]}衡量不同面向；比較前應統一目標、產業與資料期間。",
            }[locale]
            blocks.append(f"{headings['compare']}: {connector}")
        return "\n\n".join(blocks)

    @staticmethod
    def _unsupported_copy(locale: str) -> str:
        return {
            "vi": "Khái niệm này chưa có trong bộ kiến thức nội bộ hiện tại. Hãy nêu rõ thuật ngữ khác hoặc chọn một chủ đề được hỗ trợ; hệ thống không tự suy đoán câu trả lời.",
            "en": "This concept is not in the current internal knowledge set. Please clarify the term or choose a supported topic; the system will not invent an answer.",
            "zh-CN": "该概念尚未纳入当前内部知识库。请明确术语或选择受支持主题；系统不会编造答案。",
            "zh-TW": "此概念尚未納入目前內部知識庫。請明確術語或選擇支援的主題；系統不會編造答案。",
        }[locale]


@lru_cache(maxsize=1)
def default_education_registry() -> EducationRegistry:
    return EducationRegistry()


@lru_cache(maxsize=1)
def default_education_resolver() -> EducationResolver:
    return EducationResolver(default_education_registry())


def resolve_education(text: str, locale: str | None = None) -> EducationResolution:
    return default_education_resolver().resolve(text, locale)


CURATED_EDUCATION_REGISTRY = default_education_registry().as_dict()
