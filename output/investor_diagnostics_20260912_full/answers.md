# Kết quả kiểm thử câu hỏi nhà đầu tư

Mốc thông tin: 2026-09-12. Tổng câu hỏi: 98.

Đây là chẩn đoán vận hành; chưa chấm tính đúng của số liệu. Cần đối chiếu tài liệu gốc, kỳ báo cáo, đơn vị, phạm vi hợp nhất và độ đầy đủ.

## Q001

Tiền gửi của nhà đầu tư tại SSI là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 5dab02a3-2734-4574-b5c2-3365d1a11469; thời gian: 829 ms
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

## Q002

Khối lượng giao dịch của khách hang tại SSI trong năm 2025 là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: a30660d8-0780-4057-b965-0e65eed21ab1; thời gian: 1031 ms
- Degradation: None

- Đã xác minh — - *Khác: 974.970.900 VND (2025-12-31; consolidated) [claim:ed58bd9f9b4ae176134a831da1b5e9163b9a4a27ca8d365ffb158171ca1a67f9]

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
      "evidence_id": "ed58bd9f9b4ae176134a831da1b5e9163b9a4a27ca8d365ffb158171ca1a67f9:5e850872fe064971a3502896a6cf0eb2cc05c53a0e83db69f1c398954a2a3a34",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:0273f083722fa27c0c1cafcb886dbdf323f9bd0a9e50a293f4c2941808394dcb:cffd27f65b157d41f89b6415fa0fc8f1a361a31b22bce111c90792c275cc9639:line:24",
      "claim_scope": "ed58bd9f9b4ae176134a831da1b5e9163b9a4a27ca8d365ffb158171ca1a67f9",
      "metadata": {
        "scope": "consolidated",
        "period": "2025-12-31",
        "ticker": "SSI",
        "cell_id": "5e850872fe064971a3502896a6cf0eb2cc05c53a0e83db69f1c398954a2a3a34",
        "page_end": 54,
        "position": "closing",
        "row_path": [
          "- *Khác"
        ],
        "table_id": "cffd27f65b157d41f89b6415fa0fc8f1a361a31b22bce111c90792c275cc9639",
        "operation": "point_lookup",
        "page_start": 54,
        "column_path": [
          "Số cuối năm"
        ],
        "report_type": "",
        "source_line": 24,
        "table_title": "10. TÀI SẢN NGẮN HẠN KHÁC",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:0273f083722fa27c0c1cafcb886dbdf323f9bd0a9e50a293f4c2941808394dcb:page:54:lines:13-25",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "ba312a03a9eba694c4130f028bac4779e89a36fb02eb43fffaa88efdf0e8ff4f",
        "document_version_id": "sha256:0273f083722fa27c0c1cafcb886dbdf323f9bd0a9e50a293f4c2941808394dcb",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q003

Hiện tại các công ty chứng khoán nào đang nắm giữ VIC trong hoạt động tự doanh? Tỷ lệ là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 6c829cbd-232e-41f4-8609-1a11990106ed; thời gian: 875 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q004

Công ty chứng khoán nào có doanh thu từ hoạt động cho vay margin lớn nhất trong quý 1 năm 2026?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 2cb3cfd1-658b-4a3b-bb34-cb9fb62abe9b; thời gian: 344 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q005

Hoạt động tự doanh của VIX đang nắm giữ cổ phiếu nào trong quý 1 năm 2026? Giá trị nắm giữ là bao nhiêu? Đang lời hay lỗ?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 98ae60d3-e931-48fa-a42c-f01fd3b00608; thời gian: 734 ms
- Degradation: None

- Đã xác minh — - Cổ phiếu: 2.349.741.723.200 VND (2026-03-31; separate) [claim:5c56b5f65c2e8a7a6e279223b95d8187b688c8b4df206473c4dc30a991623ef1]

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
      "evidence_id": "5c56b5f65c2e8a7a6e279223b95d8187b688c8b4df206473c4dc30a991623ef1:39d420075b202a5968e43a5549198d9d8e51e83ca81c23da35382c3d3991f67f",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:0fe227276104b00913d634d440a4b82f1afb838ff93ff25dc3cdd5cc694eb5c9:395a581ee8b81492b3ca80aadb8c41e30bc94e642566512b443d40bce4a6fdfa:line:16",
      "claim_scope": "5c56b5f65c2e8a7a6e279223b95d8187b688c8b4df206473c4dc30a991623ef1",
      "metadata": {
        "scope": "separate",
        "period": "2026-03-31",
        "ticker": "VIX",
        "cell_id": "39d420075b202a5968e43a5549198d9d8e51e83ca81c23da35382c3d3991f67f",
        "page_end": 32,
        "position": "",
        "row_path": [
          "- Cổ phiếu"
        ],
        "table_id": "395a581ee8b81492b3ca80aadb8c41e30bc94e642566512b443d40bce4a6fdfa",
        "operation": "point_lookup",
        "page_start": 32,
        "column_path": [
          "Giá trị khối lượng giao dịch thực hiện trong kỳ <br> VND"
        ],
        "report_type": "",
        "source_line": 16,
        "table_title": "6. GIÁ TRỊ, KHỐI LƯỢNG GIAO DỊCH THỰC HIỆN TRONG KỲ",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:0fe227276104b00913d634d440a4b82f1afb838ff93ff25dc3cdd5cc694eb5c9:page:32:lines:13-23",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "6261647f220acf2452802c9200e1671f746bf41fd27dc11e97c5775493a571a0",
        "document_version_id": "sha256:0fe227276104b00913d634d440a4b82f1afb838ff93ff25dc3cdd5cc694eb5c9",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q006

Hiện có bao nhiêu công ty đang nắm giữ cổ phiếu TCB?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 9ec54d35-30a6-4ec6-a541-68a2ccf85d55; thời gian: 906 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q007

TCB hiện đang cho các công ty nào vay?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 8b43e92c-504d-4af6-bc1a-7614fea9742a; thời gian: 422 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q008

Tỷ lệ cho vay của TCB theo ngành nghề hiện tại là bao nhiêu % và giá trị bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 2c9a7eaa-f62e-4668-bcad-83369bf8a195; thời gian: 312 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q009

MBB hiện đang cho các công ty bất động sản nào vay vốn?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 0b41ea28-580e-458b-b650-f4e9d8384efd; thời gian: 625 ms
- Degradation: None

- Đã xác minh — Dư nợ cho vay / Cho vay chiết khấu công cụ chuyển nhượng và các giấy tờ có giá: 3.007.877.000.000 VND (2025-12-31; consolidated) [claim:63d5d4171308b316d6eb763b4f4ac800d688db18326804c957a2e5340d1c8d8d]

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
      "evidence_id": "63d5d4171308b316d6eb763b4f4ac800d688db18326804c957a2e5340d1c8d8d:0491637c646839b0d743e12f7cdfaf1a1c544eb8572d989c17de633a7af785e9",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:8057326ef9e8eb5b23cafd6adeaa21de55a128489425ab75f8663e9ec4288673:5993c350b2a7b4c2ac4c608b5d1f679f7a01e398ff140cf4d6127d4eb07b61f0:line:24",
      "claim_scope": "63d5d4171308b316d6eb763b4f4ac800d688db18326804c957a2e5340d1c8d8d",
      "metadata": {
        "scope": "consolidated",
        "period": "2025-12-31",
        "ticker": "MBB",
        "cell_id": "0491637c646839b0d743e12f7cdfaf1a1c544eb8572d989c17de633a7af785e9",
        "page_end": 31,
        "position": "opening",
        "row_path": [
          "Dư nợ cho vay",
          "Cho vay chiết khấu công cụ chuyển nhượng và các giấy tờ có giá"
        ],
        "table_id": "5993c350b2a7b4c2ac4c608b5d1f679f7a01e398ff140cf4d6127d4eb07b61f0",
        "operation": "point_lookup",
        "page_start": 31,
        "column_path": [
          "31/12/2025 <br> *Triệu đồng"
        ],
        "report_type": "",
        "source_line": 24,
        "table_title": "5. Cho vay khách hàng",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:8057326ef9e8eb5b23cafd6adeaa21de55a128489425ab75f8663e9ec4288673:page:31:lines:20-30",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "af328e93c26f8ce80d4155e755b953f9a7853c51867e3a2623a4ee2c9c9cf309",
        "document_version_id": "sha256:8057326ef9e8eb5b23cafd6adeaa21de55a128489425ab75f8663e9ec4288673",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q010

Các thành phần cấu thành nên doanh thu của VCB trong năm 2025 là gì? có giá trị bao nhiêu?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: b8d89aaf-b65b-4a91-a4b0-d53d300d65c4; thời gian: 250 ms
- Degradation: unsupported_concept

Khái niệm này chưa có trong bộ kiến thức nội bộ hiện tại. Hãy nêu rõ thuật ngữ khác hoặc chọn một chủ đề được hỗ trợ; hệ thống không tự suy đoán câu trả lời.

```json
{
  "routing": {
    "coverage": [
      "exact",
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_capability_coverage",
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_capability_coverage",
        "obligation_id": "education-1"
      },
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
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q011

Ngân hang nào hiện tại có tổng giá trị nợ xấu lớn nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 6eb01a9d-b12d-4b4e-be12-65c324b68772; thời gian: 265 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q012

Nợ xấu nhóm 2, 3,4 của ngân hang VPB hiện tại là bao nhiêu? Năm 2025 có thay đổi gì so với năm 2024 không?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: fe79bce2-1f7a-4de7-88d5-e172bbb8300a; thời gian: 266 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q013

NVL đang vay ngân hang nào nhiều nhất?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 1203cd4d-efce-4c4d-965f-c5a4213e055f; thời gian: 485 ms
- Degradation: semantic_validation_partial

Chưa thể xác nhận đây là câu trả lời đầy đủ vì còn thiếu một hoặc nhiều thành phần bắt buộc.
Dữ liệu structured gần nhất của NVL:
- Vay ngắn hạn: 6.050,9 tỷ VND (FY 2024)
Lưu ý: một hoặc nhiều chỉ tiêu được lấy từ kỳ gần nhất không vượt quá kỳ yêu cầu; không coi đây là dữ liệu của kỳ chưa công bố.
Phạm vi dữ liệu: R1 local được chiếu từ ô số của BCTC R2 đã publish và qua các cổng kiểm chứng; mỗi số giữ liên kết đến document, chunk, cell và phạm vi hợp nhất/riêng lẻ.

```json
{
  "routing": {
    "coverage": [
      "exact"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_covered"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [
      "R1"
    ],
    "attempted_routes": [
      "R1"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_metric_covered",
        "obligation_id": "structured-1"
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "missing_facets"
      ],
      "operation": "lookup",
      "missing_facets": [
        "short_term_bank_borrowings"
      ],
      "matched_metrics": [
        "short_term_borrowings"
      ],
      "missing_metrics": [],
      "required_facets": [
        "short_term_bank_borrowings"
      ],
      "missing_concepts": [],
      "required_metrics": [
        "short_term_borrowings"
      ],
      "required_concepts": [],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "structured:NVL:short_term_borrowings:2024:FY:1b4142c3b239128a7562b6b3",
      "source_type": "structured_financial",
      "source_ref": "urn:sha256:456116af13c79fd385289d136311b178f7fbade0b8ffc0fccd9e207738bf385c",
      "claim_scope": "NVL short_term_borrowings FY 2024",
      "metadata": {
        "unit": "VND",
        "year": 2024,
        "period": "FY",
        "ticker": "NVL",
        "cell_id": "1b4142c3b239128a7562b6b31eede257d7faff3a19d224145b61699cd384ddf4",
        "formula": null,
        "chunk_id": "c9a522fd3ec77f63a85059124ffbab0237e4329b05b60d9532b9bd129be20fc0",
        "operands": null,
        "page_end": 13,
        "claim_type": "direct",
        "field_code": "short_term_borrowings",
        "page_start": 13,
        "report_type": "annual_audited_financial_statement",
        "consolidated": true,
        "data_authority": {
          "policy_id": "local_r1_published_r2_projection.v1",
          "source_ref": "ai_chat_local_structured_financial_facts",
          "audit_status": "inherited_from_published_r2_acceptance",
          "period_authority": true,
          "publication_date": "available_in_document_version",
          "revision_history": "immutable_source_version",
          "numeric_authority": true,
          "consolidation_scope": "explicit_per_source_document",
          "point_in_time_level": "document_and_cell_provenance"
        },
        "source_locator": "sha256:1391d66439845e10e106847bc3eb0635dcc31e2ca539c944862c6902c2dcaf2b:page:13:lines:11-31",
        "statement_type": "balance_sheet",
        "source_authority": "published_r2_typed_cell_projection",
        "projection_version": "local-r1-projection/v1",
        "document_version_id": "sha256:1391d66439845e10e106847bc3eb0635dcc31e2ca539c944862c6902c2dcaf2b"
      }
    }
  ]
}
```

## Q014

NVL ĐANG CÓ Những tài sản hoặc dự án nào đang được thế chấp? Chúng bảo đảm cho khoản vay của chính doanh nghiệp, công ty con hay bên thứ ba?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 88756783-8543-486d-9c0f-22197a129824; thời gian: 688 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q015

Khoản phải thu lớn nhất của VIC hiện tại là công ty nào?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 19215592-ca89-4eff-9cbc-90f679f6b928; thời gian: 313 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q016

VIC có Khoản phải thu nào tăng nhanh hơn doanh thu, và thay đổi đó được giải thích thế nào?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: e284a168-0892-4a8a-b76d-3b0e0d5f088c; thời gian: 360 ms
- Degradation: unsupported_concept

Khái niệm này chưa có trong bộ kiến thức nội bộ hiện tại. Hãy nêu rõ thuật ngữ khác hoặc chọn một chủ đề được hỗ trợ; hệ thống không tự suy đoán câu trả lời.

```json
{
  "routing": {
    "coverage": [
      "exact"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_covered"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_metric_covered",
        "obligation_id": "structured-1"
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
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q017

VIC và những bên đang nợ tiền có đồng thời nhận cho vay, tạm ứng hoặc bảo lãnh từ doanh nghiệp không?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: ee6a3837-b0cb-408b-9be9-7d9c49e295ea; thời gian: 641 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2025-12-31: | Cổ đông lớn của công ty con 1 (ii) | Cổ đông lớn của công ty con | Chi trả cổ tức | 987.000 | - |
| Cổ đông lớn của công ty con 2 | Cổ đông lớn của công ty con | Chi trả cổ tức | 1.274.521 | - |
| Công ty V-G | Công ty liên doanh | Mua hàng hóa | 4.158.982 | - |
| | | Doanh thu từ hợp đồng xây dựng | - | 213.639 |
| Cổ đông lớn của công ty con 3 | Cổ đông lớn của công ty con | Đi vay | 197.000 | - |
| | | Lãi đi vay | 101.637 | 111.369 |
| Công ty TNHH Đầu tư và Phát triển SDI | Công ty liên kết đến ngày 4 tháng 9 năm 2024 | Lãi chia sẻ lợi nhuận hợp đồng hợp tác đầu tư và kinh doanh | - | 247.730 |
| Cá nhân 1 | Thành viên mật thiết trong gia đình của cá nhân quản lý Tập đoàn | Nhận chuyển nhượng cổ phần trong công ty con | - | 475.430 |
| Cá nhân 2 | Thành viên mật thiết trong gia đình của cá nhân quản lý Tập đoàn | Nhận chuyển nhượng cổ phần trong công ty con | - | 85.458 |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 3,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "ownership_shareholders",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "ownership_shareholders"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:ownership_shareholders:e425eb9e7ff309bbfda7f0b79baacedc7be5d3f08a7e44581658d70807c46f7a",
      "source_type": "document_chunk",
      "source_ref": "e425eb9e7ff309bbfda7f0b79baacedc7be5d3f08a7e44581658d70807c46f7a",
      "claim_scope": "ownership_shareholders",
      "metadata": {
        "quote": "| Cổ đông lớn của công ty con 1 (ii) | Cổ đông lớn của công ty con | Chi trả cổ tức | 987.000 | - |\n| Cổ đông lớn của công ty con 2 | Cổ đông lớn của công ty con | Chi trả cổ tức | 1.274.521 | - |\n| Công ty V-G | Công ty liên doanh | Mua hàng hóa | 4.158.982 | - |\n| | | Doanh thu từ hợp đồng xây dựng | - | 213.639 |\n| Cổ đông lớn của công ty con 3 | Cổ đông lớn của công ty con | Đi vay | 197.000 | - |\n| | | Lãi đi vay | 101.637 | 111.369 |\n| Công ty TNHH Đầu tư và Phát triển SDI | Công ty liên kết đến ngày 4 tháng 9 năm 2024 | Lãi chia sẻ lợi nhuận hợp đồng hợp tác đầu tư và kinh doanh | - | 247.730 |\n| Cá nhân 1 | Thành viên mật thiết trong gia đình của cá nhân quản lý Tập đoàn | Nhận chuyển nhượng cổ phần trong công ty con | - | 475.430 |\n| Cá nhân 2 | Thành viên mật thiết trong gia đình của cá nhân quản lý Tập đoàn | Nhận chuyển nhượng cổ phần trong công ty con | - | 85.458 |",
        "scope": "consolidated",
        "ticker": "VIC",
        "page_end": 93,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "ownership_shareholders",
        "offset_end": 1586,
        "page_start": 93,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:5ed3c75eb96aa1292f9b15a34419d658de13cc93300fcd878edaeb93bd347217",
        "report_type": "annual_audited_financial_statement",
        "source_file": "VIC_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 695,
        "section_path": "37. NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN (tiếp theo)",
        "document_version_id": "sha256:9a1f18fd93ff46c10082f059c8b7669a726b27b1881a56a24fe4952cebe81e76"
      }
    }
  ]
}
```

## Q018

VIC Trong kỳ này, phần tăng lợi nhuận đến từ mảng kinh doanh nào? Bao nhiêu được giải thích bởi thay đổi doanh thu, biên lợi nhuận, chi phí tài chính, chuyển nhượng tài sản, chuyển nhượng khoản đầu tư và hoàn nhập dự phòng?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 1
- Turn: c2d59b2b-48f2-42af-8ad3-abf6bf1b873a; thời gian: 1093 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Biên lợi nhuận
- Định nghĩa: Biên lợi nhuận cho biết phần doanh thu còn lại ở một tầng lợi nhuận cụ thể.
- Công thức: Biên lợi nhuận = lợi nhuận tương ứng / doanh thu thuần × 100%.
- Cách đọc: Nên phân biệt biên gộp, biên hoạt động và biên ròng để tìm nguồn thay đổi.
- Lưu ý: Cơ cấu sản phẩm, chu kỳ, kế toán và thu nhập bất thường có thể làm biên lợi nhuận khó so sánh.

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
      "evidence_id": "education:profit_margin:v1.0.0",
      "source_type": "curated_education",
      "source_ref": "product.curated.education.v1",
      "claim_scope": "profit_margin",
      "metadata": {
        "review_status": "pending_product_review",
        "display_source": false,
        "schema_version": "education_registry.v1",
        "content_version": "v1.0.0",
        "content_revision": "2026-08-20.1"
      }
    }
  ]
}
```

## Q019

VHM Phải thu khách hàng tăng tập trung ở những đối tác nào? Những khoản đó có quá hạn, không có tài sản bảo đảm, được gia hạn hoặc phải trích lập dự phòng không?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 33c93cc3-1b83-4069-8c35-d8b2a3a6ffad; thời gian: 281 ms
- Degradation: None

Dữ liệu structured gần nhất của VHM:
- Phải thu khách hàng: 23.488.063 VND (FY 2025)
Lưu ý: một hoặc nhiều chỉ tiêu được lấy từ kỳ gần nhất không vượt quá kỳ yêu cầu; không coi đây là dữ liệu của kỳ chưa công bố.
Phạm vi dữ liệu: R1 local được chiếu từ ô số của BCTC R2 đã publish và qua các cổng kiểm chứng; mỗi số giữ liên kết đến document, chunk, cell và phạm vi hợp nhất/riêng lẻ.

```json
{
  "routing": {
    "coverage": [
      "exact"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_covered"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [
      "R1"
    ],
    "attempted_routes": [
      "R1"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_metric_covered",
        "obligation_id": "structured-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [
        "trade_receivables"
      ],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "trade_receivables"
      ],
      "required_concepts": [],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "structured:VHM:trade_receivables:2025:FY:51af54072b7c1319847564ce",
      "source_type": "structured_financial",
      "source_ref": "urn:sha256:f2068861297d3aa4efb4be9542855b5ba58bf82e9c78a0176e4c52f71639cc62",
      "claim_scope": "VHM trade_receivables FY 2025",
      "metadata": {
        "unit": "VND",
        "year": 2025,
        "period": "FY",
        "ticker": "VHM",
        "cell_id": "51af54072b7c1319847564ce42bf6e294d3433a89d27da6c9c5f296318fb44f4",
        "formula": null,
        "chunk_id": "7f2cc984e0099c4d8f2fac1869d3e16438903b6f2fcf76e31023aac6c103dc69",
        "operands": null,
        "page_end": 14,
        "claim_type": "direct",
        "field_code": "trade_receivables",
        "page_start": 14,
        "report_type": "annual_audited_financial_statement",
        "consolidated": true,
        "data_authority": {
          "policy_id": "local_r1_published_r2_projection.v1",
          "source_ref": "ai_chat_local_structured_financial_facts",
          "audit_status": "inherited_from_published_r2_acceptance",
          "period_authority": true,
          "publication_date": "available_in_document_version",
          "revision_history": "immutable_source_version",
          "numeric_authority": true,
          "consolidation_scope": "explicit_per_source_document",
          "point_in_time_level": "document_and_cell_provenance"
        },
        "source_locator": "sha256:34401a7f83d684310b5a79f8bbefc54235d62f4d8fd670ccfe25ec6a2eee31f7:page:14:lines:11-33",
        "statement_type": "balance_sheet",
        "source_authority": "published_r2_typed_cell_projection",
        "projection_version": "local-r1-projection/v1",
        "document_version_id": "sha256:34401a7f83d684310b5a79f8bbefc54235d62f4d8fd670ccfe25ec6a2eee31f7"
      }
    }
  ]
}
```

## Q020

đối với VHM, Hãy giải thích chênh lệch giữa lợi nhuận và dòng tiền kinh doanh. Những khoản mục nào đóng góp lớn nhất: phải thu, tồn kho, phải trả, người mua trả tiền trước hay các khoản điều chỉnh không bằng tiền?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 50d49d79-9e7e-4871-afa9-c0a5771a5280; thời gian: 656 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q021

Tồn kho của HPG trong năm 2025 là bao nhiêu>? thay đổi thế nào so với năm 2024?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 153c761d-d4c1-47dc-b1f8-7adf0234902e; thời gian: 359 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q022

MSN có Những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: c5bd0745-529b-4c6c-b45e-a9d2499eb57a; thời gian: 515 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2026-03-31: | **Công ty liên kết sở hữu trực tiếp** | | | | | |
| 1 | Ngân hàng Thương mại Cổ phần Kỹ thương Việt Nam ("Techcombank") | | Ngân hàng | Thuyết minh 15(c) | - |
| **Công ty liên kết sở hữu gián tiếp** | | | | | |
| 1 | Công ty Cổ phần Thực phẩm Cholimex ("Cholimex") | (vii) | Sản xuất và kinh doanh gia vị | 32,8% | 32,8% |
| 2 | Công ty Cổ phần Việt Nam Kỹ nghệ Súc sản ("Vissan") | (viii) | Sản xuất thực phẩm và bán lẻ | 24,9% | 24,9% |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "none",
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 0.85,
    "structured": true,
    "value_rows": 0,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "document_intent": "associates",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "associates"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:associates:32fedf139fb424f9e19230290868aafc45e2f2a1a7271fe3f3ca231d800a2c2a",
      "source_type": "document_chunk",
      "source_ref": "32fedf139fb424f9e19230290868aafc45e2f2a1a7271fe3f3ca231d800a2c2a",
      "claim_scope": "associates",
      "metadata": {
        "quote": "| **Công ty liên kết sở hữu trực tiếp** | | | | | |\n| 1 | Ngân hàng Thương mại Cổ phần Kỹ thương Việt Nam (\"Techcombank\") | | Ngân hàng | Thuyết minh 15(c) | - |\n| **Công ty liên kết sở hữu gián tiếp** | | | | | |\n| 1 | Công ty Cổ phần Thực phẩm Cholimex (\"Cholimex\") | (vii) | Sản xuất và kinh doanh gia vị | 32,8% | 32,8% |\n| 2 | Công ty Cổ phần Việt Nam Kỹ nghệ Súc sản (\"Vissan\") | (viii) | Sản xuất thực phẩm và bán lẻ | 24,9% | 24,9% |",
        "scope": "consolidated",
        "ticker": "MSN",
        "page_end": 19,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "associates",
        "offset_end": 857,
        "page_start": 19,
        "period_end": "2026-03-31",
        "source_uri": "urn:sha256:0e7e5adc22780fa9559d5d21ab393244f5655cc347cbc28d5f5443303a5020d5",
        "report_type": "quarterly_financial_statement",
        "source_file": "MSN_BCTC_HN_Q1_2026.pdf",
        "audit_status": null,
        "offset_start": 416,
        "section_path": "1. ĐƠN VỊ BÁO CÁO (tiếp theo)",
        "document_version_id": "sha256:03746a7152644d4ae66ade0bc4623bb19da0e325bab5bffc12f42da991f364e5"
      }
    }
  ]
}
```

## Q023

Công ty nào hiện có tiền mặt nhiều nhất trên sàn HOSE?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 94b8778f-eecc-4671-9d05-cd8831368596; thời gian: 281 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q024

Trong giao dịch với các bên liên quan trong năm 2025, đâu là những giao dịch có thay đổi lớn cần phải để ý của BID?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 3b63e6c4-ece9-4da7-8ea1-089a8c530c33; thời gian: 516 ms
- Degradation: semantic_validation_partial

Chưa thể xác nhận đây là câu trả lời đầy đủ vì chưa thực hiện đủ phép tính, so sánh hoặc tổng hợp.
Kỳ báo cáo 2025-12-31: # 44 NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN
## 44. NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN
Đơn vị: Triệu VND
| Họ và tên | Chức vụ | Năm nay | Năm trước | Ghi chú |
|---|---|---|---|---|
| | | Triệu VND | Triệu VND | |
| THÀNH VIÊN HỘI ĐỒNG QUẢN TRỊ | | | | |
| Thù lao, thưởng | | | | |
| Ông Phan Đức Tú | Chủ tịch | 3.153 | 2.731 | |
| Ông Lê Ngọc Lâm | Ủy viên kiêm Tổng Giám đốc | 2.839 | 2.327 | |
| Ông Ngô Văn Dũng | Ủy viên | 2.443 | 1.995 | |
| Ông Yoo Je Bong | Ủy viên | 4.153 | 4.264 | |
| Ông Phạm Quang Tùng | Ủy viên | 2.504 | 2.095 | |
| Ông Trần Xuân Hoàng | Ủy viên | 2.836 | 2.393 | |
| Ông Lê Kim Hòa | Ủy viên | 2.545 | 2.180 | |
| Ông Đặng Văn Tuyên | Ủy viên | 2.149 | 1.720 | |
| Ông Quách Hùng Hiệp | Ủy viên | 2.664 | 2.301 | |
| Ông Lê Quốc Nghị | Ủy viên | 1.328 | - | Bổ nhiệm ngày 26 tháng 4 năm 2025 |
| Ông Nguyễn Văn Thạnh | Ủy viên độc lập | 600 | 600 | |
| THÀNH VIÊN BAN ĐIỀU HÀNH VÀ KẾ TOÁN TRƯỞNG | | | | |
| Lương, thưởng | | | | |
| Ông Trần Phương | Phó Tổng Giám đốc | 2.394 | 2.095 | |
| Ông Lê Trung Thành | Phó Tổng Giám đốc | 2.362 | 1.994 | Miễn nhiệm ngày 01 tháng 01 năm 2026 |
| Ông Nguyễn Thiên Hoàng | Phó Tổng Giám đốc | 2.284 | 1.954 | |
| Ông Trần Long | Phó Tổng Giám đốc | 2.089 | 1.789 | |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 0,
    "anchor_kind": "table",
    "member_rows": 15,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "operation_incomplete"
      ],
      "operation": "period_comparison",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:25480d18297863ef1c2a528d323084e5fc64738a0a247a7ff38ccc6a0e0117a3",
      "source_type": "document_chunk",
      "source_ref": "25480d18297863ef1c2a528d323084e5fc64738a0a247a7ff38ccc6a0e0117a3",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 44 NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN\n## 44. NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN\nĐơn vị: Triệu VND\n| Họ và tên | Chức vụ | Năm nay | Năm trước | Ghi chú |\n|---|---|---|---|---|\n| | | Triệu VND | Triệu VND | |\n| THÀNH VIÊN HỘI ĐỒNG QUẢN TRỊ | | | | |\n| Thù lao, thưởng | | | | |\n| Ông Phan Đức Tú | Chủ tịch | 3.153 | 2.731 | |\n| Ông Lê Ngọc Lâm | Ủy viên kiêm Tổng Giám đốc | 2.839 | 2.327 | |\n| Ông Ngô Văn Dũng | Ủy viên | 2.443 | 1.995 | |\n| Ông Yoo Je Bong | Ủy viên | 4.153 | 4.264 | |\n| Ông Phạm Quang Tùng | Ủy viên | 2.504 | 2.095 | |\n| Ông Trần Xuân Hoàng | Ủy viên | 2.836 | 2.393 | |\n| Ông Lê Kim Hòa | Ủy viên | 2.545 | 2.180 | |\n| Ông Đặng Văn Tuyên | Ủy viên | 2.149 | 1.720 | |\n| Ông Quách Hùng Hiệp | Ủy viên | 2.664 | 2.301 | |\n| Ông Lê Quốc Nghị | Ủy viên | 1.328 | - | Bổ nhiệm ngày 26 tháng 4 năm 2025 |\n| Ông Nguyễn Văn Thạnh | Ủy viên độc lập | 600 | 600 | |\n| THÀNH VIÊN BAN ĐIỀU HÀNH VÀ KẾ TOÁN TRƯỞNG | | | | |\n| Lương, thưởng | | | | |\n| Ông Trần Phương | Phó Tổng Giám đốc | 2.394 | 2.095 | |\n| Ông Lê Trung Thành | Phó Tổng Giám đốc | 2.362 | 1.994 | Miễn nhiệm ngày 01 tháng 01 năm 2026 |\n| Ông Nguyễn Thiên Hoàng | Phó Tổng Giám đốc | 2.284 | 1.954 | |\n| Ông Trần Long | Phó Tổng Giám đốc | 2.089 | 1.789 | |",
        "scope": "consolidated",
        "ticker": "BID",
        "page_end": 62,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 1251,
        "page_start": 62,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:5621833073d45ae81b12a4cba1e6e6315bf09b6e6e6d693cf80dc18c8f47cc76",
        "report_type": "annual_audited_financial_statement",
        "source_file": "BID_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN",
        "document_version_id": "sha256:99ae24f6dcebba00ffacce2f61bf8c09a283ce05d080902afdbd24321e0a9698"
      }
    }
  ]
}
```

