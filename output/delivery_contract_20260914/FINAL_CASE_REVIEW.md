# Final case review — delivery acceptance

Ngày 14/09/2026. Đây là bản đọc độc lập các snapshot đã lưu sau khi bản sản phẩm được đóng băng. Không sửa scorer, gold hoặc code sau khi chạy; ba ca withheld không được dùng để điều chỉnh sản phẩm.

## Quy tắc bằng chứng

Bản chấm frozen yêu cầu catalog ID và câu hỏi trong request lưu trùng khớp byte-for-byte. Turn ID mới chỉ là bằng chứng truy vết; không thay bằng turn lịch sử. `known_as_of=null` là đầu vào của lượt không cutoff. Các ca review không có fixture mapping không được đưa vào mẫu số số học. Source unavailable và lỗi render được báo riêng, không suy thành lỗi nội dung.

| Tập | Bằng chứng | Kết quả định lượng |
|---|---|---|
| Historical/before | [evaluation/before/acceptance_audit.md](evaluation/before/acceptance_audit.md), [before](before) | 3 turn lịch sử; giữ riêng làm baseline, không dùng làm fresh pass |
| Final live v2 | [evaluation/live_final_v2/acceptance_live.md](evaluation/live_final_v2/acceptance_live.md), [live_final_v2/summary.json](live_final_v2/summary.json) | 10/10 artifact match; 4 numerical, 6 semantic review; 16/17 component; 0 source-unavailable/render-failure |
| Withheld post-freeze | [evaluation/withheld_final/acceptance_live.md](evaluation/withheld_final/acceptance_live.md), [withheld_final/summary.json](withheld_final/summary.json) | 3/3 artifact match; script chủ ý 0 numerical denominator vì không có fixture mapping; chấm thủ công theo gold withheld bên dưới |

## Final live v2 — 10 ca

| Ca / turn | Loại | Quan sát | Adjudication |
|---|---|---|---|
| Q321 | numerical | `full`, 6/6; kết quả 151,28%, công thức, hai toán hạng và nguồn | **Đạt** |
| Q322 | numerical | `partial`, nhưng 4/4 thành phần nội dung hiện diện; planner thêm nghĩa vụ tài liệu/source-citation không có trong mục tiêu gốc | **Trượt trạng thái; partial giả**. Đây là lỗi quyết định công bố, không phải thiếu nội dung số học |
| Q323 | semantic review | Câu dùng “doanh thu” nên `net_revenue` và `operating_revenue` chưa thể coi là cùng gold; output không có claim số | **Không chấm số**; cần adjudication ngữ nghĩa |
| Q324 | semantic review | Prompt cho phép không nêu công thức; kết quả, hai toán hạng và nguồn có mặt, nhưng nghĩa vụ nguồn phụ làm trạng thái `partial` | **Review; partial giả**, không coi thiếu công thức là lỗi |
| Q325 | numerical | `full`, 5/5; tăng trưởng HDC và phần giải thích ROE tách đúng mục tiêu | **Đạt** |
| Q326 | semantic review | Tăng trưởng có mặt; mục tiêu gross-profit riêng không có kết quả và nêu giới hạn thiếu operand | **Review; thiếu mục tiêu thật**. Không so sánh với số gross-profit synthetic |
| Q327 | numerical | `insufficient`, 1/2 gap theo gold; câu trả lời có câu thiếu hai số để tính và câu thiếu tuyên bố giải trình, nhưng câu đầu không nói rõ thiếu hai kỳ/mức thay đổi | **Trượt frozen gold**. Ghi nhận thủ công rằng output không im lặng về phép tính; thiếu ở đây là độ cụ thể của gap, không được nâng tự động thành đạt |
| Q328 | semantic review | Lookup/reference role phụ thuộc mức đầy đủ của nguồn; không có “Dữ liệu tham khảo” trong output | **Review**; không ép lỗi reference khi ca điều kiện không có gold số |
| Q331 | semantic review | Không có claim/source đủ để đối chiếu | **Không chấm số** |
| Q332 | semantic review | Hai khối tham chiếu lặp và completeness chưa được chứng minh | **Review**; không quy thành wrong-merge |

