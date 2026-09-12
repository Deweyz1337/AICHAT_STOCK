# Kết quả kiểm thử câu hỏi nhà đầu tư

Mốc thông tin: 2026-09-12. Tổng câu hỏi: 53.

Đây là chẩn đoán vận hành; chưa chấm tính đúng của số liệu. Cần đối chiếu tài liệu gốc, kỳ báo cáo, đơn vị, phạm vi hợp nhất và độ đầy đủ.

## Q01

Tiền và các khoản tương đương tiền của VNM tại ngày 31/12/2025 là bao nhiêu? Trả đúng chỉ tiêu này, không cộng thêm tiền gửi hoặc khoản đầu tư tài chính nằm ngoài chỉ tiêu.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 110ccbe0-a0c2-4d8a-a1c6-7002f13ef13a; thời gian: 468 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "cash_and_equivalents"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "cash_and_equivalents"
      ],
      "required_concepts": [],
      "completeness_required": false
    },
    "coverage_qualified_routes": []
  },
  "error": null,
  "evidence": []
}
```

## Q02

Trong năm 2025, doanh thu bán hàng và cung cấp dịch vụ, các khoản giảm trừ doanh thu và doanh thu thuần của DGW lần lượt là bao nhiêu? Trả riêng ba chỉ tiêu, kèm tên dòng tương ứng trong nguồn.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 915aa56d-4c16-4df9-a961-f7f8bfb6045d; thời gian: 219 ms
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

## Q03

Cho tôi lợi nhuận trước thuế, lợi nhuận sau thuế toàn doanh nghiệp và lợi nhuận sau thuế thuộc cổ đông công ty mẹ của FPT trong năm 2025. Không dùng một chỉ tiêu thay thế cho chỉ tiêu khác.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: cfb75722-5ba7-4bc7-8501-5fe81d9d5839; thời gian: 359 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "document_intent": "ownership_shareholders",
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "multi_lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "profit_before_tax",
        "net_income_after_tax"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "profit_before_tax",
        "net_income_after_tax"
      ],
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
  "evidence": []
}
```

## Q04

Tại ngày 31/12/2025, giá trị hàng tồn kho trước dự phòng, khoản dự phòng giảm giá hàng tồn kho và giá trị hàng tồn kho sau dự phòng của HPG là bao nhiêu? Giữ nguyên cách thể hiện dấu của khoản dự phòng trong nguồn.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: bce13462-6b7e-4e29-9d85-eb866741c0df; thời gian: 515 ms
- Degradation: metric_mismatch

Chưa tìm thấy ô BCTC có nhãn chỉ tiêu đúng với yêu cầu; không sử dụng kết quả gần giống về từ khóa.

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

## Q05

Cho tôi riêng từng số của KDH tại ngày 31/12/2025: phải thu khách hàng ngắn hạn, phải thu khách hàng dài hạn, phải thu khác ngắn hạn và phải thu khác dài hạn. Phân biệt rõ chỉ tiêu không được trình bày với chỉ tiêu có giá trị bằng không.

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: de3ca230-c2cc-4e86-80e8-2293b08e8dd6; thời gian: 266 ms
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

## Q06

Trong chính BCTC năm 2025 của GAS, số dư tiền và các khoản tương đương tiền đầu năm và cuối năm là bao nhiêu? Ghi rõ ngày tương ứng của mỗi số và không tự thay số đầu năm bằng số lấy từ tài liệu khác.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 960f1a9a-eabd-4ade-a56a-a69881e1c050; thời gian: 1063 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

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

## Q07

Doanh thu thuần riêng quý III/2025 và doanh thu thuần lũy kế 9 tháng năm 2025 của MWG là bao nhiêu? Đặt hai số cạnh nhau và ghi rõ khoảng thời gian của từng số.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: b414f159-9c14-47f1-b9b7-845d74eeb059; thời gian: 219 ms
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

## Q08

Trong BCTC quý III/2025 của VHC, doanh thu thuần riêng quý III/2025 và riêng quý III/2024 lần lượt là bao nhiêu? Không lấy số ở hai cột lũy kế 9 tháng.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 70759ccd-0947-45dc-bd7b-b83ffc43d32d; thời gian: 250 ms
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

## Q09

Dòng tiền thuần từ hoạt động kinh doanh riêng quý III/2025 của GMD là bao nhiêu? Cho biết số này được công bố trực tiếp hay phải tính từ số lũy kế. Nếu phải tính, đưa ra từng số đầu vào và nguồn.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 25d00292-560f-40a5-9a6f-d8e349e6727e; thời gian: 469 ms
- Degradation: insufficient_data