## Q025

Tỷ lệ cho vay oối với ngành bất động sản của ngân hang nào đang lớn nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 544d5d32-dab0-4557-a4b4-55ff6f700473; thời gian: 266 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q026

CII hiện đang đầu tư vào các dự án nào? Giá trị đầu tư bao nhiêu?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 3ee0a0f0-5b39-4ee5-8f73-a75420681554; thời gian: 797 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q027

SSI hiện đang cho vay margin bao nhiêu? Tăng hay giảm bao nhiêu so với cuối năm 2025?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: db34ffac-296d-4aae-8224-4231b9a734d8; thời gian: 359 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "exact"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q028

Công ty chứng khoán nào có dư nợ margin lớn nhất tại cuối quý 2/2026? Top 5 gồm những công ty nào?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 203a8c66-67c2-4623-923f-36410fe81ab9; thời gian: 219 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q029

Công ty chứng khoán nào có tỷ lệ dư nợ margin/vốn chủ sở hữu cao nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 89a83f0e-6bd7-4b24-94e1-07774a66bf5f; thời gian: 219 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q030

Trong danh mục FVTPL của VIX, SHS, SSI và HCM, những cổ phiếu nào được nhiều công ty cùng nắm giữ nhất?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 7271d4d1-066c-47a7-82d3-136ea9bd3585; thời gian: 250 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.
R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q031

