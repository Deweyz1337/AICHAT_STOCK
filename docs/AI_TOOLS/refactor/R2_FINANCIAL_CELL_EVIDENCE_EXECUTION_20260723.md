# R2 Financial Cell Evidence — execution record

Ngày: 2026-07-23

Trạng thái: development gates đạt; chưa đủ điều kiện promotion
Phạm vi: bảng nhỏ trong thuyết minh BCTC, không thay thế structured financial
statements và không tạo Graph claim.

## 1. Mục tiêu nghiệp vụ

R2 phải trả lời được câu hỏi: khoản mục X của doanh nghiệp Y tại kỳ Z là bao
nhiêu, nằm ở bảng và trang nào?

Evidence bắt buộc đi theo chuỗi:

```text
Document version
  -> page/source line
  -> note/table group
  -> row path
  -> column path/period
  -> raw value
  -> normalized value/sign/unit
  -> exact source citation
```

LLM không được tự tính lại, tự suy đoán đơn vị, tự chọn kỳ hoặc tạo citation.
Planner và retriever chỉ tạo candidate; deterministic selector quyết định cell
evidence. Evidence mơ hồ hoặc thiếu unit phải fail closed.

## 2. Toàn bộ đầu việc và trạng thái

| # | Đầu việc | Trạng thái | Kết quả/điều kiện |
|---:|---|---|---|
| 1 | Khóa contract Cell Evidence v1 | Hoàn thành | JSON Schema + versioned dataclass |
| 2 | Parse Markdown table thành row/column grid | Hoàn thành | Giữ raw row và source line |
| 3 | Chuẩn hóa period, raw value, sign và multiplier | Hoàn thành development | Parentheses âm, dấu phân cách VN, nghìn/triệu/tỷ |
| 4 | Sửa unit provenance | Hoàn thành development | Không coi period/prose/denomination là measurement scale |
| 5 | Query planner v1 | Hoàn thành development | lookup, comparison, composition, source trace, analysis input |
| 6 | Deterministic cell selector v1 | Hoàn thành development | title -> row -> period -> numeric/unit evidence |
| 7 | Chống nhầm row/title/period | Hoàn thành | topic split, surface-match rồi mới folded-match |
| 8 | Development benchmark | Hoàn thành draft | 180 positive, 60 negative, 24 báo cáo, 4 profiles |
| 9 | Sealed holdout | Hoàn thành chuẩn bị | 60 cases; chưa chạy |
| 10 | Automated evaluator và hard gates | Hoàn thành | Development đạt toàn bộ automated gates |
| 11 | Regression tests | Hoàn thành | 96/96 `ai_knowledge` tests pass |
| 12 | Hai packet review độc lập | Hoàn thành chuẩn bị | 180 cases/reviewer, immutable hash |
| 13 | Hai người review độc lập | Chờ con người | Codex không tự gắn nhãn human-approved |
| 14 | Adjudication disagreement | Chờ #13 | Sửa mọi sai khác source/evidence |
| 15 | Freeze benchmark/candidate/threshold | Chờ #13–14 | Sau freeze mới mở holdout |
| 16 | Chạy holdout đúng một lần | Bị khóa có chủ ý | Không mở trong development |
| 17 | BGE-M3 shadow trên broad investor UAT | Chờ human gate | Không dùng dense để làm đẹp source-derived benchmark |
| 18 | Nối serving/chat answer composer | Chưa làm | Composer chỉ verbalize verified evidence |
| 19 | Full VN100 re-index | Chưa làm | Atomic generation, có rollback |
| 20 | Graph candidate extraction | Thuộc R3 | Chỉ nhận verified cell evidence |

## 3. Development result hiện tại

| Metric | Kết quả | Gate |
|---|---:|---:|
| Lexical table Hit@1 | 90,00% | diagnostic |
| Lexical table Hit@5 | 99,44% | diagnostic |
| Structured table Hit@1 | 94,44% | diagnostic |
| Structured table Hit@5 | 100% | >= 95% |
| Structured Recall@30 | 100% | >= 99% |
| Selection ready | 100% | diagnostic |
| Exact cell match | 100% | >= 98% |
| Period/value/sign/unit/citation field accuracy | 100% | 100% |
| Negative abstention | 100% | 100% |
| Holdout sealed | Có | bắt buộc |
| Independent human review | Chưa | bắt buộc trước promotion |

Không được diễn giải bảng trên là production accuracy. Expected evidence hiện
được tạo từ cùng parser nên kết quả chứng minh tính nhất quán và chống hồi quy,
không tự chứng minh parser đã hiểu đúng mọi bảng BCTC.

## 4. Các lỗi nghiệp vụ đã phát hiện và sửa