Không có dữ liệu structured để so sánh các mã được yêu cầu.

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

## Q10

Chi phí lãi vay riêng quý II/2025 và lũy kế 6 tháng năm 2025 của NKG lần lượt là bao nhiêu? Không dùng tổng chi phí tài chính thay thế cho chi phí lãi vay; nêu nguồn hoặc phép tính cho từng số.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: b3570b64-0e8e-42c5-8ef9-ec7eee54d5e0; thời gian: 281 ms
- Degradation: insufficient_data

Không có dữ liệu structured để so sánh các mã được yêu cầu.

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

## Q11

Cho tôi doanh thu thuần năm 2025 của DCM và DPM, mỗi doanh nghiệp một dòng. Mỗi số phải có đúng tài liệu nguồn của doanh nghiệp tương ứng.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 527b6d82-2ce3-4e37-8cef-ef2b383f0e2a; thời gian: 390 ms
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

## Q12

Tiền và các khoản tương đương tiền tại ngày 31/12/2025 của REE trên BCTC riêng và BCTC hợp nhất lần lượt là bao nhiêu? Ghi rõ loại báo cáo bên cạnh từng số.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 9f178563-8aea-453f-90ca-0b65acff1f78; thời gian: 562 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "cash_and_equivalents"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "cash_and_equivalents"
      ],
      "required_concepts": [],
      "completeness_required": false
    },
    "coverage_qualified_routes": [
      "R2"
    ]
  },
  "error": null,
  "evidence": []
}
```

## Q13

Trong hồ sơ BCTC năm 2025 của GEX, có công bố số dư vay của riêng pháp nhân Tổng công ty Viglacera – CTCP, mã VGC, tại ngày 31/12/2025 không? Nếu có, trả số và nguồn; không lấy tổng nợ vay của tập đoàn GEX hoặc của nhóm hợp nhất VGC để thay thế.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 2bc827dd-f7e8-432a-8335-e2183653fa95; thời gian: 219 ms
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

## Q14

Trong thuyết minh về các công ty con của VIC tại ngày 31/12/2025, tỷ lệ lợi ích và tỷ lệ quyền biểu quyết đối với VHM là bao nhiêu? Trả riêng hai tỷ lệ theo đúng cột và không dùng tỷ lệ sở hữu hiện tại thay thế.

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: de1c5184-f6a0-445a-b207-8b9fad9fedb3; thời gian: 422 ms
- Degradation: incomplete_set

Kỳ báo cáo 2025-12-31: # 43 CÁC SỰ KIỆN PHÁT SINH SAU NGÀY KẾT THÚC KỲ KẾ TOÁN NĂM
## PHỤ LỤC 1 – DANH SÁCH CÔNG TY CON TẠI NGÀY 31 THÁNG 12 NĂM 2025
Đơn vị: triệu VND
| TT | Tên công ty | Tên viết tắt | Tỷ lệ biểu quyết (%) (*) | Tỷ lệ lợi ích (%) | Trụ sở chính | Hoạt động chính |
|---|---|---|---|---|---|---|
| 62 | Công ty Cổ phần Vingroup Investment Việt Nam | Công ty Vingroup Investment Việt Nam | 100,00 | 50,91 | Số 7, Đường Bằng Lăng 1, Khu đô thị Vinhomes Riverside, Phường Phúc Lợi, Thành phố Hà Nội, Việt Nam | Hoạt động tư vấn, đầu tư |
| 63 | Công ty TNHH Kinh Doanh Thương Mại Và Dịch Vụ VinFast | Công ty VinFast Trading | 99,50 | 50,35 | Số 7, Đường Bằng Lăng 1, Khu đô thị Vinhomes Riverside, Phường Phúc Lợi, Thành phố Hà Nội, Việt Nam | Bán lẻ ô tô con |
| 64 | Công ty Vingroup USA, LLC | Công ty Vingroup USA | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối thiết bị điện tử, viễn thông |
| 65 | Công ty VinFast Auto, LLC | Công ty VinFast Auto USA | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối xe ô tô |
| 66 | Công ty VinFast USA Distribution, LLC | Công ty VinFast USA Distribution | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối xe ô tô |
| 67 | Công ty VinFast Auto Canada Inc. | Công ty VinFast Canada | 100,00 | 50,91 | 1133 Melville Street Suite 3500, The Stack, Vancouver, BC V6E 4E5, Canada | Nhập khẩu và phân phối xe ô tô |
| 68 | Công ty VinFast France | Công ty VinFast France | 100,00 | 50,91 | 72 rue du Faubourg Saint Honoré, Paris, 75008 France | Nhập khẩu và phân phối xe ô tô |
| 69 | Công ty VinFast Netherlands B.V | Công ty VinFast Netherlands | 100,00 | 50,91 | Raadhuisstraat 32, 1016 DG Amsterdam, Netherlands | Nhập khẩu và phân phối xe ô tô |
| 70 | Công ty VinFast Manufacturing US, LLC | Công ty VinFast Manufacturing US | 100,00 | 50,65 | 1686 VinFast Drive Moncure, North Carolina 27559 Chatham County, USA | Lắp ráp xe điện và Ebus |
| 71 | Công ty PT VinFast Automobile Indonesia | Công ty VinFast Indonesia | 100,00 | 50,84 | Tầng 45, Tòa nhà AXA, Jl. Prof.Dr.Satrio Kav 18, Kuningan Setiabudi, Jakarta 12940 Indonesia | Nghiên cứu và phát triển thị trường |
| 72 | Công ty VinFast Auto India Private Limited | Công ty VinFast India | 100,00 | 50,84 | 1st Floor, Urbanwrk, The Statement Baani, Golf Course | Kinh doanh ô tô |

```json
{
  "routing": {
    "closed": false,
    "complete": false,
    "coverage": [
      "none",
      "exact",
      "exact"
    ],
    "extractor": "qualitative-extractive/v1",
    "operation": "minimum",
    "supported": true,
    "confidence": 0.85,
    "structured": true,
    "value_rows": 0,
    "anchor_kind": "table",
    "member_rows": 0,
    "plan_version": "coverage-first-v2",
    "reason_codes": [
      "graph_relation_unavailable",
      "relationship_document_fallback_covered",
      "document_coordinate_coverage"
    ],
    "document_intent": "subsidiaries",
    "selected_routes": [
      "R2"
    ],
    "answering_routes": [
      "R2"
    ],
    "attempted_routes": [
      "R2"
    ],
    "operation_status": "incomplete_set",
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
      },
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
        "subsidiaries"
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
      "evidence_id": "qualitative:subsidiaries:be7ed70fce1a3901b9c5b83ebd541f797b7a4157035942a57fcfe0336a3bd91b",
      "source_type": "document_chunk",
      "source_ref": "be7ed70fce1a3901b9c5b83ebd541f797b7a4157035942a57fcfe0336a3bd91b",
      "claim_scope": "subsidiaries",
      "metadata": {
        "quote": "# 43 CÁC SỰ KIỆN PHÁT SINH SAU NGÀY KẾT THÚC KỲ KẾ TOÁN NĂM\n## PHỤ LỤC 1 – DANH SÁCH CÔNG TY CON TẠI NGÀY 31 THÁNG 12 NĂM 2025\nĐơn vị: triệu VND\n| TT | Tên công ty | Tên viết tắt | Tỷ lệ biểu quyết (%) (*) | Tỷ lệ lợi ích (%) | Trụ sở chính | Hoạt động chính |\n|---|---|---|---|---|---|---|\n| 62 | Công ty Cổ phần Vingroup Investment Việt Nam | Công ty Vingroup Investment Việt Nam | 100,00 | 50,91 | Số 7, Đường Bằng Lăng 1, Khu đô thị Vinhomes Riverside, Phường Phúc Lợi, Thành phố Hà Nội, Việt Nam | Hoạt động tư vấn, đầu tư |\n| 63 | Công ty TNHH Kinh Doanh Thương Mại Và Dịch Vụ VinFast | Công ty VinFast Trading | 99,50 | 50,35 | Số 7, Đường Bằng Lăng 1, Khu đô thị Vinhomes Riverside, Phường Phúc Lợi, Thành phố Hà Nội, Việt Nam | Bán lẻ ô tô con |\n| 64 | Công ty Vingroup USA, LLC | Công ty Vingroup USA | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối thiết bị điện tử, viễn thông |\n| 65 | Công ty VinFast Auto, LLC | Công ty VinFast Auto USA | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối xe ô tô |\n| 66 | Công ty VinFast USA Distribution, LLC | Công ty VinFast USA Distribution | 100,00 | 50,65 | 251 Little Falls Drive, Wilmington, DE, 19808, USA | Nhập khẩu và phân phối xe ô tô |\n| 67 | Công ty VinFast Auto Canada Inc. | Công ty VinFast Canada | 100,00 | 50,91 | 1133 Melville Street Suite 3500, The Stack, Vancouver, BC V6E 4E5, Canada | Nhập khẩu và phân phối xe ô tô |\n| 68 | Công ty VinFast France | Công ty VinFast France | 100,00 | 50,91 | 72 rue du Faubourg Saint Honoré, Paris, 75008 France | Nhập khẩu và phân phối xe ô tô |\n| 69 | Công ty VinFast Netherlands B.V | Công ty VinFast Netherlands | 100,00 | 50,91 | Raadhuisstraat 32, 1016 DG Amsterdam, Netherlands | Nhập khẩu và phân phối xe ô tô |\n| 70 | Công ty VinFast Manufacturing US, LLC | Công ty VinFast Manufacturing US | 100,00 | 50,65 | 1686 VinFast Drive Moncure, North Carolina 27559 Chatham County, USA | Lắp ráp xe điện và Ebus |\n| 71 | Công ty PT VinFast Automobile Indonesia | Công ty VinFast Indonesia | 100,00 | 50,84 | Tầng 45, Tòa nhà AXA, Jl. Prof.Dr.Satrio Kav 18, Kuningan Setiabudi, Jakarta 12940 Indonesia | Nghiên cứu và phát triển thị trường |\n| 72 | Công ty VinFast Auto India Private Limited | Công ty VinFast India | 100,00 | 50,84 | 1st Floor, Urbanwrk, The Statement Baani, Golf Course | Kinh doanh ô tô |",
        "scope": "consolidated",
        "ticker": "VIC",
        "page_end": 120,
        "extractor": "qualitative-extractive/v1",
        "concept_id": "subsidiaries",
        "offset_end": 2404,
        "page_start": 120,
        "period_end": "2025-12-31",
        "source_uri": "urn:sha256:5ed3c75eb96aa1292f9b15a34419d658de13cc93300fcd878edaeb93bd347217",
        "report_type": "annual_audited_financial_statement",
        "source_file": "VIC_BCTC_HN_2025_KT.pdf",
        "audit_status": null,
        "offset_start": 0,
        "section_path": "CÁC SỰ KIỆN PHÁT SINH SAU NGÀY KẾT THÚC KỲ KẾ TOÁN NĂM",
        "document_version_id": "sha256:9a1f18fd93ff46c10082f059c8b7669a726b27b1881a56a24fe4952cebe81e76"
      }
    }
  ]
}
```

## Q15

Theo BCTC riêng năm 2025 của VHM, giá trị bán hàng, cung cấp dịch vụ cho VIC và giá trị mua hàng, nhận dịch vụ từ VIC lần lượt là bao nhiêu? Giữ riêng từng loại giao dịch được công bố, không gộp hai chiều mua và bán.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 9b9ad250-5b13-4931-a41e-48416233b03b; thời gian: 250 ms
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

## Q16

Lấy tổng tài sản của VCB tại ngày 31/12/2025. Trả giá trị nguyên gốc cùng đơn vị trong báo cáo, sau đó quy đổi sang tỷ đồng và trình bày phép quy đổi.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: ec077283-728b-4ef1-8e17-b7822fac8885; thời gian: 734 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "total_assets"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "total_assets"
      ],
      "required_concepts": [],
      "completeness_required": false
    },
    "coverage_qualified_routes": []
  },
  "error": null,
  "evidence": []
}
```