Các công ty chứng khoán nào đang nắm giữ VPB trong danh mục tự doanh? Tổng giá trị là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: f662bd22-5239-41f3-a1ff-b1b9aa66ae94; thời gian: 640 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q032

Danh mục tự doanh của VIX thay đổi thế nào từ cuối 2025 sang quý 1/2026? Cổ phiếu nào được mua thêm và cổ phiếu nào bị bán giảm?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 81214a63-c083-475f-ba88-a4cf637c28d4; thời gian: 938 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q033

Công ty chứng khoán nào có lãi từ tài sản FVTPL lớn nhất trong năm 2025?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c07ac8c1-2416-4350-8677-0a2117f0d5df; thời gian: 672 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q034

Công ty chứng khoán nào có chi phí lãi vay lớn nhất so với doanh thu môi giới?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 645919c1-45c9-462b-b6ea-24d5584d8dee; thời gian: 672 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q035

Thu nhập từ cho vay margin của SSI tăng bao nhiêu so với tăng trưởng dư nợ margin? Điều này nói gì về lợi suất cho vay bình quân?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 0290ee6b-af65-4b80-8d8e-a45344bd9620; thời gian: 422 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q036

Những cổ phiếu nào chiếm tỷ trọng lớn nhất trong danh mục tự doanh của SHS và giá trị hợp lý thay đổi ra sao?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 6dffe627-e5fa-4a1c-9bfe-09a04d333399; thời gian: 328 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.
R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q037

