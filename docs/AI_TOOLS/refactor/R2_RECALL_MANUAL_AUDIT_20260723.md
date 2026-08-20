# R2 Manual Audit — 28 Dense Recall Failures

> Generated 2026-07-23T14:17:31.917526+00:00. Owner-authorized manual audit of simulation artifacts; this does not promote acceptance or production serving.

## Kết luận

- `judgment_anchor_error`: **9** cases. Trang nhãn nằm ngoài báo cáo chính thức.
- `incomplete_multi_page_judgment`: **18** cases. Câu hỏi rộng nhưng benchmark chỉ chấp nhận một trang.
- `fixed_by_query_policy_v2`: **1** case. Nhãn đúng và bounded query variants đã đưa evidence vào top-30.
- Sau correction: **28/28** case có formal evidence trong top-30; toàn bộ 316 development queries đạt candidate Recall@30 **0.958861**.

## Bảng audit

| # | Query | Loại | Trang nhãn | Phân loại | Ưu tiên | Hành động |
|---:|---|---|---:|---|:---:|---|
| 1 | `BAF 2024-12-31` | `balance_sheet` | 8 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 2 | `BMP 2024-12-31` | `balance_sheet` | 7 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 3 | `BVH 2025-12-31` | `balance_sheet` | 11 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 4 | `CII 2025-12-31` | `balance_sheet` | 7 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 5 | `CII 2026-03-31` | `balance_sheet` | 4 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 6 | `CTD 2025-09-30` | `balance_sheet` | 5 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 7 | `CTS 2025-12-31` | `cash_flow` | 2 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 8 | `DXG 2024-12-31` | `cash_flow` | 14 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 9 | `DXS 2024-12-31` | `cash_flow` | 17 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 10 | `DXS 2025-12-31` | `balance_sheet` | 12 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 11 | `HAG 2026-03-31` | `cash_flow` | 11 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 12 | `HPG 2024-12-31` | `cash_flow` | 3 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 13 | `MSN 2025-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 14 | `NLG 2026-03-31` | `balance_sheet` | 3 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 15 | `NT2 2026-03-31` | `cash_flow` | 11 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 16 | `NVL 2025-12-31` | `balance_sheet` | 13 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 17 | `PVD 2025-12-31` | `income_statement` | 9 | `fixed_by_query_policy_v2` | P2 | Keep bounded query variants; validate again after reranking. |
| 18 | `REE 2024-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 19 | `REE 2025-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 20 | `SSB 2026-03-31` | `cash_flow` | 11 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 21 | `SSI 2024-12-31` | `income_statement` | 16 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 22 | `VCB 2026-03-31` | `balance_sheet` | 43 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 23 | `VCI 2024-12-31` | `income_statement` | 13 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 24 | `VIC 2024-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 25 | `VIX 2026-03-31` | `cash_flow` | 5 | `judgment_anchor_error` | P1 | Use the owner-authorized formal statement pages from the override contract. |
| 26 | `VPI 2025-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 27 | `VSC 2024-12-31` | `balance_sheet` | 10 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |
| 28 | `VSC 2025-12-31` | `balance_sheet` | 9 | `incomplete_multi_page_judgment` | P1 | Use all contiguous formal statement pages from the override contract. |

## Quyết định xử lý

1. Dùng override contract để sửa 27 judgment sai phạm vi hoặc thiếu trang; giữ nguyên benchmark simulation gốc làm provenance.
2. Giữ bounded multi-query policy: mỗi tiêu đề thay thế được encode độc lập rồi hợp nhất bằng best channel score, tránh pha loãng một embedding.
3. Không re-embed BMP/MSN: chunk của cả hai đã có heading, section và nội dung bảng đúng; lỗi nằm ở judgment/ranking.
4. Sau audit, cả 28/28 case đều có formal evidence trong candidate union top-30; bước tiếp theo là đánh giá reranker trên benchmark đã sửa.

## Không nên làm

- Không tăng model/reranker để chữa nhãn sai.
- Không dùng output của LLM để sửa judgment.
- Không sửa dữ liệu nguồn hoặc production DB từ report simulation này.

## Chi tiết bằng chứng

### 1. `batch-01-baf-2024-12-31-d39e058842f2-2`

- Query: Tình hình tài chính của BAF tại ngày 2024-12-31 như thế nào?
- Source: `BAF__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `8`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 8-10 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 2. `batch-01-bmp-2024-12-31-9c966faccb41-2`