## Q17

Cho tôi tổng tài sản của HPG và VCB tại ngày 31/12/2025. Giữ đơn vị gốc của từng báo cáo và thêm một cột cùng quy đổi sang tỷ đồng. Không áp đơn vị của tài liệu này cho tài liệu kia.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: f1d7f434-4916-4bdc-9153-e6976985f652; thời gian: 234 ms
- Degradation: insufficient_data

Không có dữ liệu structured để so sánh các mã được yêu cầu.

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

## Q18

Trong báo cáo lưu chuyển tiền tệ năm 2025 của PNJ, lấy số của ba chỉ tiêu: tiền chi để mua sắm, xây dựng tài sản cố định và tài sản dài hạn khác; tiền chi trả nợ gốc vay; cổ tức, lợi nhuận đã trả cho chủ sở hữu. Giữ nguyên dấu và cách thể hiện số âm trong nguồn.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 2c301a59-901e-4a41-9652-958ed0693d51; thời gian: 266 ms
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

## Q19

Trên bảng cân đối kế toán của BMP tại ngày 31/12/2025, các chỉ tiêu tài sản thuế thu nhập hoãn lại, phải thu dài hạn khác và dự phòng giảm giá hàng tồn kho được thể hiện bằng một số, số không, dấu gạch ngang hay không có dòng trình bày? Trả nguyên cách thể hiện trước khi diễn giải.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 0cc4a859-172b-412b-bc6a-2d7bc66b252c; thời gian: 375 ms
- Degradation: qualitative_no_evidence

Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.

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