TCB hiện có 10 khách hàng hoặc nhóm khách hàng lớn nhất nào được trình bày trong thuyết minh tín dụng?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: c9567a08-0c70-4316-a124-bb74599b22a3; thời gian: 359 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "unknown"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q038

Ngân hàng nào có dư nợ bất động sản tuyệt đối lớn nhất, và ngân hàng nào có tỷ trọng bất động sản/tổng dư nợ cao nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 7f755ff6-0196-4a15-b81b-c0987e1d3c6d; thời gian: 250 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q039

Dư nợ cho vay bất động sản của TCB, MBB, VPB và HDB thay đổi thế nào từ 2024 đến 2025?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 7f636c3c-88d8-4ade-a757-56301442bd2f; thời gian: 235 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q040

Ngân hàng nào có nợ nhóm 2 tăng nhanh nhất trong năm 2025?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 0d1f4f6d-0db7-4edf-8d49-35bd6422d3c2; thời gian: 250 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q041

VPB có bao nhiêu nợ nhóm 2 chuyển thành nợ nhóm 3–5 trong kỳ?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 94a63353-b0d5-417a-adb1-19c65d5aca8a; thời gian: 500 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q042

Ngân hàng nào có tỷ lệ bao phủ nợ xấu thấp nhất hiện nay?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 3fd5f873-42ab-4c97-b02f-d262f33812c1; thời gian: 218 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q043

Nợ xấu của BID tăng chủ yếu ở nhóm nào và ngành nghề nào?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 92e29e13-5204-43c2-a09f-f45d16e4a991; thời gian: 484 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_ratio"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
  "evidence": []
}
```

## Q044

TCB có các khoản cho vay nào được bảo đảm bằng cổ phiếu, bất động sản, dự án hoặc quyền tài sản?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 90b480ba-ad5c-40a7-88db-ed413095cffc; thời gian: 375 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q045

Ngân hàng nào có tỷ trọng cho vay doanh nghiệp xây dựng + bất động sản lớn nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: ebd8b7d9-92db-4ca7-9ec2-a7f1db10ddd4; thời gian: 266 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q046

Thu nhập lãi thuần của MBB tăng chủ yếu do tăng dư nợ, tăng NIM hay thay đổi cấu trúc tài sản sinh lãi?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: d11e370f-44cf-4f54-b172-af170da6d46d; thời gian: 547 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q047

VCB có nguồn thu ngoài lãi nào tăng mạnh nhất trong 2025? Khoản tăng đó có tính lặp lại hay bất thường?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: a1fee738-df69-4df7-8530-77d77330d496; thời gian: 906 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q048

Ngân hàng nào có lãi dự thu/tổng thu nhập lãi cao nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 42ae4d56-f1b4-487c-af9b-2c6003429af4; thời gian: 250 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q049

Ngân hàng nào có trái phiếu doanh nghiệp lớn nhất trong danh mục đầu tư? Bao nhiêu thuộc bất động sản?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 138c08a8-c123-46ab-83cc-02d0b426c660; thời gian: 281 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q050

Các ngân hàng nào đang có khoản phải thu, cho vay hoặc đầu tư liên quan tới cùng một tập đoàn bất động sản?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: ee4c7d7c-cdad-4c67-bc7e-04ce691b3a6f; thời gian: 265 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q051

NVL hiện có những khoản vay nào đáo hạn trong 12 tháng tới? Giá trị từng khoản?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 7b0eeee6-566d-4f5a-b504-d017140758c0; thời gian: 829 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q052

Các khoản vay lớn nhất của NVL đang được bảo đảm bằng dự án nào, cổ phần công ty nào hoặc tài sản nào?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: e662870a-60ee-432a-bf4f-03b7a72f3d01; thời gian: 875 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q053

VHM hiện có bao nhiêu tiền người mua trả trước? Những dự án nào đóng góp lớn nhất?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: b498d538-77e9-46b2-a016-fbe249e325d1; thời gian: 843 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q054

Doanh thu chưa thực hiện của VHM liên quan tới những dự án nào và dự kiến ghi nhận khi nào?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: e80c0b99-27b4-4117-9c91-de072c11a9bf; thời gian: 1125 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
  "evidence": []
}
```

## Q055

VIC có khoản vay hoặc trái phiếu nào được bảo đảm bằng cổ phiếu VHM, VRE hoặc cổ phần công ty con khác không?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: a84ce54c-e716-4d05-8fe9-497ce364b0da; thời gian: 453 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q056

VIC đang bảo lãnh nghĩa vụ tài chính cho những công ty con nào? Giá trị bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 71d4f08b-6b7f-4623-b873-d65a4e9a7860; thời gian: 531 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q057

Các công ty con nào của VIC có dòng tiền âm nhưng vẫn nhận tài trợ vốn đáng kể từ tập đoàn?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 42f41459-51c5-4414-ae75-bba7ca55aef0; thời gian: 406 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q058

CII hiện có khoản đầu tư nào vào BOT, bất động sản hoặc công ty liên kết đang ghi nhận lỗ?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: cc3785a1-7203-49d1-b038-ffad274de688; thời gian: 578 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q059

Các dự án của CII có tổng vốn đầu tư bao nhiêu, vốn đã giải ngân bao nhiêu và nghĩa vụ vốn còn lại bao nhiêu?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 8922be5b-5c48-4541-aabc-3761d9da534e; thời gian: 531 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q060

Doanh nghiệp bất động sản nào trên HOSE có hàng tồn kho lớn nhất? Bao nhiêu phần trăm là bất động sản dở dang?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: e2d7de31-3d71-4f77-9089-295dffd3fd29; thời gian: 359 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q061

Doanh nghiệp nào có người mua trả tiền trước lớn nhất so với doanh thu?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 8393bce5-f090-4f21-b1b8-bb691b3e9534; thời gian: 250 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q062

Công ty bất động sản nào có phải thu liên quan tới hợp đồng hợp tác kinh doanh/BCC lớn nhất

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: f25f173c-4852-4f3e-be3d-a4f6bedb602d; thời gian: 281 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q063

Khoản phải thu lớn nhất của MSN hiện đến từ đối tác nào? Có phải bên liên quan không?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 995401dd-99bc-4d7b-a9bd-167d52c99a1d; thời gian: 437 ms
- Degradation: semantic_validation_partial