1. `Năm 2025` từng bị hiểu nhầm thành unit `năm`.
2. Row `Tiền gửi có kỳ hạn bằng VND` từng có nguy cơ ghi đè scale
   `Triệu VND` ở column header.
3. Heading `Accounting monetary unit: ...` từng bị hiểu nhầm là khai báo unit.
4. `Cộng` và `công trình` từng gây false row match sau accent folding.
5. Row có và không có dấu phẩy từng bị nhập làm một.
6. Tên table chứa một năm từng làm selector lấy cả năm title và năm column.
7. `Số đầu năm` từng kích hoạt nhầm source-trace intent do substring `ở đâu`.
8. Planner từng hỏi lại trước khi dùng period để phân giải.

Các sửa đổi dùng rule tổng quát ở boundary planner/selector/unit provenance;
không hard-code ticker, công ty hoặc một bảng cụ thể.

## 5. Artifacts

- `output/ai_knowledge_eval/r2_cell_evidence_v1/financial_cell_benchmark_draft.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/financial_cell_development_eval.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/financial_cell_holdout_sealed.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/independent_reviews/reviewer_a.v1.json`
- `output/ai_knowledge_eval/r2_cell_evidence_v1/independent_reviews/reviewer_b.v1.json`
- `scripts/evaluate_r2_cell_independent_reviews.py`

Hai reviewer phải là hai người khác nhau và không xem packet của nhau. Chỉ
object `review` được chỉnh sửa; `immutable_sha256` dùng để phát hiện thay đổi
phần evidence nguồn.

## 6. Lệnh chạy development

```powershell
python scripts\build_r2_cell_evidence_benchmark.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --output-dir output\ai_knowledge_eval\r2_cell_evidence_v1

python scripts\evaluate_r2_cell_evidence.py `
  --corpus-root 'D:\Q126_25Y_24Y_vn100 audited' `
  --benchmark output\ai_knowledge_eval\r2_cell_evidence_v1\financial_cell_benchmark_draft.v1.json `
  --output output\ai_knowledge_eval\r2_cell_evidence_v1\financial_cell_development_eval.v1.json

$env:DJANGO_SETTINGS_MODULE='config.test_sqlite_settings'
python backend\manage.py test ai_knowledge --keepdb --verbosity 1
```

Không truyền file holdout vào development evaluator.

## 7. Thứ tự thực hiện tiếp theo đã khóa

1. Hai reviewer hoàn thành review 180 development cases.
2. Adjudicate disagreement và sửa parser/labels nếu cần.
3. Thêm investor-authored queries không sinh từ source để đo paraphrase và
   underspecification thực tế.
4. Freeze contract, query set, labels, candidate và thresholds.
5. Chạy sealed holdout đúng một lần.
6. Chạy BGE-M3/hybrid shadow trên broad investor UAT; chỉ giữ dense channel nếu
   tăng recall/usefulness mà không giảm citation precision hoặc vượt budget.
7. Sau khi tất cả gate đạt mới nối answer composer và Chat serving.
8. R3 chỉ nhận verified evidence để tạo entity/relation candidate có provenance.

## 8. Quyết định kiến trúc

Cell lookup không phải một “skill LLM”. Đây là deterministic evidence executor
được planner gọi. LLM về sau có thể hiểu paraphrase, lập plan, tổng hợp các
verified cells và diễn đạt câu trả lời.

LLM không được tạo số liệu hoặc đơn vị còn thiếu, đổi dấu, tự chọn một trong
nhiều cell mơ hồ, hay tạo Graph fact từ answer text.

Thiết kế này không phá R3/R4: cùng một cell contract có thể làm citation cho
vector retrieval, graph claim và workflow/skill ở các release sau.

## 9. Cập nhật pre-deploy 2026-07-23

- Investor-authored UAT đạt 64/64 positive exact-cell và 56/56 negative safe
  behavior.
- Source-derived development được chạy lại sau mọi planner/selector change và
  đạt 180/180 exact-cell.
- Evidence-bound composer và feature-gated Chat document port đã được nối;
  serving vẫn mặc định tắt.
- 154 backend tests và 97 PostgreSQL `ai_knowledge` tests pass.
- Backup/restore và migration rollback local pass.
- BGE-M3 được giữ làm staged hybrid candidate; BGE reranker không được đưa vào
  synchronous ASGI.
- Formal holdout vẫn sealed và human gate vẫn pending.

Release status và quyết định serving hiện hành nằm tại:

- `R2_RETRIEVAL_SERVING_DECISION_20260723.md`
- `R2_PREDEPLOY_READINESS_20260723.md`
- `contracts/ai_knowledge/v1/r2_release_candidate.v1.json`