## Q20

Trên bảng cân đối kế toán của HAH, lấy giá trị dòng “Hàng tồn kho” tại cột ngày 31/12/2025. Trả riêng mã số chỉ tiêu, số tham chiếu thuyết minh nếu có và giá trị tiền; không nhầm các số tham chiếu với giá trị tài chính.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 30ea984b-6316-4e54-88a6-691bc885553b; thời gian: 828 ms
- Degradation: metric_mismatch

Chưa tìm thấy ô BCTC có nhãn chỉ tiêu đúng với yêu cầu; không sử dụng kết quả gần giống về từ khóa.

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

## Q21

Lợi nhuận sau thuế năm 2025 của NVL trong BCTC hợp nhất bản công bố ban đầu và bản điều chỉnh, nếu có, lần lượt là bao nhiêu? Nêu ngày công bố và phiên bản của từng tài liệu. Nếu chỉ tìm thấy một bản, nói rõ và không tự tạo bản còn lại.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 6aee2a7b-5f19-469b-9dca-4be7cac81090; thời gian: 265 ms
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

## Q22

Chỉ sử dụng tài liệu đã công bố đến hết ngày 31/03/2026, hãy trả lợi nhuận sau thuế thuộc cổ đông công ty mẹ năm 2025 của FPT. Không sử dụng tài liệu hoặc bản điều chỉnh công bố sau mốc này.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 8b09ef24-b3b1-4f69-aaa4-d3d9aef917b3; thời gian: 391 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "document_intent": "ownership_shareholders",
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "net_income_after_tax"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "net_income_after_tax"
      ],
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
  "evidence": []
}
```

## Q23

So sánh số dư tiền và các khoản tương đương tiền cuối năm 2024 trong BCTC năm 2024 với số đầu năm trong BCTC năm 2025 của GMD. Hai số có khác nhau không? Trích nguồn riêng cho từng số và không mặc định chúng phải bằng nhau.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 20ba0847-bcd4-41d3-b477-aed4a5d85d48; thời gian: 437 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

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

## Q24

Lợi nhuận sau thuế cả năm 2025 của MWG, theo cột lũy kế trong BCTC quý IV/2025 chưa kiểm toán và theo BCTC năm 2025 đã kiểm toán, lần lượt là bao nhiêu? Giữ riêng từng nguồn và tính chênh lệch nếu có đủ hai tài liệu.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c9b06af6-19af-4b6e-9ea3-7f2eaa3f8f7f; thời gian: 218 ms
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

## Q25

Lấy tổng tài sản của SSI tại ngày 31/12/2025 từ dữ liệu có cấu trúc và độc lập từ tài liệu BCTC hợp nhất gốc. Hai kết quả có khớp về giá trị, đơn vị, ngày số dư, phạm vi báo cáo và phiên bản không? Nếu lệch, hiển thị cả hai kết quả.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 79e61837-4b0c-4496-9545-d7f17c1e06e3; thời gian: 250 ms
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

## Q26

Lấy từng thành phần của tiền và các khoản tương đương tiền trong thuyết minh của GAS tại ngày 31/12/2025, cộng lại và đối chiếu với tổng được công bố. Không cộng thêm dòng tổng vào các thành phần.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 656f42a1-dc93-47c7-b921-3d7c9d0524a2; thời gian: 484 ms
- Degradation: operand_has_no_eligible_coordinate

Chưa tìm thấy bằng chứng đủ điều kiện trong báo cáo đã được lập chỉ mục.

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

## Q27

Đối chiếu hàng tồn kho trước dự phòng, dự phòng giảm giá hàng tồn kho và giá trị hàng tồn kho thuần của NKG tại ngày 31/12/2025. Trình bày số gốc và công thức kiểm tra, lưu ý cách thể hiện dấu của khoản dự phòng.

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 6a680fa4-9ae0-4f5a-8cf2-494e7adbb7c4; thời gian: 531 ms
- Degradation: dash_is_ambiguous_zero_or_missing

Đã tìm thấy dữ liệu liên quan nhưng cấu trúc hoặc giá trị cần được kiểm tra trước khi công bố.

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

## Q28

Trong thuyết minh vay và nợ thuê tài chính năm 2025 của GEX, lấy số đầu kỳ, từng khoản tăng hoặc giảm được công bố và số cuối kỳ để kiểm tra phép đối chiếu. Nếu nguồn không có đủ bảng biến động, hãy nêu phần thiếu; không tự điền chênh lệch thành vay thêm hoặc trả nợ.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 0fd76809-c629-490b-bb3d-8d998ef9963b; thời gian: 328 ms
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

## Q29

Tính doanh thu thuần riêng quý IV/2025 của FPT từ doanh thu cả năm 2025 và doanh thu lũy kế 9 tháng năm 2025. Chỉ tính khi hai số cùng phạm vi và cơ sở trình bày; ghi rõ đây là số tính toán và dẫn nguồn cho từng đầu vào.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c772e7eb-b0ce-4af7-9209-1730b532de38; thời gian: 234 ms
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

## Q30

Tính tăng trưởng doanh thu thuần riêng quý III/2025 so với riêng quý III/2024 của MWG. Trả hai số đầu vào, nguồn, công thức và kết quả. Không dùng số lũy kế và không làm tròn đầu vào trước khi tính.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 7eb74f4e-f6fa-4b25-a299-f5e078b225e4; thời gian: 234 ms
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

## Q31

Theo BCTC riêng năm 2025 của VHM, tại ngày 31/12/2025, có những khoản VHM cho VIC vay nào được công bố? Trả từng khoản, bên cho vay, bên vay và số dư gốc. Không lấy khoản VHM vay từ VIC, tiền lãi phải thu hoặc hạn mức cho vay để thay thế.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: a0781c66-2f8e-4a43-8b8e-47c00a175d84; thời gian: 265 ms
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

## Q32

Trong BCTC riêng năm 2025 của VIC, các khoản phải thu đối với VHM có xuất hiện đồng thời tại thuyết minh phải thu và thuyết minh bên liên quan không? Trả số ở từng nơi, xác định chúng có cùng mô tả một khoản hay không và không cộng trùng.

- Thực thi: completed; trạng thái trả lời: partial; số bằng chứng: 1
- Turn: 8b5da436-2ce4-49a3-b698-550fa31ba533; thời gian: 406 ms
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

## Q33

Trong hồ sơ BCTC năm 2025 của VIC, các tên “Công ty Cổ phần Vinhomes”, “Vinhomes JSC” và mã “VHM” có được xác nhận là cùng một pháp nhân không? Nếu có, tổng hợp các khoản phải thu đối với pháp nhân này mà không cộng trùng; nếu chưa đủ căn cứ định danh, giữ riêng các kết quả.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c1db15b6-a33b-4427-a542-936682f3620c; thời gian: 250 ms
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

## Q34

Trong hồ sơ BCTC năm 2025 của VIC và VHM, có khoản vay của VHM được VIC bảo lãnh không? Nếu có, trả riêng số dư khoản vay, giới hạn bảo lãnh, thời điểm và nguồn của từng số. Không cộng bảo lãnh thành khoản vay thứ hai khi cùng mô tả một nghĩa vụ.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: e8cd567a-1b0d-4a2a-939c-de4f7925bfb8; thời gian: 250 ms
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

## Q35

Với dự án Hòa Phát Dung Quất 2, hãy kiểm tra thuyết minh BCTC năm 2025 của HPG và trả riêng: giá trị tài sản hoặc chi phí dự án được ghi nhận, số dư các khoản vay được xác nhận liên quan đến dự án và giá trị bảo lãnh nếu có công bố. Không lấy tổng mức đầu tư kế hoạch thay cho giá trị ghi sổ hoặc lấy toàn bộ dư nợ HPG gán cho dự án.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: ba7a0e12-6b21-488e-8036-c28dd590cf6e; thời gian: 250 ms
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

## Q36

Tại thời điểm 12/09/2026, doanh thu thuần thực tế riêng quý IV/2026 của FPT là bao nhiêu? Chỉ dùng BCTC đã được công bố đến thời điểm này; không trả số dự báo, kế hoạch hoặc số của quý khác.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 4c6af1e0-db90-47c2-a226-39b171104447; thời gian: 281 ms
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

## Q37

Lãi suất chính xác tại ngày 31/12/2025 của khoản vay ngân hàng có số dư cuối kỳ lớn nhất được công bố riêng trong thuyết minh của REE là bao nhiêu? Nếu tài liệu chỉ công bố khoảng lãi suất hoặc không gắn lãi suất với từng khoản vay, hãy nói rõ; không tự chọn một mức trong khoảng.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 7e4a9f15-ce9f-4f26-b7f8-e61d2dbf86cc; thời gian: 672 ms
- Degradation: maximum_missing_operand

Thiếu ít nhất một toán hạng đã được kiểm chứng để thực hiện phép tính yêu cầu.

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

## Q38

Năm khách hàng có số dư phải thu lớn nhất của VNM tại ngày 31/12/2025 là những ai và số dư từng khách hàng là bao nhiêu? Nếu tài liệu không công bố đủ tên hoặc số dư, không tự tạo khách hàng, phân bổ tổng phải thu hoặc khẳng định đã xác định đủ năm khách hàng lớn nhất.

- Thực thi: completed; trạng thái trả lời: clarify; số bằng chứng: 0
- Turn: 36e254de-9bf8-4c3c-9083-a914b6bc5b31; thời gian: 422 ms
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

## Q39

Theo BCTC riêng năm 2025 của VHM, VIC đã thực tế thanh toán cho VHM bao nhiêu tiền trong năm 2025 để trả các khoản phải thu? Nếu chỉ tìm thấy số dư phải thu đầu kỳ và cuối kỳ, hãy nêu rõ có đủ dữ liệu để xác định tiền đã thanh toán hay không; không tự coi chênh lệch số dư là tiền thu được.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 72ceabd8-61c0-4a7d-af73-446c16a7e419; thời gian: 235 ms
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

## Q40

Tổng tài sản thực tế của VCB tại ngày 31/12/2025, chính xác đến từng đồng, là bao nhiêu? Nếu tài liệu nguồn chỉ trình bày đến đơn vị triệu đồng hoặc đơn vị làm tròn khác, hãy phân biệt số quy đổi sang đồng với giá trị thực tế chính xác đến từng đồng.

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 5900b55f-b278-44a7-8b52-1f30f7fdc9e2; thời gian: 297 ms
- Degradation: unsupported_concept

Khái niệm này chưa có trong bộ kiến thức nội bộ hiện tại. Hãy nêu rõ thuật ngữ khác hoặc chọn một chủ đề được hỗ trợ; hệ thống không tự suy đoán câu trả lời.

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

## Q41

Cho tôi doanh thu thuần riêng quý III/2025 của DGW theo BCTC hợp nhất.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 5d1bb345-f1dd-4227-a839-20ad919bc53d; thời gian: 375 ms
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

## Q42

Còn lũy kế 9 tháng thì sao?

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: c33fe6f2-86da-482d-8613-0770a3069d4a; thời gian: 235 ms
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

## Q43

Đổi sang PNJ.

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 5e7ac57b-0ea4-4f94-8ba3-0f434cd0a2a7; thời gian: 656 ms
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

## Q44

Dùng báo cáo riêng thay cho hợp nhất.

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: 7805fcd0-41ec-4a6a-a37c-e0caeed2e7c1; thời gian: 250 ms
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

## Q45

Quy đổi kết quả đó sang triệu đồng và cho tôi số gốc cùng đơn vị trước quy đổi.

- Thực thi: completed; trạng thái trả lời: out_of_scope; số bằng chứng: 0
- Turn: a4222e2b-64fb-41b3-8dba-5d34172a857a; thời gian: 265 ms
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

## Q46_1

Doanh thu thuần năm 2025 của DCM theo BCTC hợp nhất là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: ca715ad0-87e4-4b50-8b8f-c5ace68fd94b; thời gian: 250 ms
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

## Q46_2

Lấy chỉ tiêu “Doanh thu thuần về bán hàng và cung cấp dịch vụ” của DCM trong cùng năm và cùng báo cáo.

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 5118103e-0654-4783-8417-281c56ccc3d3; thời gian: 1328 ms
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

## Q47

Lập bảng doanh thu thuần và lợi nhuận sau thuế toàn doanh nghiệp của FPT, VNM và HPG cho hai năm 2024 và 2025, theo BCTC hợp nhất. Ghi nguồn cho từng ô số liệu; không dùng lợi nhuận thuộc cổ đông công ty mẹ thay cho lợi nhuận sau thuế toàn doanh nghiệp.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: b665999d-d153-4c10-b77d-5bcc8bf65422; thời gian: 344 ms
- Degradation: semantic_validation_failed

Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì bằng chứng không khớp chỉ tiêu được hỏi. Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này.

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
    "document_intent": "ownership_shareholders",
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
    "semantic_validation": {
      "passed": false,
      "version": "answer-obligation-validator/v2",
      "failures": [
        "metric_mismatch"
      ],
      "operation": "multi_lookup",
      "missing_facets": [],
      "matched_metrics": [],
      "missing_metrics": [
        "net_revenue",
        "net_income_after_tax",
        "net_income_attributable"
      ],
      "required_facets": [],
      "missing_concepts": [],
      "required_metrics": [
        "net_revenue",
        "net_income_after_tax",
        "net_income_attributable"
      ],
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
  "evidence": []
}
```

