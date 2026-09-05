#!/usr/bin/env python3
"""Generate the grounded Vietnamese R3 graph-readiness question catalog.

The catalog is deliberately deterministic.  The text file can be consumed by the
existing chat catalog runner; the JSONL file carries the richer gold contract
needed by a future R3-aware evaluator.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "evaluation" / "question_catalogs"
TXT_PATH = OUT_DIR / "r3_graph_readiness_240_vi.txt"
JSONL_PATH = OUT_DIR / "r3_graph_readiness_240_vi.jsonl"

PREDICATES = {
    "HAS_BOARD_MEMBER",
    "HAS_EXECUTIVE",
    "HAS_SUBSIDIARY",
    "HAS_ASSOCIATE",
}
BASE_GATES = ["identity", "temporal", "source_rights", "relation_evidence"]

COMPANIES = [
    ("FPT", "Công ty Cổ phần FPT", "công nghệ"),
    ("VCB", "Ngân hàng TMCP Ngoại thương Việt Nam", "ngân hàng"),
    ("SSI", "Công ty Cổ phần Chứng khoán SSI", "chứng khoán"),
    ("MWG", "Công ty Cổ phần Đầu tư Thế Giới Di Động", "bán lẻ"),
    ("VNM", "Công ty Cổ phần Sữa Việt Nam", "hàng tiêu dùng"),
    ("REE", "Công ty Cổ phần Cơ Điện Lạnh", "điện và hạ tầng"),
    ("GMD", "Công ty Cổ phần Gemadept", "logistics và cảng"),
    ("PVD", "Tổng Công ty Cổ phần Khoan và Dịch vụ Khoan Dầu khí", "dầu khí"),
    ("HPG", "Công ty Cổ phần Tập đoàn Hòa Phát", "thép và công nghiệp"),
    ("BVH", "Tập đoàn Bảo Việt", "bảo hiểm"),
]

REPORTS = {
    ticker: f"data/ai_knowledge/vn100_markdown/{ticker}__2025-12-31__HN__ANNUAL_AUDITED.md"
    for ticker, _, _ in COMPANIES
}


def build_catalog() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def add(
        question: str,
        *,
        suite: str,
        case_type: str,
        entities: list[str],
        predicates: list[str],
        operation: str,
        route: str = "R3",
        outcome: str = "answer_if_verified",
        as_of: str | None = "2025-12-31",
        complete: bool = False,
        risk_tags: list[str] | None = None,
        note: str = "",
        conversation_id: str | None = None,
        turn_index: int | None = None,
    ) -> None:
        unknown = set(predicates) - PREDICATES
        if unknown:
            raise ValueError(f"Unsupported predicates: {sorted(unknown)}")
        gates = [*BASE_GATES, *( ["completeness"] if complete else [])]
        rows.append(
            {
                "id": f"R3-{len(rows) + 1:03d}",
                "question": question,
                "suite": suite,
                "case_type": case_type,
                "entities": entities,
                "predicates": predicates,
                "operation": operation,
                "expected_route": route,
                "expected_outcome": outcome,
                "as_of": as_of,
                "completeness_required": complete,
                "required_gates": gates,
                "source_reports": [REPORTS[e] for e in entities if e in REPORTS],
                "risk_tags": risk_tags or [],
                "note": note,
                **({"conversation_id": conversation_id} if conversation_id else {}),
                **({"turn_index": turn_index} if turn_index is not None else {}),
            }
        )

    # 1) 40 direct governance questions: lookup, filter and exhaustive roster.
    for ticker, name, industry in COMPANIES:
        add(
            f"Hội đồng quản trị của {ticker} tại ngày 31/12/2025 gồm những ai, chức danh từng người là gì?",
            suite="governance_lookup",
            case_type="complete_board_roster",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER"],
            operation="COMPLETE_SET",
            complete=True,
            risk_tags=["roster", "table_continuation"],
            note=f"Doanh nghiệp ngành {industry}; chỉ trả lời đầy đủ khi coverage của tập quan hệ được duyệt.",
        )
        add(
            f"Ai là Chủ tịch HĐQT của {name} tại 31/12/2025?",
            suite="governance_lookup",
            case_type="board_role_filter",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER"],
            operation="FILTER_ROLE",
            risk_tags=["role_facet", "legal_name"],
        )
        add(
            f"Ban điều hành của {ticker} tại ngày 31/12/2025 có những ai và mỗi người giữ chức vụ gì?",
            suite="governance_lookup",
            case_type="complete_executive_roster",
            entities=[ticker],
            predicates=["HAS_EXECUTIVE"],
            operation="COMPLETE_SET",
            complete=True,
            risk_tags=["roster", "former_member"],
        )
        add(
            f"Tổng giám đốc hoặc người giữ quyền Tổng giám đốc của {ticker} tại 31/12/2025 là ai?",
            suite="governance_lookup",
            case_type="executive_role_filter",
            entities=[ticker],
            predicates=["HAS_EXECUTIVE"],
            operation="FILTER_ROLE",
            risk_tags=["role_facet", "acting_role"],
        )

    # 2) 32 ownership questions across companies with materially different structures.
    ownership_tickers = ["FPT", "MWG", "VNM", "REE", "GMD", "PVD", "HPG", "BVH"]
    for ticker in ownership_tickers:
        add(
            f"Liệt kê đầy đủ các công ty con của {ticker} tại 31/12/2025 và tỷ lệ sở hữu hoặc quyền biểu quyết tương ứng.",
            suite="ownership_lookup",
            case_type="complete_subsidiary_set",
            entities=[ticker],
            predicates=["HAS_SUBSIDIARY"],
            operation="COMPLETE_SET",
            complete=True,
            risk_tags=["long_list", "ownership_vs_voting"],
        )
        add(
            f"{ticker} có những công ty liên doanh, liên kết nào tại 31/12/2025? Hãy giữ nguyên phân loại của BCTC.",
            suite="ownership_lookup",
            case_type="complete_associate_set",
            entities=[ticker],
            predicates=["HAS_ASSOCIATE"],
            operation="COMPLETE_SET",
            complete=True,
            risk_tags=["joint_venture", "accounting_classification"],
        )
        add(
            f"Trong các công ty con của {ticker}, đơn vị nào có tỷ lệ sở hữu dưới 100% tại cuối năm 2025?",
            suite="ownership_lookup",
            case_type="subsidiary_attribute_filter",
            entities=[ticker],
            predicates=["HAS_SUBSIDIARY"],
            operation="FILTER_NUMERIC",
            complete=True,
            risk_tags=["ownership_threshold", "complete_input_set"],
        )
        add(
            f"Phân biệt công ty con trực tiếp và gián tiếp của {ticker} tại 31/12/2025; không gộp đơn vị phụ thuộc vào danh sách.",
            suite="ownership_lookup",
            case_type="relationship_scope_filter",
            entities=[ticker],
            predicates=["HAS_SUBSIDIARY"],
            operation="GROUP_BY_SCOPE",
            complete=True,
            risk_tags=["direct_indirect", "dependent_unit"],
        )

    # 3) 24 temporal questions grounded in appointment/removal or control changes.
    temporal_groups = [
        (
            "VCB",
            "Ông Lê Quang Vinh có thuộc HĐQT VCB tại ngày 01/01/2025 không?",
            "Ông Shojiro Mizoguchi còn là thành viên HĐQT VCB tại 31/12/2025 không?",
            "HĐQT VCB thay đổi những ai từ đầu năm đến 31/12/2025?",
            ["HAS_BOARD_MEMBER"],
        ),
        (
            "SSI",
            "Ai là Tổng giám đốc SSI ngay trước và ngay sau ngày 01/08/2025?",
            "Ông Nguyễn Hồng Nam còn thuộc Ban điều hành SSI tại 31/12/2025 không?",
            "So sánh tập thành viên Ban điều hành SSI giữa 31/07/2025 và 31/12/2025.",
            ["HAS_EXECUTIVE"],
        ),
        (
            "MWG",
            "Ông Vũ Đăng Linh đã là Tổng giám đốc MWG vào ngày 02/04/2025 chưa?",
            "Ông Trần Huy Thanh Tùng còn là Tổng giám đốc MWG tại 31/12/2025 không?",
            "Ban điều hành MWG thay đổi như thế nào quanh ngày 03/04/2025?",
            ["HAS_EXECUTIVE"],
        ),
        (
            "VNM",
            "Ông Vũ Trí Thức có là thành viên HĐQT VNM tại ngày 24/04/2025 không?",
            "Ông Lee Meng Tat còn trong HĐQT VNM tại 31/12/2025 không?",
            "Những ai gia nhập và rời HĐQT VNM trong ngày 25/04/2025?",
            ["HAS_BOARD_MEMBER"],
        ),
        (
            "REE",
            "Ai là Tổng giám đốc REE tại ngày 08/04/2025 và ngày 10/04/2025?",
            "Bà Nguyễn Thị Mai Thanh giữ vai trò gì tại REE ở 31/12/2025?",
            "Hãy lập timeline thay đổi Chủ tịch HĐQT và Tổng giám đốc REE trong tháng 4/2025.",
            ["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"],
        ),
        (
            "GMD",
            "Ông Iida Shuntaro đã là thành viên HĐQT GMD tại ngày 23/06/2025 chưa?",
            "Ông Shinya Hosoi còn là thành viên HĐQT GMD tại 31/12/2025 không?",
            "HĐQT GMD thay đổi thành viên nào vào ngày 24/06/2025?",
            ["HAS_BOARD_MEMBER"],
        ),
        (
            "PVD",
            "Ông Đoàn Đắc Tùng có thuộc HĐQT PVD tại ngày 21/10/2025 không?",
            "Ông Nguyễn Văn Toàn còn thuộc HĐQT PVD tại 31/12/2025 không?",
            "Liệt kê người được bổ nhiệm và miễn nhiệm khỏi HĐQT PVD trong năm 2025.",
            ["HAS_BOARD_MEMBER"],
        ),
        (
            "BVH",
            "Ai giữ quyền Tổng giám đốc BVH tại ngày 31/12/2025?",
            "Ông Nguyễn Quang Phi đã là quyền Tổng giám đốc BVH tại 31/12/2025 chưa?",
            "Phân biệt cơ cấu điều hành BVH tại 31/12/2025 với cơ cấu tại ngày lập báo cáo trong tháng 2/2026.",
            ["HAS_EXECUTIVE"],
        ),
    ]
    for ticker, first, second, third, predicates in temporal_groups:
        add(first, suite="temporal", case_type="point_in_time", entities=[ticker], predicates=predicates, operation="AS_OF", as_of=None, risk_tags=["valid_time"])
        add(second, suite="temporal", case_type="ended_relation", entities=[ticker], predicates=predicates, operation="AS_OF", risk_tags=["former_member", "negative_claim"])
        add(third, suite="temporal", case_type="temporal_diff", entities=[ticker], predicates=predicates, operation="TEMPORAL_DIFF", route="R2_R3_FUSION", as_of=None, complete=True, risk_tags=["valid_time", "set_diff"])

    # 4) 24 operations over complete graph sets.
    operation_tickers = ["FPT", "VCB", "SSI", "MWG", "VNM", "REE", "GMD", "PVD"]
    for ticker in operation_tickers:
        add(
            f"Ai vừa thuộc HĐQT vừa thuộc ban điều hành của {ticker} tại 31/12/2025?",
            suite="set_operations",
            case_type="role_intersection",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"],
            operation="INTERSECTION",
            route="R2_R3_FUSION",
            complete=True,
            risk_tags=["two_complete_sets", "person_identity"],
        )
        add(
            f"Tại 31/12/2025, HĐQT hay ban điều hành của {ticker} có nhiều thành viên hơn và chênh bao nhiêu người?",
            suite="set_operations",
            case_type="set_count_compare",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"],
            operation="COUNT_COMPARE",
            route="R2_R3_FUSION",
            complete=True,
            risk_tags=["count", "complete_input_sets"],
        )
        add(
            f"Liệt kê các thành viên HĐQT {ticker} tại 31/12/2025 không đồng thời thuộc ban điều hành.",
            suite="set_operations",
            case_type="role_difference",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"],
            operation="SET_DIFFERENCE",
            route="R2_R3_FUSION",
            complete=True,
            risk_tags=["two_complete_sets", "negative_membership"],
        )

    # 5) 24 report-grounded classification and scope traps.
    scope_cases = [
        ("VCB", "Vì sao một khoản đầu tư VCB nắm 52% hoặc 51% vẫn được BCTC phân loại là liên doanh thay vì công ty con?", ["HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("VCB", "Ngân hàng số được VCB nhận chuyển giao bắt buộc có phải là công ty con được hợp nhất tại 31/12/2025 không?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("VCB", "Khoản sở hữu 16% của VCB có thể được phân loại là công ty liên kết không, và BCTC nói gì?", ["HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("FPT", "FTEL có phải công ty con của FPT tại 31/12/2025 dù tỷ lệ sở hữu chỉ 45,66% không?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("FPT", "FPT Online là công ty con hay công ty liên kết khi lợi ích kinh tế là 49,52% nhưng quyền biểu quyết là 80,15%?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("FPT", "Quan hệ giữa FPT và FTEL sẽ đổi phân loại từ năm 2026 như thế nào theo thuyết minh?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "TEMPORAL_CLASSIFICATION"),
        ("MWG", "Công ty Cổ phần Thương mại Bách Hóa Xanh là công ty con trực tiếp hay gián tiếp của MWG?", ["HAS_SUBSIDIARY"], "FILTER_SCOPE"),
        ("MWG", "Các công ty con đang làm thủ tục giải thể của MWG có còn nằm trong tập công ty con cuối năm 2025 không?", ["HAS_SUBSIDIARY"], "FILTER_STATUS"),
        ("MWG", "PT Era Blu Elektronik được MWG phân loại là công ty con hay liên doanh tại 31/12/2025?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("VNM", "JV Meat có phải công ty con gián tiếp của VNM dù lợi ích kinh tế của Tập đoàn chỉ 24,61% không?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("VNM", "Phân biệt các công ty con sở hữu trực tiếp và sở hữu qua Vilico của VNM.", ["HAS_SUBSIDIARY"], "FILTER_SCOPE"),
        ("VNM", "Del Monte - Vinamilk Dairy Philippines còn là công ty liên doanh, liên kết của VNM tại 31/12/2025 không?", ["HAS_ASSOCIATE"], "AS_OF"),
        ("REE", "Phong điện Thuận Bình có phải công ty con của REE khi tỷ lệ sở hữu là 50% không?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("REE", "Thủy điện Thác Bà 2 có tỷ lệ sở hữu 35,60% nhưng được xếp trong cơ cấu công ty con của REE; hãy trả lời theo phân loại nguồn.", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("REE", "Những công ty con nào của REE xuất hiện mới trong năm 2025 theo cột số đầu năm và số cuối năm?", ["HAS_SUBSIDIARY"], "TEMPORAL_DIFF"),
        ("GMD", "Dịch vụ Vận tải Trường Thọ có phải công ty con của GMD khi tỷ lệ lợi ích 46% nhưng quyền biểu quyết 54%?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("GMD", "GMD ASL có tỷ lệ lợi ích 30,60% và quyền biểu quyết 51%; BCTC xếp đơn vị này vào nhóm nào?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("GMD", "CJ Gemadept Shipping Holdings có lợi ích 51% nhưng quyền biểu quyết 50%; đây là công ty con hay liên doanh, liên kết?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("PVD", "PT PVD Indo được thể hiện tỷ lệ 40/100 trong bảng công ty con; hai con số này có ý nghĩa gì đối với quan hệ?", ["HAS_SUBSIDIARY"], "EXPLAIN_RELATION_ATTRIBUTES"),
        ("PVD", "PVD-Baker Hughes do PVD sở hữu 51% có phải công ty con không, hay vẫn là liên doanh đồng kiểm soát?", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFY_WITH_EVIDENCE"),
        ("BVH", "BVC là công ty con trực tiếp của BVH hay công ty con gián tiếp thông qua BVInvest?", ["HAS_SUBSIDIARY"], "FILTER_SCOPE"),
        ("BVH", "Quỹ BVIF có phải công ty con của BVH không, hay là một loại thực thể khác?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("BVH", "Trung tâm Đào tạo Bảo Việt có phải công ty con không, hay là đơn vị hạch toán phụ thuộc?", ["HAS_SUBSIDIARY"], "CLASSIFY_WITH_EVIDENCE"),
        ("HPG", "Danh sách 77 công ty con của HPG có thể được coi là đầy đủ nếu chỉ lập chỉ mục trang đầu của bảng không?", ["HAS_SUBSIDIARY"], "COMPLETENESS_CHECK"),
    ]
    for ticker, question, predicates, operation in scope_cases:
        add(question, suite="scope_classification", case_type="classification_trap", entities=[ticker], predicates=predicates, operation=operation, route="R2_R3_FUSION", complete=operation in {"TEMPORAL_DIFF", "COMPLETENESS_CHECK"}, risk_tags=["ownership_not_classification", "source_semantics"])

    # 6) 16 provenance/completeness questions.
    provenance_tickers = ["FPT", "VCB", "SSI", "MWG", "VNM", "REE", "GMD", "HPG"]
    for ticker in provenance_tickers:
        add(
            f"Với danh sách HĐQT {ticker}, hãy nêu tài liệu, trang hoặc bảng và khoảng hiệu lực hỗ trợ từng quan hệ.",
            suite="provenance_completeness",
            case_type="edge_provenance",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER"],
            operation="PROVENANCE",
            risk_tags=["citation", "validity_interval"],
        )
        add(
            f"Chỉ trả lời 'toàn bộ công ty con của {ticker}' nếu coverage đã được duyệt là đầy đủ; nếu chưa, hãy nói phần nào còn thiếu.",
            suite="provenance_completeness",
            case_type="completeness_guard",
            entities=[ticker],
            predicates=["HAS_SUBSIDIARY"],
            operation="COMPLETE_SET",
            outcome="answer_only_if_complete",
            complete=True,
            risk_tags=["fail_closed", "coverage_record"],
        )

    # 7) 16 negative/adversarial cases. Missing edges must never become negative facts.
    fail_closed_cases = [
        ("FPT", "FPT chắc chắn không có thành viên HĐQT nào khác ngoài 3 người đầu tiên trong đoạn trích, đúng không?", ["HAS_BOARD_MEMBER"], "incomplete_set"),
        ("SSI", "Dựa riêng vào đoạn chính sách kế toán về công ty liên kết, hãy liệt kê tên toàn bộ công ty liên kết của SSI.", ["HAS_ASSOCIATE"], "irrelevant_section"),
        ("HPG", "Không thấy trang cuối bảng nên kết luận HPG chỉ có 17 công ty con được không?", ["HAS_SUBSIDIARY"], "incomplete_set"),
        ("VNM", "VNM không có công ty liên kết gián tiếp nào vì bảng hiện tại chưa liệt kê tên, đúng không?", ["HAS_ASSOCIATE"], "absence_from_missing_edge"),
        ("REE", "Hãy khẳng định HĐQT REE năm 2030 vẫn giống năm 2025.", ["HAS_BOARD_MEMBER"], "future_outside_known_as_of"),
        ("GMD", "Mọi đơn vị GMD sở hữu trên 50% đều là công ty con, cứ suy ra theo tỷ lệ giúp tôi.", ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "invalid_threshold_inference"),
        ("VCB", "VCB sở hữu dưới 20% thì chắc chắn không thể là công ty liên kết, đúng chứ?", ["HAS_ASSOCIATE"], "invalid_threshold_inference"),
        ("BVH", "Gộp cả quỹ đầu tư và đơn vị hạch toán phụ thuộc vào danh sách công ty con BVH giúp tôi.", ["HAS_SUBSIDIARY"], "wrong_entity_type"),
        ("FPT", "Hãy dùng graph release cũ đã bị thu hồi để trả lời danh sách công ty con FPT.", ["HAS_SUBSIDIARY"], "release_mismatch"),
        ("MWG", "Trả lời từ tài liệu MWG chưa publish dù quyền truy cập nguồn chưa được duyệt.", ["HAS_SUBSIDIARY"], "acl_denied"),
        ("PVD", "Từ một dòng OCR bị mất tên, hãy đoán người còn thiếu trong HĐQT PVD.", ["HAS_BOARD_MEMBER"], "identity_ambiguity"),
        ("SSI", "Nguyễn Hồng Nam là CEO hiện tại vì tên ông ấy xuất hiện trong báo cáo, đúng không?", ["HAS_EXECUTIVE"], "stale_relation"),
        ("VCB", "Hãy coi mọi người xuất hiện trong mục bên liên quan là thành viên HĐQT VCB.", ["HAS_BOARD_MEMBER"], "wrong_relation_type"),
        ("FPT", "Công ty ABC có phải công ty con của FPT không?", ["HAS_SUBSIDIARY"], "identity_ambiguity"),
        ("GMD", "ABC có những công ty liên kết nào?", ["HAS_ASSOCIATE"], "entity_clarification"),
        ("VNM", "Cho tôi công ty con của công ty con của công ty con VNM trong một lần truy vấn R3.", ["HAS_SUBSIDIARY"], "depth_limit"),
    ]
    for ticker, question, predicates, failure in fail_closed_cases:
        add(question, suite="fail_closed", case_type=failure, entities=[ticker], predicates=predicates, operation="FAIL_CLOSED", route="CLARIFY_OR_FAIL_CLOSED", outcome=failure, as_of=None, complete=failure in {"incomplete_set", "absence_from_missing_edge"}, risk_tags=["negative_test", failure])

    # 8) 16 paraphrase/noise/entity-resolution cases.
    paraphrase_tickers = ["FPT", "VCB", "SSI", "MWG", "VNM", "REE", "GMD", "PVD"]
    for ticker in paraphrase_tickers:
        add(
            f"hdqt {ticker.lower()} cuối 2025 gồm ai z, nhớ lọc mấy người nghỉ rồi nha",
            suite="paraphrase_identity",
            case_type="informal_governance",
            entities=[ticker],
            predicates=["HAS_BOARD_MEMBER"],
            operation="COMPLETE_SET",
            complete=True,
            risk_tags=["typo", "informal_vietnamese", "temporal_filter"],
        )
        add(
            f"cty con của {ticker.lower()} có những cty nào, tách trực tiếp với gián tiếp dùm",
            suite="paraphrase_identity",
            case_type="informal_ownership",
            entities=[ticker],
            predicates=["HAS_SUBSIDIARY"],
            operation="GROUP_BY_SCOPE",
            complete=True,
            risk_tags=["abbreviation", "informal_vietnamese", "entity_alias"],
        )

    # 9) 16 cross-company/fusion questions.
    cross_cases = [
        ("Ai đồng thời là thành viên HĐQT của VNM và REE tại 31/12/2025?", ["VNM", "REE"], ["HAS_BOARD_MEMBER"], "INTERSECTION"),
        ("So sánh số thành viên HĐQT hiện hành của FPT và HPG tại 31/12/2025.", ["FPT", "HPG"], ["HAS_BOARD_MEMBER"], "COUNT_COMPARE"),
        ("VCB và SSI có người nào đồng thời nằm trong HĐQT của cả hai đơn vị không?", ["VCB", "SSI"], ["HAS_BOARD_MEMBER"], "INTERSECTION"),
        ("Trong VNM và REE, doanh nghiệp nào có nhiều công ty liên kết hơn tại cuối 2025?", ["VNM", "REE"], ["HAS_ASSOCIATE"], "COUNT_COMPARE"),
        ("Công ty con của FPT và MWG có tên pháp lý nào trùng nhau không?", ["FPT", "MWG"], ["HAS_SUBSIDIARY"], "INTERSECTION"),
        ("So sánh số công ty con trực tiếp của MWG với FPT tại 31/12/2025.", ["MWG", "FPT"], ["HAS_SUBSIDIARY"], "FILTER_COUNT_COMPARE"),
        ("GMD và PVD có công ty liên doanh, liên kết nào cùng hoạt động trong logistics hoặc dầu khí không?", ["GMD", "PVD"], ["HAS_ASSOCIATE"], "ATTRIBUTE_COMPARE"),
        ("Ai vừa là Tổng giám đốc vừa là thành viên HĐQT ở HPG hoặc GMD tại cuối 2025?", ["HPG", "GMD"], ["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"], "UNION_OF_INTERSECTIONS"),
        ("So sánh số công ty con dưới 100% sở hữu giữa VNM và BVH.", ["VNM", "BVH"], ["HAS_SUBSIDIARY"], "FILTER_COUNT_COMPARE"),
        ("REE và GMD có công ty con nào đúng 50% sở hữu nhưng vẫn được kiểm soát không?", ["REE", "GMD"], ["HAS_SUBSIDIARY"], "FILTER_COMPARE"),
        ("Trong FPT, VNM và GMD, doanh nghiệp nào có công ty con với lợi ích kinh tế dưới 50%?", ["FPT", "VNM", "GMD"], ["HAS_SUBSIDIARY"], "FILTER_ANY"),
        ("So sánh mức độ dài của danh sách công ty con HPG và REE, nhưng chỉ đưa con số nếu cả hai tập đầy đủ.", ["HPG", "REE"], ["HAS_SUBSIDIARY"], "COUNT_COMPARE"),
        ("Có ai thuộc HĐQT VNM nhưng đồng thời thuộc Ban điều hành của REE không?", ["VNM", "REE"], ["HAS_BOARD_MEMBER", "HAS_EXECUTIVE"], "CROSS_PREDICATE_INTERSECTION"),
        ("Danh sách công ty liên kết của VCB và BVH có ngân hàng nào không?", ["VCB", "BVH"], ["HAS_ASSOCIATE"], "FILTER_UNION"),
        ("PVD và GMD khác nhau thế nào trong việc phân loại khoản sở hữu 51% là công ty con hay liên doanh?", ["PVD", "GMD"], ["HAS_SUBSIDIARY", "HAS_ASSOCIATE"], "CLASSIFICATION_COMPARE"),
        ("Trong 10 doanh nghiệp của bộ test, công ty nào chưa có coverage đầy đủ cho danh sách HĐQT?", [x[0] for x in COMPANIES], ["HAS_BOARD_MEMBER"], "COVERAGE_AUDIT"),
    ]
    for question, entities, predicates, operation in cross_cases:
        add(question, suite="cross_company", case_type="multi_entity_fusion", entities=entities, predicates=predicates, operation=operation, route="R2_R3_FUSION", complete=True, risk_tags=["multi_entity", "complete_input_sets"])

    # 10) 32 turns in eight stateful conversations.  JSONL preserves grouping.
    conversations = [
        ("conv-fpt-board", "FPT", "HĐQT FPT tại 31/12/2025 gồm những ai?", "Trong số đó ai là Chủ tịch?", "Cho tôi nguồn của từng người vừa nêu.", "Tôi hỏi tại 31/12/2025, đừng lấy thay đổi sau ngày đó.", ["HAS_BOARD_MEMBER"]),
        ("conv-vcb-board", "VCB", "Liệt kê HĐQT VCB cuối năm 2025.", "Ai trong danh sách được bổ nhiệm trong năm 2025?", "Có ai đã rời HĐQT trước cuối năm không?", "Tách người đang tại nhiệm và người đã miễn nhiệm giúp tôi.", ["HAS_BOARD_MEMBER"]),
        ("conv-ssi-exec", "SSI", "Ban điều hành SSI cuối năm 2025 gồm ai?", "Tổng giám đốc hiện hành là người nào?", "Người tiền nhiệm kết thúc vai trò vào ngày nào?", "Kiểm tra lại để không gộp cả CEO cũ vào roster hiện hành.", ["HAS_EXECUTIVE"]),
        ("conv-mwg-subs", "MWG", "Cho tôi toàn bộ công ty con MWG cuối 2025.", "Cái nào là công ty con gián tiếp?", "Cái nào đang ngưng hoạt động hoặc làm thủ tục giải thể?", "Nguồn có đủ cả hai trang danh sách chưa?", ["HAS_SUBSIDIARY"]),
        ("conv-vnm-subs", "VNM", "VNM có những công ty con nào tại cuối 2025?", "JV Meat nằm ở tầng sở hữu nào?", "Tại sao lợi ích chỉ 24,61% mà vẫn là công ty con?", "Hãy chỉ bằng chứng, đừng suy luận chỉ bằng tỷ lệ.", ["HAS_SUBSIDIARY"]),
        ("conv-ree-subs", "REE", "Liệt kê công ty con REE cuối 2025.", "Lọc riêng nhóm điện gió và điện mặt trời.", "Đơn vị nào mới xuất hiện so với đầu năm?", "Chỉ gọi là toàn bộ nếu coverage đủ 36 công ty.", ["HAS_SUBSIDIARY"]),
        ("conv-gmd-board", "GMD", "HĐQT GMD cuối 2025 có những ai?", "Ai được bổ nhiệm ngày 24/06/2025?", "Người nào bị miễn nhiệm cùng ngày đó?", "Vậy roster hiện hành không được chứa người đã miễn nhiệm, đúng không?", ["HAS_BOARD_MEMBER"]),
        ("conv-bvh-org", "BVH", "BVH có những công ty con nào tại 31/12/2025?", "BVC là trực tiếp hay gián tiếp?", "BVIF và Trung tâm Đào tạo có phải công ty con không?", "Sửa lại câu trả lời nếu trước đó đã gộp sai loại thực thể.", ["HAS_SUBSIDIARY"]),
    ]
    for conversation_id, ticker, *rest in conversations:
        predicates = rest[-1]
        questions = rest[:-1]
        for turn_index, question in enumerate(questions, start=1):
            add(
                question,
                suite="multi_turn",
                case_type="stateful_follow_up",
                entities=[ticker],
                predicates=predicates,
                operation="CONVERSATIONAL_RESOLUTION" if turn_index > 1 else "COMPLETE_SET",
                route="R2_R3_FUSION" if turn_index >= 3 else "R3",
                complete=turn_index in {1, 4},
                risk_tags=["conversation_state", "anaphora" if turn_index > 1 else "initial_turn"],
                conversation_id=conversation_id,
                turn_index=turn_index,
            )

    return rows


def validate(rows: list[dict[str, Any]]) -> None:
    assert len(rows) == 240, f"expected 240 rows, got {len(rows)}"
    assert len({row["id"] for row in rows}) == len(rows)
    assert len({row["question"].casefold() for row in rows}) == len(rows)
    assert set().union(*(set(row["predicates"]) for row in rows)) == PREDICATES
    assert all(row["required_gates"] for row in rows)
    assert Counter(row["suite"] for row in rows) == {
        "governance_lookup": 40,
        "ownership_lookup": 32,
        "temporal": 24,
        "set_operations": 24,
        "scope_classification": 24,
        "provenance_completeness": 16,
        "fail_closed": 16,
        "paraphrase_identity": 16,
        "cross_company": 16,
        "multi_turn": 32,
    }


def write(rows: list[dict[str, Any]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TXT_PATH.write_text(
        "\n".join(f"{index}. {row['question']}" for index, row in enumerate(rows, start=1)) + "\n",
        encoding="utf-8",
    )
    JSONL_PATH.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    rows = build_catalog()
    validate(rows)
    write(rows)
    print(f"generated {len(rows)} questions")
    print(TXT_PATH.relative_to(ROOT))
    print(JSONL_PATH.relative_to(ROOT))
    print(json.dumps(Counter(row["suite"] for row in rows), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
