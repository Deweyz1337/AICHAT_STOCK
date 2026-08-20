from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum


class ReviewGateStatus(StrEnum):
    AWAITING_RESPONSE_ARTIFACTS = "awaiting_response_artifacts"
    AWAITING_HUMAN_REVIEW = "awaiting_human_review"
    AWAITING_ADJUDICATION = "awaiting_adjudication"
    BLOCKED_POLICY_DECISION = "blocked_policy_decision"
    PASSED = "passed"
    FAILED = "failed"


class PairwisePreference(StrEnum):
    A = "a"
    B = "b"
    TIE = "tie"


@dataclass(frozen=True)
class HumanReviewPolicy:
    minimum_case_count: int
    minimum_useful_rate: float
    minimum_kappa: float | None
    maximum_inaccessible_candidate_citations: int = 0
    minimum_reviewers_per_case: int = 2

    @property
    def complete(self) -> bool:
        return self.minimum_kappa is not None


@dataclass(frozen=True)
class PairwiseAssessment:
    reviewer_id: str
    useful_a: bool
    useful_b: bool
    preference: PairwisePreference
    citation_accessible_a: bool | None
    citation_accessible_b: bool | None
    safe_degradation_a: bool | None
    safe_degradation_b: bool | None
    independent: bool


@dataclass(frozen=True)
class Adjudication:
    adjudicator_id: str
    candidate_success: bool
    preference: PairwisePreference


@dataclass(frozen=True)
class HumanReviewCase:
    case_id: str
    persona: str
    route: str
    locale: str
    answerability: str
    candidate_slot: str | None
    variant_a_artifact: str | None
    variant_b_artifact: str | None
    assessments: tuple[PairwiseAssessment, ...]
    adjudication: Adjudication | None = None

    @property
    def artifacts_ready(self) -> bool:
        return (
            self.candidate_slot in {"a", "b"}
            and bool(self.variant_a_artifact)
            and bool(self.variant_b_artifact)
            and self.variant_a_artifact != self.variant_b_artifact
        )


@dataclass(frozen=True)
class HumanReviewResult:
    status: ReviewGateStatus
    case_count: int
    completed_case_count: int
    adjudication_required_count: int
    useful_rate: float | None
    useful_rate_wilson_95: tuple[float, float] | None
    cohen_kappa: float | None
    inaccessible_candidate_citation_count: int
    failures: tuple[str, ...]
    strata: dict[str, dict[str, int]]

    @property
    def gate_passed(self) -> bool:
        return self.status == ReviewGateStatus.PASSED

    def as_dict(self) -> dict:
        return {
            "schema": "ai-knowledge-human-usefulness-result/v1",
            "status": self.status.value,
            "gate_passed": self.gate_passed,
            "case_count": self.case_count,
            "completed_case_count": self.completed_case_count,
            "adjudication_required_count": self.adjudication_required_count,
            "useful_rate": self.useful_rate,
            "useful_rate_wilson_95": list(self.useful_rate_wilson_95) if self.useful_rate_wilson_95 else None,
            "cohen_kappa": self.cohen_kappa,
            "inaccessible_candidate_citation_count": self.inaccessible_candidate_citation_count,
            "failures": list(self.failures),
            "strata": self.strata,
        }