Các metric tự động của 4 ca numerical là `required_components=16/17`, `false_full=0/4`, `wrong_merge=0/0` (không có control distinct-fact đủ điều kiện), `duplicate_fact=0/1`, `missing_gaps=1/1`, `duplicate_gaps=0/1`, `extra_unmapped_limitations=1/4`. State runtime là `2 full / 4 partial / 4 insufficient`; có một planner timeout. Bộ metric không chứa partial giả, nên manual review ghi nhận riêng **Q322 và Q324 = 2 false-partial observations**. Tỷ lệ 16/17 không phải tỷ lệ nghiệm thu sản phẩm.

## Withheld post-freeze — gold độc lập

Gold: [delivery_acceptance_withheld_20260914.gold.json](../../scripts/fixtures/delivery_acceptance_withheld_20260914.gold.json). Snapshot: [Q401](withheld_final/Q401.json), [Q402](withheld_final/Q402.json), [Q403](withheld_final/Q403.json). Các turn mới lần lượt là `745d2b44-7078-406e-a696-2900551711da`, `d1a8f5f8-13ef-4173-a824-7f411b0de7d2`, và `fa99f2d1-b0ad-44a2-9fe6-b710e315b11f`.

| Ca | Gold và bằng chứng đã lưu | Verdict nghiệm thu |
|---|---|---|
| Q401 | Có kết quả 151,28%, đúng công thức `(248696847347 - 98970808366) / 98970808366 × 100`, hai operand và 2 evidence/cell receipts. Final answer vẫn `partial` vì thêm nghĩa vụ `semantic-2` không có trong câu hỏi. | **Trượt** — đủ 4/4 nội dung nhưng trạng thái công bố sai (partial giả) |
| Q402 | Hiển thị đúng một giá trị DGW 2025 và không tự suy diễn tăng/giảm. Không có câu “đây là số liệu tham khảo”; output chỉ có 1 evidence ID/cell receipt trong khi gold yêu cầu giữ 2 receipt. R1/R2 cùng cell không được đếm thành hai tài liệu độc lập. | **Trượt** — mất reference wording và chưa chứng minh đủ hai receipt; đây là fail thật trong tập withheld |
| Q403 | `full`; có kết quả, công thức, hai operand, nguồn HDC và giáo dục ROE (định nghĩa, công thức, cách đọc, lưu ý). | **Đạt** |

Withheld đạt **1/3 ca trọn yêu cầu**, nên điều kiện nghiệm thu nhóm vẫn **chưa đạt**. Ba kết quả này được chạy sau freeze và không được dùng để sửa code, scorer hoặc gold. Kênh snapshot/history/SSE của 10 ca live và 3 ca withheld đều nhất quán 13/13; tính nhất quán kênh không thay thế chấm đủ nghĩa vụ người dùng.

## Hash và lệnh tái lập đọc-only

- Frozen base fixture: `F15C14524B40978876F50F8FF9D960FA56679279993DEB9F8C871F88149FBF79`.
- No-cutoff catalog: `BACD4F77D26FF752B787D7299703731E1CEF0D30568E0D4AACBAB298ED3396E5`.
- Withheld catalog: `D6993EEF75798B8A3E9A66CED7C8841342E97D0B0035E81EE2A523D48413A513`.
- Withheld gold: `51FC212CE8126EB19A63A3E05480A98A1967B1494D718CE75E5F1781B536B18B`.
- Frozen live evaluator: `DA41B619784F80EB397D8465A168F887F77BF6CEA08150E3BEC5AEE936B314DE`.
- v2 report JSON: `61AA1B32986CDCF07DD2395EEC6A0D3FABE2DDECDEF560855C1D6EE9AE724C5F`.
- Withheld report JSON: `F64694DD1504E53545075068AAD23E63C30D6EAD671694D7C1C558D3B7502E69`.

```text
.\\.venv\\Scripts\\python.exe scripts\\audit_delivery_acceptance_live.py --catalog scripts\\fixtures\\delivery_acceptance_live_catalog_no_cutoff.v1.jsonl --live-dir output\\delivery_contract_20260914\\live_final_v2 --output-dir output\\delivery_contract_20260914\\evaluation\\live_final_v2
.\\.venv\\Scripts\\python.exe scripts\\audit_delivery_acceptance_live.py --catalog scripts\\fixtures\\delivery_acceptance_withheld_20260914.v1.jsonl --live-dir output\\delivery_contract_20260914\\withheld_final --output-dir output\\delivery_contract_20260914\\evaluation\\withheld_final
```