Chưa thể xác nhận đây là câu trả lời đầy đủ vì chưa thực hiện đủ phép tính, so sánh hoặc tổng hợp.
Kỳ báo cáo 2026-03-31: # 33 CÁC GIAO DỊCH CHỦ YẾU VỚI CÁC BÊN LIÊN QUAN
## 33. CÁC GIAO DỊCH CHỦ YẾU VỚI CÁC BÊN LIÊN QUAN
Đơn vị: Triệu VND
| Bên liên quan | Tính chất giao dịch | Từ 1/1/2026 đến 31/3/2026 Triệu VND | Từ 1/1/2025 đến 31/3/2025 Triệu VND |
|---|---|---|---|
| **Công ty liên kết** | | | |
| Techcombank và các công ty con của Techcombank | Khoản cho vay đã nhận | 377.138 | 313.145 |
| | Khoản cho vay đã trả | 653.161 | 718.857 |
| | Chi phí lãi vay, trái phiếu | 90.535 | 67.120 |
| | Khoản cho vay đã cấp | 1.781.000 | - |
| | Khoản cho vay đã thu hồi | 1.781.000 | - |
| | Thu nhập lãi vay | 6.043 | - |
| | Bán chứng khoán kinh doanh (môi giới chứng khoán) | 550.000 | - |
| | Chia sẻ chi phí | 5.297 | - |
| **Các bên liên quan khác** | | | |
| Ban quản lý chủ chốt | Thù lao trả cho Ban quản lý chủ chốt (*) | 27.712 | 26.323 |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 1,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "operation_incomplete"
      ],
      "operation": "ranking",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:0acf211dcca5c957452c74edc754bc48777dd27c117c5190805f5cc351a4bb1d",
      "source_type": "document_chunk",
      "source_ref": "0acf211dcca5c957452c74edc754bc48777dd27c117c5190805f5cc351a4bb1d",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 33 CÁC GIAO DỊCH CHỦ YẾU VỚI CÁC BÊN LIÊN QUAN\n## 33. CÁC GIAO DỊCH CHỦ YẾU VỚI CÁC BÊN LIÊN QUAN\nĐơn vị: Triệu VND\n| Bên liên quan | Tính chất giao dịch | Từ 1/1/2026 đến 31/3/2026 Triệu VND | Từ 1/1/2025 đến 31/3/2025 Triệu VND |\n|---|---|---|---|\n| **Công ty liên kết** | | | |\n| Techcombank và các công ty con của Techcombank | Khoản cho vay đã nhận | 377.138 | 313.145 |\n| | Khoản cho vay đã trả | 653.161 | 718.857 |\n| | Chi phí lãi vay, trái phiếu | 90.535 | 67.120 |\n| | Khoản cho vay đã cấp | 1.781.000 | - |\n| | Khoản cho vay đã thu hồi | 1.781.000 | - |\n| | Thu nhập lãi vay | 6.043 | - |\n| | Bán chứng khoán kinh doanh (môi giới chứng khoán) | 550.000 | - |\n| | Chia sẻ chi phí | 5.297 | - |\n| **Các bên liên quan khác** | | | |\n| Ban quản lý chủ chốt | Thù lao trả cho Ban quản lý chủ chốt (*) | 27.712 | 26.323 |",
        "scope": "consolidated",
        "ticker": "MSN",
        "page_end": 68,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 828,
        "page_start": 68,
        "period_end": "2026-03-31",
        "source_uri": "urn:sha256:0e7e5adc22780fa9559d5d21ab393244f5655cc347cbc28d5f5443303a5020d5",
        "report_type": "quarterly_financial_statement",
        "source_file": "MSN_BCTC_HN_Q1_2026.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "CÁC GIAO DỊCH CHỦ YẾU VỚI CÁC BÊN LIÊN QUAN",
        "document_version_id": "sha256:03746a7152644d4ae66ade0bc4623bb19da0e325bab5bffc12f42da991f364e5"
      }
    }
  ]
}
```

## Q064

Doanh nghiệp nào trên HOSE có phải thu khác/tổng tài sản cao nhất?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 5b46de2d-5ab9-47cf-8e08-1c09eff342fa; thời gian: 313 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q065

VIC có những khoản phải thu nào đồng thời xuất hiện dưới dạng cho vay, đặt cọc, tạm ứng hoặc hợp tác đầu tư với cùng đối tác?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: f4ccd608-9924-4a85-a1ed-c84cf78e69aa; thời gian: 360 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q066

Những đối tác nào vừa là khách hàng, nhà cung cấp, bên vay tiền và bên liên quan của VIC?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: c4c05969-2b7f-4d6c-8a66-ca26badf821d; thời gian: 594 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2026-03-31: # 30 NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN
## 30. NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN
Đơn vị: Triệu VND
| Bên liên quan | Mối quan hệ | Nội dung nghiệp vụ | Số tiền Triệu VND |
|---|---|---|---|
| **Phải thu ngắn hạn của khách hàng** | | | |
| Công ty GSM | Chịu sự kiểm soát chung | Phải thu từ bán hàng | 2.487.396 |
| Công ty Vincom Retail | Công ty liên kết | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 471.249 |
| Công ty Vận hành Vincom Retail | Công ty liên kết | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 266.269 |
| | | Phải thu khác | 42.936 |
| Công ty V-G | Công ty liên doanh | Phải thu từ hợp đồng xây dựng | 140.534 |
| Bên liên quan khác | Các bên liên quan khác | Phải thu khác | 177.078 |
| | | | **3.585.462** |
| **Phải thu ngắn hạn khác** | | | |
| Công ty Cổ phần Phát triển Trạm sạc V-Green | Chịu sự kiểm soát chung | Phải thu từ chi hộ | 310.535 |
| Công ty Vincom Retail | Công ty liên kết | Phải thu từ hợp đồng cho thuê tài chính | 40.794 |
| Công ty TNHH Vận hành Vincom Retail | Công ty liên kết | Phải thu lãi cọc hợp tác kinh doanh | 66.060 |
| Công ty TNHH Phát triển Công Viên Trung Tâm | Chịu sự kiểm soát chung | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 52.080 |
| | | | **469.469** |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 2,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:9069fde3c5d962f3367665b0eae6b34d64c1ee4ec274f3ec95548e794e929d1a",
      "source_type": "document_chunk",
      "source_ref": "9069fde3c5d962f3367665b0eae6b34d64c1ee4ec274f3ec95548e794e929d1a",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 30 NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN\n## 30. NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN\nĐơn vị: Triệu VND\n| Bên liên quan | Mối quan hệ | Nội dung nghiệp vụ | Số tiền Triệu VND |\n|---|---|---|---|\n| **Phải thu ngắn hạn của khách hàng** | | | |\n| Công ty GSM | Chịu sự kiểm soát chung | Phải thu từ bán hàng | 2.487.396 |\n| Công ty Vincom Retail | Công ty liên kết | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 471.249 |\n| Công ty Vận hành Vincom Retail | Công ty liên kết | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 266.269 |\n| | | Phải thu khác | 42.936 |\n| Công ty V-G | Công ty liên doanh | Phải thu từ hợp đồng xây dựng | 140.534 |\n| Bên liên quan khác | Các bên liên quan khác | Phải thu khác | 177.078 |\n| | | | **3.585.462** |\n| **Phải thu ngắn hạn khác** | | | |\n| Công ty Cổ phần Phát triển Trạm sạc V-Green | Chịu sự kiểm soát chung | Phải thu từ chi hộ | 310.535 |\n| Công ty Vincom Retail | Công ty liên kết | Phải thu từ hợp đồng cho thuê tài chính | 40.794 |\n| Công ty TNHH Vận hành Vincom Retail | Công ty liên kết | Phải thu lãi cọc hợp tác kinh doanh | 66.060 |\n| Công ty TNHH Phát triển Công Viên Trung Tâm | Chịu sự kiểm soát chung | Phải thu từ chia sẻ lợi nhuận hợp đồng hợp tác kinh doanh | 52.080 |\n| | | | **469.469** |",
        "scope": "consolidated",
        "ticker": "VIC",
        "page_end": 53,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 1264,
        "page_start": 53,
        "period_end": "2026-03-31",
        "source_uri": "urn:sha256:e373d59476bc7bf30bdfb4b98b1347d8fae0be12c4d6935ef7c725d3ff6d8d70",
        "report_type": "quarterly_financial_statement",
        "source_file": "VIC_BCTC_HN_Q1_2026.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "NGHIỆP VỤ VỚI CÁC BÊN LIÊN QUAN",
        "document_version_id": "sha256:1901f3313a6b502718535f9753d55c07263d60560c66708324df167da90d1dfa"
      }
    }
  ]
}
```

## Q067

BID có giao dịch nào với bên liên quan tăng trên 50% trong năm 2025?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: fd47c16c-7351-4e1a-8dc5-ea9606950a6a; thời gian: 438 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2025-12-31: # 44 NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN
## 44. NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN
Đơn vị: Triệu VND
| Họ và tên | Chức vụ | Năm nay | Năm trước | Ghi chú |
|---|---|---|---|---|
| | | Triệu VND | Triệu VND | |
| THÀNH VIÊN HỘI ĐỒNG QUẢN TRỊ | | | | |
| Thù lao, thưởng | | | | |
| Ông Phan Đức Tú | Chủ tịch | 3.153 | 2.731 | |
| Ông Lê Ngọc Lâm | Ủy viên kiêm Tổng Giám đốc | 2.839 | 2.327 | |
| Ông Ngô Văn Dũng | Ủy viên | 2.443 | 1.995 | |
| Ông Yoo Je Bong | Ủy viên | 4.153 | 4.264 | |
| Ông Phạm Quang Tùng | Ủy viên | 2.504 | 2.095 | |
| Ông Trần Xuân Hoàng | Ủy viên | 2.836 | 2.393 | |
| Ông Lê Kim Hòa | Ủy viên | 2.545 | 2.180 | |
| Ông Đặng Văn Tuyên | Ủy viên | 2.149 | 1.720 | |
| Ông Quách Hùng Hiệp | Ủy viên | 2.664 | 2.301 | |
| Ông Lê Quốc Nghị | Ủy viên | 1.328 | - | Bổ nhiệm ngày 26 tháng 4 năm 2025 |
| Ông Nguyễn Văn Thạnh | Ủy viên độc lập | 600 | 600 | |
| THÀNH VIÊN BAN ĐIỀU HÀNH VÀ KẾ TOÁN TRƯỞNG | | | | |
| Lương, thưởng | | | | |
| Ông Trần Phương | Phó Tổng Giám đốc | 2.394 | 2.095 | |
| Ông Lê Trung Thành | Phó Tổng Giám đốc | 2.362 | 1.994 | Miễn nhiệm ngày 01 tháng 01 năm 2026 |
| Ông Nguyễn Thiên Hoàng | Phó Tổng Giám đốc | 2.284 | 1.954 | |
| Ông Trần Long | Phó Tổng Giám đốc | 2.089 | 1.789 | |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 0,
    "anchor_kind": "table",
    "member_rows": 15,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:25480d18297863ef1c2a528d323084e5fc64738a0a247a7ff38ccc6a0e0117a3",
      "source_type": "document_chunk",
      "source_ref": "25480d18297863ef1c2a528d323084e5fc64738a0a247a7ff38ccc6a0e0117a3",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 44 NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN\n## 44. NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN\nĐơn vị: Triệu VND\n| Họ và tên | Chức vụ | Năm nay | Năm trước | Ghi chú |\n|---|---|---|---|---|\n| | | Triệu VND | Triệu VND | |\n| THÀNH VIÊN HỘI ĐỒNG QUẢN TRỊ | | | | |\n| Thù lao, thưởng | | | | |\n| Ông Phan Đức Tú | Chủ tịch | 3.153 | 2.731 | |\n| Ông Lê Ngọc Lâm | Ủy viên kiêm Tổng Giám đốc | 2.839 | 2.327 | |\n| Ông Ngô Văn Dũng | Ủy viên | 2.443 | 1.995 | |\n| Ông Yoo Je Bong | Ủy viên | 4.153 | 4.264 | |\n| Ông Phạm Quang Tùng | Ủy viên | 2.504 | 2.095 | |\n| Ông Trần Xuân Hoàng | Ủy viên | 2.836 | 2.393 | |\n| Ông Lê Kim Hòa | Ủy viên | 2.545 | 2.180 | |\n| Ông Đặng Văn Tuyên | Ủy viên | 2.149 | 1.720 | |\n| Ông Quách Hùng Hiệp | Ủy viên | 2.664 | 2.301 | |\n| Ông Lê Quốc Nghị | Ủy viên | 1.328 | - | Bổ nhiệm ngày 26 tháng 4 năm 2025 |\n| Ông Nguyễn Văn Thạnh | Ủy viên độc lập | 600 | 600 | |\n| THÀNH VIÊN BAN ĐIỀU HÀNH VÀ KẾ TOÁN TRƯỞNG | | | | |\n| Lương, thưởng | | | | |\n| Ông Trần Phương | Phó Tổng Giám đốc | 2.394 | 2.095 | |\n| Ông Lê Trung Thành | Phó Tổng Giám đốc | 2.362 | 1.994 | Miễn nhiệm ngày 01 tháng 01 năm 2026 |\n| Ông Nguyễn Thiên Hoàng | Phó Tổng Giám đốc | 2.284 | 1.954 | |\n| Ông Trần Long | Phó Tổng Giám đốc | 2.089 | 1.789 | |",
        "scope": "consolidated",
        "ticker": "BID",
        "page_end": 62,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 1251,
        "page_start": 62,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:5621833073d45ae81b12a4cba1e6e6315bf09b6e6e6d693cf80dc18c8f47cc76",
        "report_type": "annual_audited_financial_statement",
        "source_file": "BID_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "NGHIỆP VỤ VÀ SỐ DƯ VỚI CÁC BÊN LIÊN QUAN",
        "document_version_id": "sha256:99ae24f6dcebba00ffacce2f61bf8c09a283ce05d080902afdbd24321e0a9698"
      }
    }
  ]
}
```

## Q068

Công ty nào có khoản phải thu bên liên quan tăng mạnh nhất nhưng doanh thu với bên liên quan không tăng tương ứng?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 679697db-af3e-43c4-b896-3dcb2d33785f; thời gian: 281 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q069

Các khoản phải thu của VHM từ những đối tác lớn có được thế chấp hoặc bảo lãnh không?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 4daa98b5-23dc-4c48-8768-1a3614f9de39; thời gian: 485 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q070

Có khoản phải thu nào của VHM đã quá hạn nhưng chưa bị trích lập dự phòng không?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 8697f962-bc46-4a39-b10d-5cd556274cb6; thời gian: 547 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q071

Doanh nghiệp nào có phải trả cho bên liên quan lớn nhất trên HOSE?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 395e18bb-4c7e-4eef-8915-395184104959; thời gian: 312 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "unknown"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q072

Có trường hợp một bên liên quan vừa cho doanh nghiệp vay tiền vừa mua tài sản hoặc nhận chuyển nhượng dự án từ doanh nghiệp không?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 38494d2e-93fd-4830-b624-c6c369b40b5e; thời gian: 234 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q073

Lợi nhuận sau thuế của VIC năm 2025 đến bao nhiêu từ hoạt động kinh doanh cốt lõi và bao nhiêu từ các khoản bất thường?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 803505c6-5fe9-4b78-9e78-5e123255942f; thời gian: 1078 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
  "evidence": []
}
```

