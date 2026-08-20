"""Dataset-level authority declarations for structured Chat sources.

Source tables do not need synthetic nullable columns to express guarantees they
cannot make.  The serving layer instead publishes an explicit, versioned policy
and fails closed when a request requires unavailable document provenance.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DataAuthorityPolicy:
    policy_id: str
    source_ref: str
    numeric_authority: bool
    period_authority: bool
    consolidation_scope: str
    audit_status: str
    publication_date: str
    revision_history: str
    point_in_time_level: str

    def evidence_metadata(self) -> dict[str, object]:
        return {"data_authority": asdict(self)}


CLAW_FINANCIAL_PERIOD_ONLY = DataAuthorityPolicy(
    policy_id="claw_financial_period_only.v1",
    source_ref="clawdata.financial_facts",
    numeric_authority=True,
    period_authority=True,
    consolidation_scope="unknown",
    audit_status="unknown",
    publication_date="unavailable",
    revision_history="unavailable",
    point_in_time_level="period_only",
)


FINANCIAL_AUTHORITY_DISCLOSURE_VI = (
    "Phạm vi dữ liệu: số và kỳ theo structured dataset CLAW; dataset hiện chưa "
    "xác nhận hợp nhất/riêng lẻ, trạng thái kiểm toán, ngày công bố hoặc lịch sử điều chỉnh."
)
