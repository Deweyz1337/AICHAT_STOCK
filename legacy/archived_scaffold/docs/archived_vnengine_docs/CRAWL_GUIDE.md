# VNEngine Crawler Guide

## Tổng quan
- Các crawler nằm trong `backend/crawlers/` và chạy trực tiếp bằng Python.
- Cần DB đã migrate và cấu hình trong `.env`.

## Chuẩn bị
```powershell
cd D:\VSCode\VNEngine
.venv\Scripts\Activate.ps1
cd backend
```

## Trình tự crawl khuyến nghị
1. `stock_list.py` - tạo/cập nhật danh sách công ty
2. `stock_info.py` - cập nhật snapshot chỉ số (PE, PB, ROE, ROA, 52w...)
3. `ownership.py` - (tùy chọn) sở hữu, công ty con, cổ đông lớn
4. `daily_candles.py` - OHLCV lịch sử
5. `financial_reports.py` - báo cáo tài chính (CSTC, CDKT, KQKD, LCTT, CTKH)

## Ví dụ chạy nhanh
```powershell
python crawlers/stock_list.py
python crawlers/stock_info.py
python crawlers/daily_candles.py --days 30
python crawlers/financial_reports.py --latest
```

## Cập nhật hàng ngày (gợi ý)
```powershell
python crawlers/stock_info.py
python crawlers/daily_candles.py --days 2
```

## Tùy chọn ICB / i18n (CSV)
Các lệnh này là management commands, chạy trong `backend/`:
```powershell
python manage.py import_icb_hierarchy
python manage.py map_company_icb
python manage.py import_icb_i18n
python manage.py import_company_i18n
```

## Ghi chú
- `daily_candles.py` hỗ trợ `--days` hoặc `--full-history`.
- `ownership.py` hỗ trợ `--ticker <CODE>` để crawl một mã.
- `financial_reports.py` có các tùy chọn `--type`, `--term`, `--tickers`, `--from-ticker`, `--latest`.