## Q074

Doanh nghiệp nào có lợi nhuận tăng mạnh nhưng dòng tiền kinh doanh âm trong năm 2025?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 27c98c9a-891c-4b45-89d9-da8541420e8d; thời gian: 234 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q075

VHM có bao nhiêu lợi nhuận đến từ bàn giao bất động sản, bao nhiêu từ chuyển nhượng khoản đầu tư?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 0b0b7bd7-8264-4121-ae02-bbbf5984d38c; thời gian: 672 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q076

Khoản lợi nhuận nào của MSN trong 2025 đến từ công ty liên kết thay vì công ty con?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 2f6f3748-9d76-4338-936b-3c10b12173eb; thời gian: 516 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2025-12-31: Biến động các khoản đầu tư vào các công ty liên kết trong năm như sau:

| | Techcombank Triệu VND | Cholimex Triệu VND | Vissan Triệu VND | Tổng Triệu VND |
| --- | --- | --- | --- | --- |
| Số dư đầu năm | 30.949.350 | 346.526 | 2.114.055 | 33.409.931 |
| Phần lợi nhuận phát sinh trong năm của các công ty liên kết | 4.997.100 | 82.957 | - | 5.080.057 |
| Phần chia liên quan đến các thay đổi khác trong vốn chủ sở hữu trong năm (Thuyết minh 22) | 1.231.807 | - | - | 1.231.807 |
| Cổ tức đã công bố | (1.397.773) | (13.296) | (10.090) | (1.421.159) |
| Khác | (333.403) | - | - | (333.403) |
| **Số dư cuối năm** | **35.447.081** | **416.187** | **2.103.965** | **37.967.233** |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "none",
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 0.85,
    "structured": true,
    "value_rows": 1,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "document_intent": "associates",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "associates"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:associates:d19559e509195c9fd4e059d0bfd8823157688db58d043f2af4abac93cd12f9ec",
      "source_type": "document_chunk",
      "source_ref": "d19559e509195c9fd4e059d0bfd8823157688db58d043f2af4abac93cd12f9ec",
      "claim_scope": "associates",
      "metadata": {
        "quote": "Biến động các khoản đầu tư vào các công ty liên kết trong năm như sau:\n\n| | Techcombank Triệu VND | Cholimex Triệu VND | Vissan Triệu VND | Tổng Triệu VND |\n| --- | --- | --- | --- | --- |\n| Số dư đầu năm | 30.949.350 | 346.526 | 2.114.055 | 33.409.931 |\n| Phần lợi nhuận phát sinh trong năm của các công ty liên kết | 4.997.100 | 82.957 | - | 5.080.057 |\n| Phần chia liên quan đến các thay đổi khác trong vốn chủ sở hữu trong năm (Thuyết minh 22) | 1.231.807 | - | - | 1.231.807 |\n| Cổ tức đã công bố | (1.397.773) | (13.296) | (10.090) | (1.421.159) |\n| Khác | (333.403) | - | - | (333.403) |\n| **Số dư cuối năm** | **35.447.081** | **416.187** | **2.103.965** | **37.967.233** |",
        "scope": "consolidated",
        "ticker": "MSN",
        "page_end": 57,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "associates",
        "offset_end": 1407,
        "page_start": 57,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:bbfc5bce5bebe3d278ef8620fcee206038ad60603c33e20fca092760c64c2893",
        "report_type": "annual_audited_financial_statement",
        "source_file": "MSN_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 726,
        "section_path": "12 CÁC KHOẢN ĐẦU TƯ TÀI CHÍNH (tiếp theo)",
        "document_version_id": "sha256:103e0e4441e4b5df3cce0f25007cad5b045174e1488c35c345a271466cc7e4ad"
      }
    }
  ]
}
```

## Q077

HPG có lợi nhuận tăng chủ yếu do giá bán, sản lượng, biên gộp hay giảm chi phí tài chính?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: d723facf-47fb-4bac-b79f-bdf0312c6617; thời gian: 703 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

```json
{
  "routing": {
    "coverage": [
      "exact",
      "unknown"
    ],
    "confidence": 0.5,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_covered",
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1",
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_metric_covered",
        "obligation_id": "structured-1"
      },
      {
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "r1_insufficient_document_fallback",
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
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q078

Công ty nào trên HOSE có chênh lệch lớn nhất giữa LNST và CFO?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 0c8db42f-9c0d-4da3-bac4-7a0362bb18cf; thời gian: 562 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.
R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "cash_flow"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
  "evidence": []
}
```

## Q079

Doanh nghiệp nào có CFO âm liên tục 3 năm nhưng LNST vẫn dương?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 75fd331b-7a7b-4f64-aba3-60aeb84808aa; thời gian: 218 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q080

Khoản mục vốn lưu động nào giải thích phần lớn chênh lệch giữa lợi nhuận và CFO của VHM?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 1
- Turn: 8a7ab0c8-7fc6-4513-bf2d-1116db018b33; thời gian: 860 ms
- Degradation: dash_is_ambiguous_zero_or_missing

CFO (dòng tiền từ hoạt động kinh doanh)
- Định nghĩa: CFO là dòng tiền vào/ra phát sinh từ hoạt động kinh doanh cốt lõi.
- Công thức: Theo phương pháp gián tiếp: CFO bắt đầu từ lợi nhuận, điều chỉnh khoản phi tiền mặt và biến động vốn lưu động.
- Cách đọc: CFO dương và tương xứng với lợi nhuận qua nhiều kỳ thường hỗ trợ chất lượng lợi nhuận.
- Lưu ý: Biến động vốn lưu động có thể làm CFO dao động mạnh; CFO một kỳ không đủ kết luận.

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "cash_flow"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
      "evidence_id": "education:operating_cash_flow:v1.0.0",
      "source_type": "curated_education",
      "source_ref": "product.curated.education.v1",
      "claim_scope": "operating_cash_flow",
      "metadata": {
        "review_status": "pending_product_review",
        "display_source": false,
        "schema_version": "education_registry.v1",
        "content_version": "v1.0.0",
        "content_revision": "2026-08-20.1"
      }
    }
  ]
}
```

## Q081

Công ty nào có thu nhập tài chính chiếm tỷ trọng lớn nhất trong lợi nhuận trước thuế?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 233068d0-2e35-47f1-bdea-397f532c1268; thời gian: 281 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q082

Những doanh nghiệp nào ghi nhận lợi nhuận đáng kể từ hoàn nhập dự phòng trong năm 2025?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c8204850-802f-426d-812f-1c10ac28c3a6; thời gian: 281 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
  "evidence": []
}
```

## Q083

Tồn kho HPG tăng chủ yếu ở nguyên vật liệu, sản phẩm dở dang hay thành phẩm?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 2
- Turn: deda71fc-722e-4630-90f0-5fb4274d7f75; thời gian: 407 ms
- Degradation: None

- Đã xác minh — Chi phí sản xuất kinh doanh dở dang: 1.531.098.265.273 VND (2026-03-31; consolidated) [claim:9e360073ff8ffea8cf91ee8d2bf90dbd0bb5a5ea6a87e8bf7e39842da30d175c]
- Đã xác minh — Thành phẩm: 11.443.444.800.563 VND (2026-03-31; consolidated) [claim:20254970e109a4aba51715b8e61d9bb75579a2e49e22f20d6e44679eb36d14d0]

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
      "evidence_id": "9e360073ff8ffea8cf91ee8d2bf90dbd0bb5a5ea6a87e8bf7e39842da30d175c:0ab0dc331229b26cbe161410b10b4029a4944b1134c6b73f4dab08fac1e6b08a",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e:494310b0dc4ef60a82e2160b09790ed7bc865438ca8780da42c0e398afdc6708:line:28",
      "claim_scope": "9e360073ff8ffea8cf91ee8d2bf90dbd0bb5a5ea6a87e8bf7e39842da30d175c",
      "metadata": {
        "scope": "consolidated",
        "period": "2026-03-31",
        "ticker": "HPG",
        "cell_id": "0ab0dc331229b26cbe161410b10b4029a4944b1134c6b73f4dab08fac1e6b08a",
        "page_end": 18,
        "position": "closing",
        "row_path": [
          "Chi phí sản xuất kinh doanh dở dang"
        ],
        "table_id": "494310b0dc4ef60a82e2160b09790ed7bc865438ca8780da42c0e398afdc6708",
        "operation": "row_lookup",
        "page_start": 18,
        "column_path": [
          "31/03/2026",
          "Giá trị** <br> **VND"
        ],
        "report_type": "",
        "source_line": 28,
        "table_title": "5. Hàng tồn kho",
        "answer_shape": "table",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e:page:18:lines:22-32",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "26c87347e80ec309259c8b8212c5429583f17eaa2162c2fdd062737681da77a4",
        "document_version_id": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e",
        "verification_status": "verified"
      }
    },
    {
      "evidence_id": "20254970e109a4aba51715b8e61d9bb75579a2e49e22f20d6e44679eb36d14d0:2d3590d450c3edea9613b4bfc6fd151fd3ce25fa338a116c3f324112834d4df8",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e:494310b0dc4ef60a82e2160b09790ed7bc865438ca8780da42c0e398afdc6708:line:29",
      "claim_scope": "20254970e109a4aba51715b8e61d9bb75579a2e49e22f20d6e44679eb36d14d0",
      "metadata": {
        "scope": "consolidated",
        "period": "2026-03-31",
        "ticker": "HPG",
        "cell_id": "2d3590d450c3edea9613b4bfc6fd151fd3ce25fa338a116c3f324112834d4df8",
        "page_end": 18,
        "position": "closing",
        "row_path": [
          "Thành phẩm"
        ],
        "table_id": "494310b0dc4ef60a82e2160b09790ed7bc865438ca8780da42c0e398afdc6708",
        "operation": "row_lookup",
        "page_start": 18,
        "column_path": [
          "31/03/2026",
          "Giá trị** <br> **VND"
        ],
        "report_type": "",
        "source_line": 29,
        "table_title": "5. Hàng tồn kho",
        "answer_shape": "table",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e:page:18:lines:22-32",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "26c87347e80ec309259c8b8212c5429583f17eaa2162c2fdd062737681da77a4",
        "document_version_id": "sha256:a484b93ee49b1b79f5c538479e8e4fa2e4a62c21466bbcf6a4303e16341ab15e",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q084

Số ngày tồn kho của HPG năm 2025 thay đổi như thế nào so với 2024?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 5c612270-c705-461a-91a8-33547f951bec; thời gian: 359 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
  "evidence": []
}
```

