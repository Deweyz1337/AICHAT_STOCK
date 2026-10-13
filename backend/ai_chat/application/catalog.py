from __future__ import annotations

from ai_chat.domain.contracts import CapabilityDescriptor


CATALOG: tuple[CapabilityDescriptor, ...] = (
    CapabilityDescriptor("stable_education", "v1", "Giải thích kiến thức nền", "enabled", "sync", "curated", "product"),
    CapabilityDescriptor("financial_fact", "v1", "Tra cứu số liệu tài chính", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("comparison", "v1", "So sánh doanh nghiệp", "enabled", "sync", "structured", "data", max_steps=4),
    CapabilityDescriptor("financial_ratio", "v1", "Tra cứu chỉ số tài chính", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("cash_flow", "v1", "Tra cứu dòng tiền", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("macro_series", "v1", "Tra cứu chuỗi vĩ mô đã công bố", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("market_snapshot", "v1", "Snapshot thị trường", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("market_technical", "v1", "Snapshot và kỹ thuật định lượng", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("screener", "v1", "Bộ lọc cổ phiếu", "enabled", "sync", "structured", "data", max_steps=2),
    CapabilityDescriptor("factor_ic", "v1", "Factor IC", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("financial_performance_summary", "v1", "Tổng hợp kết quả kinh doanh", "enabled", "sync", "structured", "data", max_steps=5),
    CapabilityDescriptor("valuation_snapshot", "v1", "Snapshot định giá", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("company_profile_comparison", "v1", "So sánh hồ sơ doanh nghiệp và ngành", "enabled", "sync", "structured", "data", max_steps=4),
    CapabilityDescriptor("corporate_action_history", "v1", "Lịch sử sự kiện doanh nghiệp", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor("factor_ranking", "v1", "Xếp hạng cổ phiếu theo factor", "enabled", "sync", "structured", "data"),
    CapabilityDescriptor(
        "document_explanation",
        "v1",
        "Giải thích tài liệu",
        "gated",
        "sync",
        "document",
        "data",
        release_train="R2",
    ),
    CapabilityDescriptor(
        "relationship_graph",
        "v1",
        "Quan hệ doanh nghiệp đã kiểm chứng",
        "gated",
        "sync",
        "graph",
        "data",
        max_steps=4,
        release_train="R3",
    ),
    CapabilityDescriptor(
        "complex_question_answer",
        "v1",
        "Trả lời câu hỏi phức tạp",
        "gated",
        "async",
        "research",
        "product",
        max_steps=8,
        max_llm_calls=1,
        release_train="R4",
    ),
    CapabilityDescriptor(
        "current_news",
        "v1",
        "Tin tức hiện tại",
        "disabled",
        "sync",
        "web",
        "data",
        release_train="R4",
    ),
    CapabilityDescriptor(
        "directional_outlook",
        "v1",
        "Triển vọng định hướng",
        "gated",
        "async",
        "research",
        "product",
        max_steps=8,
        max_llm_calls=1,
        release_train="R4",
    ),
)


def public_catalog() -> list[dict[str, object]]:
    return [
        {
            "capability_id": item.capability_id,
            "version": item.version,
            "title": item.title,
            "status": item.status,
            "execution_mode": item.execution_mode,
            "source_class": item.source_class,
            "owner": item.owner,
            "max_steps": item.max_steps,
            "max_llm_calls": item.max_llm_calls,
            "release_train": item.release_train,
        }
        for item in CATALOG
    ]


def get_capability(capability_id: str) -> CapabilityDescriptor | None:
    return next((item for item in CATALOG if item.capability_id == capability_id), None)


SKILLS: tuple[dict[str, object], ...] = (
    {
        "skill_id": "company_financial_health",
        "version": "v1",
        "title": "Sức khỏe tài chính doanh nghiệp",
        "status": "gated",
        "execution_mode": "sync",
        "allowed_capabilities": ["financial_fact", "financial_ratio", "cash_flow", "financial_performance_summary"],
        "max_steps": 3,
        "max_llm_calls": 0,
        "owner": "product",
    },
    {
        "skill_id": "vn_public_thesis_review_lite",
        "version": "v1",
        "title": "Rà soát luận điểm đầu tư công khai (lite)",
        "status": "gated",
        "execution_mode": "sync",
        "allowed_capabilities": ["financial_fact", "financial_ratio", "market_technical"],
        "max_steps": 4,
        "max_llm_calls": 1,
        "owner": "product",
    },
)


def public_skill_catalog() -> list[dict[str, object]]:
    return [dict(item) for item in SKILLS]
