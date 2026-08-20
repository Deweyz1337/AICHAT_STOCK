# Data Analysis Scripts Guide

Tài liệu này hướng dẫn cách sử dụng các công cụ phân tích dữ liệu chuyên sâu nằm trong thư mục `scripts/analysis/`.

## 1. Báo cáo Thiếu Chỉ tiêu Tài chính (Missing Norms Report)

**File:** `scripts/analysis/missing_norms_report.py`

### Mục đích

Script này phân tích độ bao phủ dữ liệu (data coverage) của toàn bộ các mã chứng khoán trong database. Điểm khác biệt là nó tự động đối chiếu các chỉ tiêu (metrics) cần có để tính điểm sức khỏe tài chính dựa trên file cấu hình:
- `docs/health_scoring/final_financial_health_scoring_config_vn.json`

Quá trình quét sẽ:
1. Đọc tất cả các chỉ tiêu tài chính yêu cầu từ config.
2. Nối (map) các chỉ tiêu đó với các Record trong database `ReportNormDefinition` (hỗ trợ cả exact match chữ và ID fallback).
3. Rà soát từng công ty (`Company`), với mọi kỳ báo cáo cần thiết (từ năm 2023, 2024...).
4. Chép ra các chỉ tiêu bị **THIẾU** (không có data trong bảng `FinancialReportData`).

### Cách chạy

Đảm bảo bạn đang đứng ở thư mục gốc của project, và *tốt nhất* là nên kích hoạt virtual environment:
```bash
# Windows
.\.venv\Scripts\Activate.ps1
# Mac/Linux
source .venv/bin/activate

# Chạy script phân tích
python scripts/analysis/missing_norms_report.py
```

### Kết quả đầu ra (Output)

Script sẽ tự động sinh ra file JSON cho từng năm ở thư mục hiện tại theo định dạng `missing_norms_detail_<YEAR>.json` (Ví dụ: `missing_norms_detail_2023.json`, `missing_norms_detail_2024.json`).

Cấu trúc file JSON kết quả:
```json
{
  "AAA": {
    "missing_metrics": [
      {
        "metric_name": "Lợi nhuận Kế toán Trước Thuế",
        "missing_in_reports": {
          "KQKD": [
            "2023 Quý 1",
            "2023 Quý 2"
          ]
        }
      }
    ],
    "total_missing": 1,
    "missing_periods": 2
  }
}
```

Các thông tin này cực kỳ hữu ích để đội Data/Backend rà soát lại nguồn lấy báo cáo hoặc crawler (xem có mã ID nào của KB API đổi không, hoặc do công ty chưa công bố).

---
*Ghi chú: Nếu cần bổ sung thêm script phân tích, hãy đặt vào cùng thư mục `scripts/analysis/` và thêm document hướng dẫn vào file này.*
