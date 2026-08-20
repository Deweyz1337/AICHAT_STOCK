# Hướng dẫn crawl báo cáo tài chính theo ticker

## Chuẩn bị
- Mở PowerShell tại repo.
- Kích hoạt môi trường và vào `backend`:
  ```powershell
  cd D:\VSCode\VNEngine
  .venv\Scripts\Activate.ps1
  cd backend
  ```

## Lệnh cơ bản
```powershell
python crawlers/financial_reports.py
```
Crawl toàn bộ công ty active, cả năm và quý, cho 5 loại báo cáo: CSTC, CDKT, KQKD, LCTT, CTKH.

## Tùy chọn thường dùng
- Bắt đầu từ một ticker (theo thứ tự tăng dần):
  ```powershell
  python crawlers/financial_reports.py --from-ticker SGB
  ```
- Chỉ dữ liệu quý:
  ```powershell
  python crawlers/financial_reports.py --term 2
  ```
- Chỉ dữ liệu năm:
  ```powershell
  python crawlers/financial_reports.py --term 1
  ```
- Chỉ một loại báo cáo (ví dụ LCTT):
  ```powershell
  python crawlers/financial_reports.py --type LCTT
  ```
- Chỉ một số ticker cụ thể:
  ```powershell
  python crawlers/financial_reports.py --tickers ACB,VNM,VIC
  ```
- Chỉ crawl kỳ mới nhất cho mỗi loại/term:
  ```powershell
  python crawlers/financial_reports.py --latest
  ```

## Lưu ý
- `--from-ticker` không áp dụng khi dùng `--tickers`.
- `--term`: 0= cả năm & quý (mặc định), 1= năm, 2= quý.
- Mặc định chạy song song 30 requests; có thể mất thời gian với tập lớn.

