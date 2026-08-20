# Test Case Gap Explanation

## Mục tiêu tài liệu
File này giải thích rõ các test case còn thiếu sau khi rà code + test hiện tại.
Mỗi case có:
- Rủi ro nếu không test
- Ví dụ input/request cụ thể
- Kỳ vọng đầu ra
- Nơi nên đặt test

## Trạng thái hiện tại
- Đã chạy test backend: `107/107` pass.
- Vẫn còn khoảng trống coverage ở các nhánh lỗi, edge case và contract giữa frontend/backend.

## Case ưu tiên cao

### 1) `companies/daily-candles`: validate `limit` không hợp lệ
- Vấn đề:
  - Endpoint parse `limit` bằng `int(...)` trực tiếp.
  - Input kiểu `limit=abc` có thể gây lỗi 500.
- Request ví dụ:
  - `GET /api/v1/companies/VNM/daily-candles/?limit=abc`
  - `GET /api/v1/companies/VNM/daily-candles/?limit=-1`
  - `GET /api/v1/companies/VNM/daily-candles/?limit=0`
- Kỳ vọng:
  - Không 500.
  - Trả `400` với thông báo lỗi rõ ràng, hoặc fallback về limit mặc định (nhưng phải thống nhất).
- Nơi test:
  - `backend/companies/tests.py`
  - Gợi ý tên: `test_daily_candles_invalid_limit_returns_400`

### 2) `companies/ownership-data`: ngày snapshot có thể sai
- Vấn đề:
  - `subsidiaries_date/shareholders_date/ownership_date` đang lấy từ record đầu tiên theo `-ownership_ratio`, không phải report date mới nhất.
- Dữ liệu ví dụ:
  - Bản ghi A: ratio cao hơn nhưng `report_date` cũ.
  - Bản ghi B: ratio thấp hơn nhưng `report_date` mới hơn.
- Kỳ vọng:
  - `*_date` trả về ngày mới nhất của từng nhóm dữ liệu.
- Nơi test:
  - `backend/companies/tests.py`
  - Gợi ý tên: `test_ownership_dates_use_latest_report_date_not_top_ratio`

### 3) `financials/reports`: `term_type` không hợp lệ
- Vấn đề:
  - `term_type=int(term_type)` không guard input xấu.
  - `term_type=abc` có thể gây 500.
- Request ví dụ:
  - `GET /api/v1/financials/reports/?ticker=VNM&type=CDKT&term_type=abc`
- Kỳ vọng:
  - Trả `400`, không 500.
- Nơi test:
  - `backend/financials/tests.py`
  - Gợi ý tên: `test_invalid_term_type_returns_400`

### 4) `stocks/overview`: thiếu coverage cho filter/order chính
- Vấn đề:
  - Chưa test đầy đủ các filter range và sort custom nulls-last.
- Request ví dụ:
  - `?pe_ratio_min=10&pe_ratio_max=20`
  - `?exchange__in=HOSE,HNX`
  - `?ordering=stock_info__pe_ratio`
- Kỳ vọng:
  - Kết quả lọc đúng min/max.
  - `exchange__in` trả đúng tập.
  - Các giá trị `NULL` nằm cuối danh sách ở cả sort tăng/giảm.
- Nơi test:
  - `backend/companies/tests.py`
  - Gợi ý tên:
    - `test_stock_overview_filter_pe_range`
    - `test_stock_overview_filter_exchange_in`
    - `test_stock_overview_ordering_nulls_last`

### 5) Contract FE/BE cho filter params (rủi ro mismatch)
- Vấn đề:
  - Frontend gửi các key legacy như `sector__code/industry__code`, backend stocks overview filter hiện theo ICB fields.
  - Dễ tạo tình trạng filter “bấm nhưng không có tác dụng”.
- Kỳ vọng:
  - Có test chứng minh param nào được hỗ trợ thật.
  - Frontend chỉ gửi đúng param mà backend hiểu.