- Query: Tình hình tài chính của BMP tại ngày 2024-12-31 như thế nào?
- Source: `BMP__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `7`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 7-10 are the four-page consolidated balance sheet. A broad financial-position query must not treat pages 8-10 as false positives.
- Action: Use all contiguous formal statement pages from the override contract.

### 3. `batch-01-bvh-2025-12-31-8b9ba48f1d17-2`

- Query: Tình hình tài chính của BVH tại ngày 2025-12-31 như thế nào?
- Source: `BVH__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `11`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 10-13 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 4. `batch-02-cii-2025-12-31-2272a323b339-2`

- Query: Tình hình tài chính của CII tại ngày 2025-12-31 như thế nào?
- Source: `CII__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `7`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 7-9 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 5. `batch-02-cii-2026-03-31-3670d367c500-2`

- Query: Tình hình tài chính của CII tại ngày 2026-03-31 như thế nào?
- Source: `CII__2026-03-31__HN__QUARTERLY.md`, labeled page `4`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 4-6 are the contiguous formal consolidated financial-position statement.
- Action: Use all contiguous formal statement pages from the override contract.

### 6. `batch-02-ctd-2025-09-30-130133895cec-2`

- Query: Tình hình tài chính của CTD tại ngày 2025-09-30 như thế nào?
- Source: `CTD__2025-09-30__HN__QUARTERLY.md`, labeled page `5`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 4-7 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 7. `batch-02-cts-2025-12-31-8718cf975ae5-1`

- Query: Dòng tiền của CTS trong năm kết thúc ngày 2025-12-31 như thế nào?
- Source: `CTS__2025-12-31__SINGLE__ANNUAL_AUDITED.md`, labeled page `2`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 13-15 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ (Mẫu B03b-CTCK); page 2 is the table of contents.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 8. `batch-03-dxg-2024-12-31-a91b6eaff2b2-2`

- Query: Dòng tiền của DXG trong năm kết thúc ngày 2024-12-31 như thế nào?
- Source: `DXG__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `14`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 12-13 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT; page 14 starts the financial-statement notes.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 9. `batch-03-dxs-2024-12-31-43eabb028583-2`

- Query: Dòng tiền của DXS trong năm kết thúc ngày 2024-12-31 như thế nào?
- Source: `DXS__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `17`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 15-16 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT; page 17 starts the financial-statement notes.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 10. `batch-03-dxs-2025-12-31-2e7a93e1c7f2-2`

- Query: Tình hình tài chính của DXS tại ngày 2025-12-31 như thế nào?
- Source: `DXS__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `12`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 12-14 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 11. `batch-04-hag-2026-03-31-28c6453d35d2-1`

- Query: Dòng tiền của HAG trong quý kết thúc ngày 2026-03-31 như thế nào?
- Source: `HAG__2026-03-31__HN__QUARTERLY.md`, labeled page `11`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 9-10 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT GIỮA NIÊN ĐỘ; page 11 starts the notes.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 12. `batch-05-hpg-2024-12-31-062d424c9698-1`

- Query: Dòng tiền của HPG trong năm kết thúc ngày 2024-12-31 như thế nào?
- Source: `HPG__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `3`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 13-14 carry the consolidated cash-flow statement; page 3 is the board report.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 13. `batch-06-msn-2025-12-31-103e0e4441e4-2`

- Query: Tình hình tài chính của MSN tại ngày 2025-12-31 như thế nào?
- Source: `MSN__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-12 are the four-page consolidated balance sheet. Pages 10-12 are relevant to the same broad financial-position query.
- Action: Use all contiguous formal statement pages from the override contract.

### 14. `batch-06-nlg-2026-03-31-9ca49d98aa2f-2`

- Query: Tình hình tài chính của NLG tại ngày 2026-03-31 như thế nào?
- Source: `NLG__2026-03-31__HN__QUARTERLY.md`, labeled page `3`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 3-5 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 15. `batch-06-nt2-2026-03-31-fa512854e95a-2`

- Query: Dòng tiền của NT2 trong quý kết thúc ngày 2026-03-31 như thế nào?
- Source: `NT2__2026-03-31__SINGLE__QUARTERLY.md`, labeled page `11`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 9-10 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ and its continuation; page 11 starts the notes.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 16. `batch-06-nvl-2025-12-31-67417db953c9-2`