## Q085

Doanh nghiệp nào có hàng tồn kho tăng nhanh hơn doanh thu lớn nhất?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 9e064992-0ef8-45f7-9291-65137f8313f9; thời gian: 234 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q086

MSN hiện có bao nhiêu lợi thế thương mại? Lợi thế thương mại tập trung ở những thương vụ nào?

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: be85b70c-086c-4f28-9cab-4fa6b86e0208; thời gian: 563 ms
- Degradation: None

- Đã xác minh — Giá trị còn lại / Số dư đầu kỳ: 2.967.798.000.000 VND (2026-01-01; consolidated) [claim:e388ee4dcdcf5b6fdc726da57ec76a1822491d3aa64a8c3db54c441ac18a2f5e]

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
      "evidence_id": "e388ee4dcdcf5b6fdc726da57ec76a1822491d3aa64a8c3db54c441ac18a2f5e:240761d4743b8a6cb2b7d2b02521e1a67375b7987ad194c6f9ab9218d12cf764",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:03746a7152644d4ae66ade0bc4623bb19da0e325bab5bffc12f42da991f364e5:bf635666479f92f27abe52ceba1b8b2f29676d7c3e37957f1a134df1e6dbdb94:line:23",
      "claim_scope": "e388ee4dcdcf5b6fdc726da57ec76a1822491d3aa64a8c3db54c441ac18a2f5e",
      "metadata": {
        "scope": "consolidated",
        "period": "2026-01-01",
        "ticker": "MSN",
        "cell_id": "240761d4743b8a6cb2b7d2b02521e1a67375b7987ad194c6f9ab9218d12cf764",
        "page_end": 56,
        "position": "opening",
        "row_path": [
          "Giá trị còn lại",
          "Số dư đầu kỳ"
        ],
        "table_id": "bf635666479f92f27abe52ceba1b8b2f29676d7c3e37957f1a134df1e6dbdb94",
        "operation": "point_lookup",
        "page_start": 56,
        "column_path": [
          "Từ 1/1/2026 đến 31/3/2026 Triệu VND"
        ],
        "report_type": "",
        "source_line": 23,
        "table_title": "16. LỢI THẾ THƯƠNG MẠI",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:03746a7152644d4ae66ade0bc4623bb19da0e325bab5bffc12f42da991f364e5:page:56:lines:11-24",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "ed54356d0489b867d8266134425e7a05d122a31f1df79bc30aaab7acfcc1f0ff",
        "document_version_id": "sha256:03746a7152644d4ae66ade0bc4623bb19da0e325bab5bffc12f42da991f364e5",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q087

Công ty nào có tài sản dở dang dài hạn lớn nhất trên HOSE?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 4de714b2-f9f0-4435-875a-d9f0433c40ab; thời gian: 407 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.
R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q088

HPG đang có những dự án đầu tư xây dựng cơ bản lớn nào? Giá trị đã đầu tư và cam kết vốn còn lại?

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 38d2eaf4-5cdd-4a73-9a13-7529e45d9dfe; thời gian: 469 ms
- Degradation: multiple_material_coordinates

Có nhiều giá trị phù hợp nhưng khác nhau. Vui lòng bổ sung khoản mục, cột hoặc kỳ cần tra.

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
    "answering_routes": [],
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
  "evidence": []
}
```

## Q089

Doanh nghiệp nào có CAPEX lớn nhất năm 2025?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 6201e538-9700-4561-80e2-f260cd4acae3; thời gian: 297 ms
- Degradation: no_eligible_cells

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.
R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có.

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
      "r1_insufficient_document_fallback"
    ],
    "fallback_from": {
      "state": "insufficient",
      "degradation": "insufficient_data",
      "capability_id": "financial_fact"
    },
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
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
        "reason_code": "r1_insufficient_document_fallback",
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
  "evidence": []
}
```

## Q090

Công ty nào có tài sản thế chấp chiếm tỷ lệ lớn nhất so với tổng tài sản?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 7393a266-7bf9-412a-8e6f-c18b672fbe62; thời gian: 235 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q091

hững ngân hàng nào đang tài trợ vốn cho cùng một doanh nghiệp bất động sản, tổng dư nợ được công bố là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 4abb53e0-fca4-4f1b-83aa-5a01f98370d3; thời gian: 219 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q092

Một dự án bất động sản cụ thể đang được dùng làm tài sản bảo đảm cho bao nhiêu khoản vay và tại những ngân hàng nào?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: fbd9d5c8-a41d-4195-ad8d-4bf44e94b8ad; thời gian: 297 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q093