- Nơi test:
  - Backend integration test: `backend/companies/tests.py`
  - Frontend unit test hooks: `frontend/src/lib/hooks/useStocks.ts`
  - Gợi ý tên:
    - `test_stock_overview_ignores_unsupported_legacy_filter_keys`
    - `buildAPIParams_uses_icb_and_range_filters_only`

## Case ưu tiên trung bình

### 6) ICB level 2-5 endpoints và filter theo parent
- Vấn đề:
  - Mới test `icb-level1`, chưa cover `icb-level2..5` + parent filter.
- Request ví dụ:
  - `/api/v1/icb-level2/?icb_level1=<id>`
  - `/api/v1/icb-level3/?icb_level2=<id>`
- Kỳ vọng:
  - Trả đúng tập con theo parent.
  - Không pagination (theo thiết kế reference data).
- Nơi test: `backend/companies/tests.py`

### 7) Backward-compatible routes `sectors`, `industries`
- Vấn đề:
  - Có route alias nhưng chưa test regression.
- Request ví dụ:
  - `/api/v1/sectors/`
  - `/api/v1/industries/`
- Kỳ vọng:
  - Trả schema/tập dữ liệu tương thích endpoint gốc.
- Nơi test: `backend/companies/tests.py`

### 8) Company detail serializer: fallback và computed fields
- Vấn đề:
  - Chưa test rõ các nhánh:
    - `current_price` lấy từ `stock_info.last_price`
    - fallback qua candle mới nhất khi thiếu `last_price`
    - `market_cap_formatted`
- Kỳ vọng:
  - Giá và field tính toán đúng theo thứ tự ưu tiên.
- Nơi test: `backend/companies/tests.py`

### 9) Financial serializer history map (`value1..value4`)
- Vấn đề:
  - Logic ghép 4 kỳ có nhiều nhánh, chưa có test đủ sâu.
- Kỳ vọng:
  - `value1..value4` map đúng kỳ theo thứ tự đã định.
  - `scaled_values` nhất quán với `display_unit`.
- Nơi test: `backend/financials/tests.py`

### 10) Market filters còn thiếu nhánh (`date exact`, `company`, `page_size`)
- Vấn đề:
  - Test hiện tại chưa cover đủ toàn bộ filter parameters.
- Kỳ vọng:
  - Filter theo `date` exact đúng.
  - Filter theo `company` id đúng.
  - `page_size` tuân thủ giới hạn pagination.
- Nơi test: `backend/market/tests.py`

### 11) Health-check lỗi DB + custom exception envelope
- Vấn đề:
  - Mới test đường happy path.
- Kỳ vọng:
  - Khi DB lỗi, `health` trả `503`.
  - Error response theo format thống nhất từ custom exception handler.
- Nơi test: `backend/core/tests.py`

## Case ưu tiên thấp

### 12) Model tests cho `Tag`/`Article`
- Vấn đề:
  - Chưa test:
    - slug auto-generate
    - unique `source_url`
    - helper methods `get_related_companies/get_company_tickers`
- Nơi test: `backend/companies/tests.py`

### 13) Management command/crawler unit tests
- Vấn đề:
  - Command/crawler chứa nhiều logic parse/map dữ liệu nhưng chưa có test.
- Nơi test:
  - `backend/core/management/commands/fetch_rates.py`
  - `backend/companies/management/commands/calculate_metrics.py`
  - `backend/crawlers/*.py`

### 14) Frontend hiện chưa có test files
- Vấn đề:
  - Chưa có unit test cho hooks/utils quan trọng.
- Ưu tiên test:
  - `useDailyCandles` (pagination load more, error path)
  - `useFinancialReports` (BCTT grouping, paginated response)
  - `aggregateCandles` (grouping logic 1W/1M/3M/1Y)

## Thứ tự triển khai đề xuất
1. Case 1, 2, 3, 4, 5 (ngăn lỗi production và mismatch FE/BE).
2. Case 6, 7, 8, 9, 10, 11 (ổn định API behavior).
3. Case 12, 13, 14 (nâng coverage dài hạn).