- Query: Tình hình tài chính của NVL tại ngày 2025-12-31 như thế nào?
- Source: `NVL__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `13`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 13-16 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 17. `batch-07-pvd-2025-12-31-41f91c51ec1e-1`

- Query: Kết quả kinh doanh của PVD trong năm kết thúc ngày 2025-12-31 như thế nào?
- Source: `PVD__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **fixed_by_query_policy_v2** (P2)
- Root cause: `bounded_statement_title_query_variant`
- Alias candidate recovered: `True`
- Evidence: The original page label is valid and the audited v2 candidate pool recovers it.
- Action: Keep bounded query variants; validate again after reranking.

### 18. `batch-07-ree-2024-12-31-3e8a44b0c871-2`

- Query: Tình hình tài chính của REE tại ngày 2024-12-31 như thế nào?
- Source: `REE__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-11 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 19. `batch-07-ree-2025-12-31-43bf5ce1be84-1`

- Query: Tình hình tài chính của REE tại ngày 2025-12-31 như thế nào?
- Source: `REE__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-11 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 20. `batch-08-ssb-2026-03-31-830575700763-2`

- Query: Dòng tiền của SSB trong quý kết thúc ngày 2026-03-31 như thế nào?
- Source: `SSB__2026-03-31__HN__QUARTERLY.md`, labeled page `11`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 9-10 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT GIỮA NIÊN ĐỘ; page 11 starts the notes.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 21. `batch-08-ssi-2024-12-31-6b4065d5cb71-1`

- Query: Kết quả kinh doanh của SSI trong năm kết thúc ngày 2024-12-31 như thế nào?
- Source: `SSI__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `16`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 16-18 are the contiguous formal consolidated results statement.
- Action: Use all contiguous formal statement pages from the override contract.

### 22. `batch-09-vcb-2026-03-31-28944ec52d73-2`

- Query: Tình hình tài chính của VCB tại ngày 2026-03-31 như thế nào?
- Source: `VCB__2026-03-31__HN__QUARTERLY.md`, labeled page `43`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 5-7 are the formal consolidated financial-position statement; page 43 is a note table.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 23. `batch-09-vci-2024-12-31-14ec9d059626-1`

- Query: Kết quả kinh doanh của VCI trong năm kết thúc ngày 2024-12-31 như thế nào?
- Source: `VCI__2024-12-31__SINGLE__ANNUAL_AUDITED.md`, labeled page `13`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 13-15 are the contiguous formal securities-company results statement.
- Action: Use all contiguous formal statement pages from the override contract.

### 24. `batch-09-vic-2024-12-31-3cbeac5725d5-2`

- Query: Tình hình tài chính của VIC tại ngày 2024-12-31 như thế nào?
- Source: `VIC__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-12 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 25. `batch-10-vix-2026-03-31-0fe227276104-1`

- Query: Dòng tiền của VIX trong quý kết thúc ngày 2026-03-31 như thế nào?
- Source: `VIX__2026-03-31__SINGLE__QUARTERLY.md`, labeled page `5`
- Disposition: **judgment_anchor_error** (P1)
- Root cause: `benchmark_anchor_outside_formal_statement`
- Alias candidate recovered: `True`
- Evidence: Pages 16-17 carry BÁO CÁO LƯU CHUYỂN TIỀN TỆ and page 18 carries the customer brokerage/entrustment cash-flow section; page 5 is the table of contents.
- Action: Use the owner-authorized formal statement pages from the override contract.

### 26. `batch-10-vpi-2025-12-31-5ee9ff53399e-2`

- Query: Tình hình tài chính của VPI tại ngày 2025-12-31 như thế nào?
- Source: `VPI__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-12 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 27. `batch-10-vsc-2024-12-31-7d348dc67015-2`

- Query: Tình hình tài chính của VSC tại ngày 2024-12-31 như thế nào?
- Source: `VSC__2024-12-31__HN__ANNUAL_AUDITED.md`, labeled page `10`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 10-11 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.

### 28. `batch-10-vsc-2025-12-31-02a3ca63035b-2`

- Query: Tình hình tài chính của VSC tại ngày 2025-12-31 như thế nào?
- Source: `VSC__2025-12-31__HN__ANNUAL_AUDITED.md`, labeled page `9`
- Disposition: **incomplete_multi_page_judgment** (P1)
- Root cause: `benchmark_scope_covered_only_one_statement_page`
- Alias candidate recovered: `True`
- Evidence: Pages 9-10 are the contiguous formal consolidated balance sheet.
- Action: Use all contiguous formal statement pages from the override contract.