VIC, VHM và VRE có những giao dịch nào với cùng một bên liên quan trong năm 2025?

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 3613563d-a55b-4658-96f1-e231280c2c7f; thời gian: 829 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2025-12-31: # 37.2 Chi tiết các khoản phải thu và phải trả với bên liên quan
## 37.2 Chi tiết các khoản phải thu và phải trả với bên liên quan
Đơn vị: triệu VND
| Bên liên quan | Mối quan hệ | Nội dung nghiệp vụ | Số cuối năm | Số đầu năm |
| :--- | :--- | :--- | :--- | :--- |
| **Tài sản dài hạn khác (Thuyết minh số 13)** | | | | |
| Tập đoàn Đầu tư Việt Nam | Chịu sự kiểm soát chung | Đặt cọc cho mục đích hợp tác kinh doanh | 25.200.000 | - |
| Công ty Cổ phần Đầu tư và Phát triển Đô thị Sài Đồng | Chịu sự kiểm soát chung | Đặt cọc cho mục đích nhận chuyển nhượng tài sản | - | 61.666 |
| | | | **25.200.000** | **61.666** |
| **Phải trả người bán ngắn hạn (Thuyết minh số 21.1)** | | | | |
| Công ty V-Green | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 508.425 | 144.822 |
| Công ty Vận hành Vincom Retail | Công ty liên kết | Phải trả liên quan đến cung cấp dịch vụ | 199.784 | 310.688 |
| Công ty GSM | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 81.413 | 56.285 |
| Công ty Green Future | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 64.332 | - |
| Công ty Vincom Retail | Công ty liên kết | Phải trả liên quan đến cung cấp dịch vụ | 20.648 | 49.571 |
| | | | **874.602** | **561.366** |
| **Người mua trả tiền trước ngắn hạn (Thuyết minh số 21.2)** | | | | |
| Công ty Vincom Retail | Công ty liên kết | Nhận tiền trả trước cho mục đích chuyển nhượng bất động sản | 1.184.412 | - |
| Công ty V-G | Công ty liên doanh | Nhận tiền từ khách hàng liên quan đến hợp đồng xây dựng | - | 9.596 |
| | | | **1.184.412** | **9.596** |
| **Chi phí phải trả ngắn hạn (Thuyết minh số 23)** | | | | |
| Cổ đông lớn của công ty con 3 | Cổ đông lớn của công ty con | Chi phí lãi vay phải trả | 156.955 | - |
| Công ty Vincom Retail | Công ty liên kết | Chi phí lãi cọc phải trả | 111.089 | 163.262 |
| Công ty Vận hành Vincom Retail | Công ty liên kết | Chi phí lãi cọc phải trả | 21.711 | 117.405 |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 1,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:00c79a64b13fa6f0c30a693bbd452f652498a346369ab2de1df252cddf81107a",
      "source_type": "document_chunk",
      "source_ref": "00c79a64b13fa6f0c30a693bbd452f652498a346369ab2de1df252cddf81107a",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 37.2 Chi tiết các khoản phải thu và phải trả với bên liên quan\n## 37.2 Chi tiết các khoản phải thu và phải trả với bên liên quan\nĐơn vị: triệu VND\n| Bên liên quan | Mối quan hệ | Nội dung nghiệp vụ | Số cuối năm | Số đầu năm |\n| :--- | :--- | :--- | :--- | :--- |\n| **Tài sản dài hạn khác (Thuyết minh số 13)** | | | | |\n| Tập đoàn Đầu tư Việt Nam | Chịu sự kiểm soát chung | Đặt cọc cho mục đích hợp tác kinh doanh | 25.200.000 | - |\n| Công ty Cổ phần Đầu tư và Phát triển Đô thị Sài Đồng | Chịu sự kiểm soát chung | Đặt cọc cho mục đích nhận chuyển nhượng tài sản | - | 61.666 |\n| | | | **25.200.000** | **61.666** |\n| **Phải trả người bán ngắn hạn (Thuyết minh số 21.1)** | | | | |\n| Công ty V-Green | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 508.425 | 144.822 |\n| Công ty Vận hành Vincom Retail | Công ty liên kết | Phải trả liên quan đến cung cấp dịch vụ | 199.784 | 310.688 |\n| Công ty GSM | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 81.413 | 56.285 |\n| Công ty Green Future | Chịu sự kiểm soát chung | Phải trả liên quan đến cung cấp dịch vụ | 64.332 | - |\n| Công ty Vincom Retail | Công ty liên kết | Phải trả liên quan đến cung cấp dịch vụ | 20.648 | 49.571 |\n| | | | **874.602** | **561.366** |\n| **Người mua trả tiền trước ngắn hạn (Thuyết minh số 21.2)** | | | | |\n| Công ty Vincom Retail | Công ty liên kết | Nhận tiền trả trước cho mục đích chuyển nhượng bất động sản | 1.184.412 | - |\n| Công ty V-G | Công ty liên doanh | Nhận tiền từ khách hàng liên quan đến hợp đồng xây dựng | - | 9.596 |\n| | | | **1.184.412** | **9.596** |\n| **Chi phí phải trả ngắn hạn (Thuyết minh số 23)** | | | | |\n| Cổ đông lớn của công ty con 3 | Cổ đông lớn của công ty con | Chi phí lãi vay phải trả | 156.955 | - |\n| Công ty Vincom Retail | Công ty liên kết | Chi phí lãi cọc phải trả | 111.089 | 163.262 |\n| Công ty Vận hành Vincom Retail | Công ty liên kết | Chi phí lãi cọc phải trả | 21.711 | 117.405 |",
        "scope": "consolidated",
        "ticker": "VIC",
        "page_end": 96,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 1956,
        "page_start": 96,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:5ed3c75eb96aa1292f9b15a34419d658de13cc93300fcd878edaeb93bd347217",
        "report_type": "annual_audited_financial_statement",
        "source_file": "VIC_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "Chi tiết các khoản phải thu và phải trả với bên liên quan",
        "document_version_id": "sha256:9a1f18fd93ff46c10082f059c8b7669a726b27b1881a56a24fe4952cebe81e76"
      }
    }
  ]
}
```

## Q094

Những công ty chứng khoán nào đang cùng nắm giữ cổ phiếu của một doanh nghiệp, trong khi ngân hàng thuộc cùng hệ sinh thái lại đang cho doanh nghiệp đó vay?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 975b431e-c730-41d9-b057-e71dd4bb2064; thời gian: 469 ms
- Degradation: missing_entity

Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.

```json
{
  "routing": {
    "coverage": [
      "none",
      "none"
    ],
    "confidence": 0.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R1"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1"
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
  "evidence": []
}
```

## Q095

Từ một doanh nghiệp như NVL, hãy dựng chuỗi: doanh nghiệp → công ty con → dự án → ngân hàng cho vay → tài sản bảo đảm → trái chủ.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: b30981c7-1492-4d7b-80f9-e24f9b4a1c16; thời gian: 406 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

```json
{
  "routing": {
    "coverage": [
      "none",
      "exact"
    ],
    "confidence": 0.85,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "none",
        "route_id": "R3",
        "reason_code": "graph_relation_unavailable",
        "obligation_id": "relationship-1"
      },
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "relationship_document_fallback_covered",
        "obligation_id": "relationship-1"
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
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q096

Từ TCB, hãy dựng quan hệ: ngân hàng → khách hàng vay → ngành nghề → tài sản bảo đảm → bên liên quan của khách hàng.

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: b6bc7b37-3b9a-4160-8e8b-155bb8c59fa9; thời gian: 703 ms
- Degradation: partial_structured_block

Kỳ báo cáo 2026-03-31: # 39 GIAO DỊCH VỚI CÁC BÊN LIÊN QUAN
## Giao dịch tiền gửi có kỳ hạn
Đơn vị: triệu đồng
| Bên liên quan | Quan hệ | Số dư đầu kỳ | Cho giai đoạn từ 1/1/2026 đến 31/3/2026 - Phát sinh tăng | Cho giai đoạn từ 1/1/2026 đến 31/3/2026 - Phát sinh giảm | Số dư cuối kỳ |
| --- | --- | --- | --- | --- | --- |
| **Công ty Cổ phần Tư vấn Đầu tư và Thương mại P&N** | (iii) | | | | |
| Số dư tiền gửi có kỳ hạn của khách hàng | | 100 | - | - | 100 |
| Lãi phải trả tiền gửi khách hàng | | - | 1 | - | 1 |
| **Công ty Cổ phần Thanh toán số Mobifone** | (iv) | | | | |
| Số dư tiền gửi có kỳ hạn của khách hàng | | 280.000 | 295.000 | (300.000) | 275.000 |
| Lãi phải trả tiền gửi khách hàng | | 5.413 | 4.444 | (6.668) | 3.189 |
| **Nhóm các công ty liên quan đến Công ty Cổ phần Tập đoàn Masan** | (v) | | | | |
| Số dư tiền gửi có kỳ hạn của khách hàng | | 4.612.500 | 5.714.400 | (7.812.400) | 2.514.500 |
| Lãi phải trả tiền gửi khách hàng | | 16.107 | 40.237 | (45.073) | 11.271 |
| **Thành viên Hội đồng Quản trị, Ban Kiểm soát, Ban Lãnh đạo và các cá nhân liên quan khác** | (vi) | | | | |
| Số dư tiền gửi có kỳ hạn của khách hàng | | 2.307.879 | 918.202 | (1.237.113) | 1.988.968 |
| Lãi phải trả tiền gửi khách hàng | | 11.400 | 8.273 | (1.912) | 17.761 |

```json
{
  "routing": {
    "closed": false,
    "coverage": [
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "supported": true,
    "confidence": 1.0,
    "structured": true,
    "value_rows": 1,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "document_coordinate_coverage"
    ],
    "document_intent": "related_parties",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "semantic_validation": {
      "passed": true,
      "version": "answer-obligation-validator/v2",
      "failures": [],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [],
      "required_concepts": [
        "related_parties"
      ],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": [
    {
      "evidence_id": "qualitative:related_parties:047794fdc63d21abd71126ebfb9bc13425c102528c9be025e9dd2af0138c8f3c",
      "source_type": "document_chunk",
      "source_ref": "047794fdc63d21abd71126ebfb9bc13425c102528c9be025e9dd2af0138c8f3c",
      "claim_scope": "related_parties",
      "metadata": {
        "quote": "# 39 GIAO DỊCH VỚI CÁC BÊN LIÊN QUAN\n## Giao dịch tiền gửi có kỳ hạn\nĐơn vị: triệu đồng\n| Bên liên quan | Quan hệ | Số dư đầu kỳ | Cho giai đoạn từ 1/1/2026 đến 31/3/2026 - Phát sinh tăng | Cho giai đoạn từ 1/1/2026 đến 31/3/2026 - Phát sinh giảm | Số dư cuối kỳ |\n| --- | --- | --- | --- | --- | --- |\n| **Công ty Cổ phần Tư vấn Đầu tư và Thương mại P&N** | (iii) | | | | |\n| Số dư tiền gửi có kỳ hạn của khách hàng | | 100 | - | - | 100 |\n| Lãi phải trả tiền gửi khách hàng | | - | 1 | - | 1 |\n| **Công ty Cổ phần Thanh toán số Mobifone** | (iv) | | | | |\n| Số dư tiền gửi có kỳ hạn của khách hàng | | 280.000 | 295.000 | (300.000) | 275.000 |\n| Lãi phải trả tiền gửi khách hàng | | 5.413 | 4.444 | (6.668) | 3.189 |\n| **Nhóm các công ty liên quan đến Công ty Cổ phần Tập đoàn Masan** | (v) | | | | |\n| Số dư tiền gửi có kỳ hạn của khách hàng | | 4.612.500 | 5.714.400 | (7.812.400) | 2.514.500 |\n| Lãi phải trả tiền gửi khách hàng | | 16.107 | 40.237 | (45.073) | 11.271 |\n| **Thành viên Hội đồng Quản trị, Ban Kiểm soát, Ban Lãnh đạo và các cá nhân liên quan khác** | (vi) | | | | |\n| Số dư tiền gửi có kỳ hạn của khách hàng | | 2.307.879 | 918.202 | (1.237.113) | 1.988.968 |\n| Lãi phải trả tiền gửi khách hàng | | 11.400 | 8.273 | (1.912) | 17.761 |",
        "scope": "consolidated",
        "ticker": "TCB",
        "page_end": 70,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "related_parties",
        "offset_end": 1255,
        "page_start": 70,
        "period_end": "2026-03-31",
        "source_uri": "urn:sha256:7e7749fd534f2767f442eb4ada261f1d4db2b8e2fe26aa1e5aeebc51c86dd11a",
        "report_type": "quarterly_financial_statement",
        "source_file": "TCB_BCTC_HN_Q1_2026.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "GIAO DỊCH VỚI CÁC BÊN LIÊN QUAN",
        "document_version_id": "sha256:7ae1f1cd56384f4e87672b1d182bc3e4bdb416aab88f19f07fb4b1463d7f30ee"
      }
    }
  ]
}
```

## Q097

Có doanh nghiệp nào vừa vay ngân hàng A, phát hành trái phiếu cho tổ chức B, thế chấp tài sản tại A và đồng thời có B là cổ đông lớn không?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: ff1e4e36-c83a-42f1-9812-83de8849b2e8; thời gian: 218 ms
- Degradation: insufficient_data

Chưa có corpus tài liệu đã được publish và kiểm chứng cho yêu cầu này.

```json
{
  "routing": {
    "coverage": [
      "exact",
      "none"
    ],
    "confidence": 1.0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_capability_coverage",
      "document_coordinate_coverage"
    ],
    "selected_routes": [
      "R1",
      "R2"
    ],
    "answering_routes": [],
    "attempted_routes": [
      "R1",
      "R2"
    ],
    "route_candidates": [
      {
        "coverage": "exact",
        "route_id": "R1",
        "reason_code": "structured_capability_coverage",
        "obligation_id": "corporate-action-1"
      },
      {
        "coverage": "none",
        "route_id": "R2",
        "reason_code": "document_coordinate_coverage",
        "obligation_id": "document-1"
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
    "coverage_qualified_routes": [
      "R1"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q098

Với VIC, hãy xác định tất cả các đối tác xuất hiện đồng thời trong ít nhất hai loại quan hệ: phải thu, phải trả, cho vay, vay vốn, đầu tư, bảo lãnh, chuyển nhượng tài sản.

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: cdff970b-17f7-4636-aede-283cacd56959; thời gian: 781 ms
- Degradation: None

- Đã xác minh — Phải thu từ chuyển nhượng bất động sản: 13.308.759.000.000 VND (; consolidated) [claim:47fe6fda28015be502934a9a9f25e04758eb1b7b0e07fad9003980e9062a6a74]

```json
{
  "routing": {
    "coverage": [
      "none",
      "unknown"
    ],
    "confidence": 0.45,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "structured_metric_unresolved",
      "document_fallback_unresolved"
    ],
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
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
        "coverage": "unknown",
        "route_id": "R2",
        "reason_code": "document_fallback_unresolved",
        "obligation_id": "structured-1"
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
      "evidence_id": "47fe6fda28015be502934a9a9f25e04758eb1b7b0e07fad9003980e9062a6a74:509562b35261e15b763b366094edfa6aba41e2ebddc510ce4f7912c222c7b3b9",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:1901f3313a6b502718535f9753d55c07263d60560c66708324df167da90d1dfa:eab41d2ddabd7ea6e81a9534ad7f5285d8992fa72502d18b14bb9dd4a9f2f9c0:line:15",
      "claim_scope": "47fe6fda28015be502934a9a9f25e04758eb1b7b0e07fad9003980e9062a6a74",
      "metadata": {
        "scope": "consolidated",
        "period": "",
        "ticker": "VIC",
        "cell_id": "509562b35261e15b763b366094edfa6aba41e2ebddc510ce4f7912c222c7b3b9",
        "page_end": 32,
        "position": "opening",
        "row_path": [
          "Phải thu từ chuyển nhượng bất động sản"
        ],
        "table_id": "eab41d2ddabd7ea6e81a9534ad7f5285d8992fa72502d18b14bb9dd4a9f2f9c0",
        "operation": "point_lookup",
        "page_start": 32,
        "column_path": [
          "Số đầu kỳ"
        ],
        "report_type": "",
        "source_line": 15,
        "table_title": "6. PHẢI THU NGẮN HẠN TỪ KHÁCH HÀNG",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:1901f3313a6b502718535f9753d55c07263d60560c66708324df167da90d1dfa:page:32:lines:13-23",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "24388e9ea1d9d63f74780a7215aef10138556eba46e256b97312e5a09ba95b37",
        "document_version_id": "sha256:1901f3313a6b502718535f9753d55c07263d60560c66708324df167da90d1dfa",
        "verification_status": "verified"
      }
    }
  ]
}
```