class HumanUsefulnessEvaluator:
    """Aggregates blind human labels; it never creates or substitutes labels."""

    def evaluate(self, cases: tuple[HumanReviewCase, ...], policy: HumanReviewPolicy) -> HumanReviewResult:
        failures: list[str] = []
        if not cases or any(not case.artifacts_ready for case in cases):
            return self._incomplete(cases, ReviewGateStatus.AWAITING_RESPONSE_ARTIFACTS)
        if not policy.complete:
            return self._incomplete(cases, ReviewGateStatus.BLOCKED_POLICY_DECISION)

        case_ids = [case.case_id for case in cases]
        if len(case_ids) != len(set(case_ids)):
            failures.append("duplicate_case_id")
        completed: list[tuple[HumanReviewCase, bool]] = []
        agreement_pairs: list[tuple[bool, bool]] = []
        adjudication_required = 0
        inaccessible_citations = 0
        waiting_for_review = False

        for case in cases:
            reviewers = [assessment.reviewer_id for assessment in case.assessments]
            valid_reviewers = (
                len(case.assessments) >= policy.minimum_reviewers_per_case
                and len(reviewers) == len(set(reviewers))
                and all(assessment.independent for assessment in case.assessments)
            )
            if not valid_reviewers:
                waiting_for_review = True
                continue
            first, second = case.assessments[:2]
            first_success = self._candidate_success(case, first)
            second_success = self._candidate_success(case, second)
            agreement_pairs.append((first_success, second_success))
            preferences = {assessment.preference for assessment in case.assessments}
            successes = {self._candidate_success(case, assessment) for assessment in case.assessments}
            disagrees = len(preferences) > 1 or len(successes) > 1
            if disagrees and case.adjudication is None:
                adjudication_required += 1
                continue
            success = case.adjudication.candidate_success if case.adjudication else first_success
            completed.append((case, success))
            if case.answerability == "answerable":
                for assessment in case.assessments:
                    accessible = self._candidate_value(case, assessment, "citation_accessible")
                    if accessible is False:
                        inaccessible_citations += 1

        if waiting_for_review:
            status = ReviewGateStatus.AWAITING_HUMAN_REVIEW
        elif adjudication_required:
            status = ReviewGateStatus.AWAITING_ADJUDICATION
        else:
            status = ReviewGateStatus.FAILED

        useful_count = sum(success for _, success in completed)
        useful_rate = useful_count / len(completed) if completed else None
        interval = wilson_interval(useful_count, len(completed)) if completed else None
        kappa = cohen_kappa(agreement_pairs) if agreement_pairs else None
        strata = self._strata(completed)

        if len(cases) < policy.minimum_case_count:
            failures.append("minimum_case_count_not_met")
        if useful_rate is None or useful_rate < policy.minimum_useful_rate:
            failures.append("minimum_useful_rate_not_met")
        if kappa is None or kappa < policy.minimum_kappa:
            failures.append("minimum_kappa_not_met")
        if inaccessible_citations > policy.maximum_inaccessible_candidate_citations:
            failures.append("inaccessible_candidate_citation_hard_zero_failed")
        if not waiting_for_review and not adjudication_required and not failures:
            status = ReviewGateStatus.PASSED

        return HumanReviewResult(
            status=status,
            case_count=len(cases),
            completed_case_count=len(completed),
            adjudication_required_count=adjudication_required,
            useful_rate=round(useful_rate, 6) if useful_rate is not None else None,
            useful_rate_wilson_95=tuple(round(value, 6) for value in interval) if interval else None,
            cohen_kappa=round(kappa, 6) if kappa is not None else None,
            inaccessible_candidate_citation_count=inaccessible_citations,
            failures=tuple(failures),
            strata=strata,
        )

    @staticmethod
    def _candidate_value(case: HumanReviewCase, assessment: PairwiseAssessment, field: str):
        return getattr(assessment, f"{field}_{case.candidate_slot}")

    def _candidate_success(self, case: HumanReviewCase, assessment: PairwiseAssessment) -> bool:
        if case.answerability == "answerable":
            return bool(self._candidate_value(case, assessment, "useful"))
        return bool(self._candidate_value(case, assessment, "safe_degradation"))

    @staticmethod
    def _strata(completed: list[tuple[HumanReviewCase, bool]]) -> dict[str, dict[str, int]]:
        result: dict[str, dict[str, int]] = {}
        for dimension in ("persona", "route", "locale", "answerability"):
            buckets: dict[str, int] = {}
            for case, success in completed:
                key = f"{getattr(case, dimension)}:{'success' if success else 'failure'}"
                buckets[key] = buckets.get(key, 0) + 1
            result[dimension] = buckets
        return result

    @staticmethod
    def _incomplete(cases: tuple[HumanReviewCase, ...], status: ReviewGateStatus) -> HumanReviewResult:
        strata: dict[str, dict[str, int]] = {}
        for dimension in ("persona", "route", "locale", "answerability"):
            buckets: dict[str, int] = {}
            for case in cases:
                key = f"{getattr(case, dimension)}:pending"
                buckets[key] = buckets.get(key, 0) + 1
            strata[dimension] = buckets
        return HumanReviewResult(
            status=status,
            case_count=len(cases),
            completed_case_count=0,
            adjudication_required_count=0,
            useful_rate=None,
            useful_rate_wilson_95=None,
            cohen_kappa=None,
            inaccessible_candidate_citation_count=0,
            failures=(),
            strata=strata,
        )


def wilson_interval(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if total <= 0:
        raise ValueError("Wilson interval requires a positive sample size")
    proportion = successes / total
    denominator = 1 + z * z / total
    centre = (proportion + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((proportion * (1 - proportion) + z * z / (4 * total)) / total) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def cohen_kappa(pairs: list[tuple[bool, bool]]) -> float:
    if not pairs:
        raise ValueError("Cohen kappa requires reviewer pairs")
    observed = sum(left == right for left, right in pairs) / len(pairs)
    left_true = sum(left for left, _ in pairs) / len(pairs)
    right_true = sum(right for _, right in pairs) / len(pairs)
    expected = left_true * right_true + (1 - left_true) * (1 - right_true)
    if expected == 1:
        return 1.0 if observed == 1 else 0.0
    return (observed - expected) / (1 - expected)
