# Kết quả kiểm thử câu hỏi nhà đầu tư

Mốc thông tin: 2026-09-12. Tổng câu hỏi: 1.

Đây là chẩn đoán vận hành; chưa chấm tính đúng của số liệu. Cần đối chiếu tài liệu gốc, kỳ báo cáo, đơn vị, phạm vi hợp nhất và độ đầy đủ.

## Q001

Tiền gửi của nhà đầu tư tại SSI là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 00f03bd9-992a-4ca1-9bcb-7fbb49065ee9; thời gian: 47297 ms
- Degradation: None

- Đã xác minh — Tiền: 1.174.260.187.483 VND (2026-01-01; consolidated) [claim:17f89358ee49516f89eaf06e7de512ebb71803e4840518e02933c7db9a254bae]

```json
{
  "routing": {
    "coverage": [
      "none",
      "none",
      "unknown"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved",
      "r1_out_of_scope_document_fallback"
    ],
    "fallback_from": {
      "state": "out_of_scope",
      "degradation": "unknown_metric",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R1",
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R1",
        "reason_code": "structured_metric_unresolved",
        "obligation_id": "structured-1"
      },
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
      },
      {
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "r1_out_of_scope_document_fallback",
        "obligation_id": "fallback-document-1"
      }
    ],
    "semantic_planner": {
      "mode": "primary",
      "model": "glm-5.3-flash",
      "called": true,
      "status": "fallback_error",
      "provider": "openai_compatible",
      "error_type": "request_error"
    },
    "coverage_qualified_routes": []
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "17f89358ee49516f89eaf06e7de512ebb71803e4840518e02933c7db9a254bae:d0efb8db5d02336642be1c3f1799737767311f51c550eada505afb3794e95d44",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:658065442a15cbe754cad9418074a6e25c6849aa7baccde0790f22f3d9101d52:0ec62c179c04a9f06e7d83e3e696ed1e260da55a5070278edf2af097de1dcdf5:line:13",
      "claim_scope": "17f89358ee49516f89eaf06e7de512ebb71803e4840518e02933c7db9a254bae",
      "metadata": {
        "scope": "consolidated",
        "period": "2026-01-01",
        "ticker": "SSI",
        "cell_id": "d0efb8db5d02336642be1c3f1799737767311f51c550eada505afb3794e95d44",
        "page_end": 40,
        "position": "opening",
        "row_path": [
          "Tiền"
        ],
        "table_id": "0ec62c179c04a9f06e7d83e3e696ed1e260da55a5070278edf2af097de1dcdf5",
        "operation": "point_lookup",
        "page_start": 40,
        "column_path": [
          "Số đầu năm VND"
        ],
        "report_type": "",
        "source_line": 13,
        "table_title": "5. TIỀN VÀ CÁC KHOẢN TƯƠNG ĐƯƠNG TIỀN",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:658065442a15cbe754cad9418074a6e25c6849aa7baccde0790f22f3d9101d52:page:40:lines:11-18",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "0b9046dcbc1c68832353c0e2b94c68e2b787c1f06f418019c417d79dd8fdd8f7",
        "document_version_id": "sha256:658065442a15cbe754cad9418074a6e25c6849aa7baccde0790f22f3d9101d52",
        "verification_status": "verified"
      }
    }
  ]
}
```