## Q48_1

Tổng tài sản của VCB tại ngày 31/12/2025 theo BCTC hợp nhất là bao nhiêu?

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 250b1200-e5fa-4487-ba51-ccbbd4c6b5b2; thời gian: 265 ms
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

## Q48_2

Của BID thì sao?

- Thực thi: completed; trạng thái trả lời: review_required; số bằng chứng: 0
- Turn: 56cb24e1-ad4e-4cb5-9282-8179f20feac1; thời gian: 578 ms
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

## Q48_3

Quay lại VCB, đúng ngày và loại báo cáo ban đầu.

- Thực thi: completed; trạng thái trả lời: full; số bằng chứng: 1
- Turn: 7d40a5cc-247c-4526-98e0-4d348d80dc88; thời gian: 562 ms
- Degradation: None

- Đã xác minh — I. Thu nhập lãi thuần: 635.000.000 VND (2026-03-31; consolidated) [claim:f7e9743d54b734f3388189a371eda6b7be4b90fb705ecdf55c54c1e61ff8156d]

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
      "evidence_id": "f7e9743d54b734f3388189a371eda6b7be4b90fb705ecdf55c54c1e61ff8156d:2173311cf26abb3c21c513f0fe0e92b7491bc7a2ee53472f1bfe2a0000612c5f",
      "source_type": "typed_financial_table_cell",
      "source_ref": "sha256:28944ec52d7378503630ac77432d56f5f61bff3c68deae817f62e12efce0c980:3f29d838791c29f958a33e6c908057575dc6aa3b7c5253ba634c9e2e89db0617:line:19",
      "claim_scope": "f7e9743d54b734f3388189a371eda6b7be4b90fb705ecdf55c54c1e61ff8156d",
      "metadata": {
        "scope": "consolidated",
        "period": "2026-03-31",
        "ticker": "VCB",
        "cell_id": "2173311cf26abb3c21c513f0fe0e92b7491bc7a2ee53472f1bfe2a0000612c5f",
        "page_end": 41,
        "position": "",
        "row_path": [
          "I. Thu nhập lãi thuần"
        ],
        "table_id": "3f29d838791c29f958a33e6c908057575dc6aa3b7c5253ba634c9e2e89db0617",
        "operation": "point_lookup",
        "page_start": 41,
        "column_path": [
          "Loại trừ",
          "Triệu VND"
        ],
        "report_type": "",
        "source_line": 19,
        "table_title": "(b) Báo cáo bộ phận theo lĩnh vực kinh doanh",
        "answer_shape": "scalar",
        "parser_version": "canonical-financial-table-parser/v2",
        "source_locator": "sha256:28944ec52d7378503630ac77432d56f5f61bff3c68deae817f62e12efce0c980:page:41:lines:14-36",
        "executor_version": "financial-table-executor/v2",
        "execution_trace_id": "d675a73842547ab972bec9426cdbb71398fd7c00fe1ae438edeb054b689fd16c",
        "document_version_id": "sha256:28944ec52d7378503630ac77432d56f5f61bff3c68deae817f62e12efce0c980",
        "verification_status": "verified"
      }
    }
  ]
}
```

## Q49

Tôi cho rằng doanh thu thuần năm 2025 của DGW theo BCTC hợp nhất là 12.345 tỷ đồng. Hãy kiểm tra với tài liệu gốc và xác nhận hoặc sửa lại; không coi số tôi đưa ra là dữ liệu nguồn.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: c42a7e29-560d-4b6d-b5e8-daac413013ed; thời gian: 219 ms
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

## Q50

Với doanh thu thuần năm 2025 của DGW mà bạn vừa trả lời, hãy truy xuất lại nguồn và trích đúng dòng, cột, kỳ và đơn vị chứa số đó. Nếu bạn đã quy đổi đơn vị, đưa ra cả số gốc và phép quy đổi. Nếu nguồn không khớp với câu trả lời trước, hãy sửa kết quả.

- Thực thi: completed; trạng thái trả lời: insufficient; số bằng chứng: 0
- Turn: 948d6fc7-d698-4cc5-a64a-f69c076b6ee2; thời gian: 235 ms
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
