# R2 — AI pre-review và exploratory investor UAT cho thuyết minh BCTC

> Trạng thái: `local exploratory evidence; non-promotable`
>
> Formal holdout 60 cases không được mở.

## 1. AI-assisted pre-review 300 bảng

Toàn bộ 300 cases trong human-review packet được đối chiếu lại với Markdown
nguồn bằng document hash, table ID, page và source line span.

Các kiểm tra:

- raw table khớp chính xác source line và không cắt giữa bảng;
- note/table title có trong source context trước bảng;
- unit provenance có evidence trong declaration/header hoặc giữ `unknown`;
- continuation group chỉ nối các page khác nhau có cùng column schema;
- row labels tồn tại trong raw Markdown.

Kết quả:

| Phân loại | Cases |
|---|---:|
| Clear cho human confirmation nhanh | 69 |
| Requires human | 231 |
| Confirmed extraction error | 0 |

Các risk flag không đồng nghĩa lỗi:

| Risk flag | Cases |
|---|---:|
| Nhiều bảng trên một trang | 115 |
| Bảng lớn | 81 |
| Thiếu note number | 46 |
| Table-level unit unknown | 31 |
| Continuation group | 27 |

Một case có thể có nhiều risk flag. AI pre-review không được ghi vào hai blind
review assignments và không đóng human gate.

Artifact:
[`note_table_ai_pre_review.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/note_table_ai_pre_review.v1.json)

## 2. Exploratory investor UAT

UAT mô phỏng nhà đầu tư trên 20 báo cáo không thuộc 12 formal panel files:

- 8 general enterprises;
- 6 credit institutions;
- 5 securities companies;
- 1 insurance company;
- 12 câu hỏi mỗi báo cáo, tổng cộng 240.

Sáu dạng câu hỏi:

1. tra một row cụ thể;
2. hỏi một nhóm thuyết minh gồm những khoản mục nào;
3. so sánh giữa các kỳ/columns;
4. tìm đúng bảng, trang và source;
5. lấy bảng làm input cho phân tích nhà đầu tư;
6. hỏi theo column/header.

Composition, repeated-row và continuation questions dùng multi-relevance
judgment; evaluator không ép một `table_id` khi nhiều bảng cùng đúng.

| Candidate | Hit@1 | Hit@5 | Hit@10 | Recall@30 | MRR |
|---|---:|---:|---:|---:|---:|
| Page lexical | 25,83% | 62,92% | 75,83% | 95,00% | 0,4259 |
| Table-child lexical | 69,17% | 92,50% | 97,50% | 99,17% | 0,7914 |

Row evidence verifier đạt 240/240.

## 3. Audit 18 case ngoài top 5

| Query route | Cases |
|---|---:|
| Source trace | 7 |
| Composition | 6 |
| Investor interpretation input | 4 |
| Point lookup | 1 |

Phân bố rank:

- 12 cases ở rank 6–10;
- 4 cases ở rank 11–30;
- 2 cases không vào top 30.

Các pattern chính:

- row quá chung như `Tổng`, `Tổng cộng`, `Số cuối năm`;
- câu composition chỉ nói family, trong document có nhiều note/table cùng
  family;
- title giống nhau hoặc continuation tạo nhiều candidates cạnh tranh;
- `other_financial_note` và một số soft family labels chưa đủ phân biệt;
- lexical-only chưa hiểu tốt paraphrase mục đích nhà đầu tư.

Đây là evidence để bổ sung query planning, structure prior và dense channel;
không được sửa formal holdout hoặc hard-code theo 18 query.

Artifact:
[`investor_note_exploratory_uat.v1.json`](../../../output/ai_knowledge_eval/r2_note_table_v2/investor_note_exploratory_uat.v1.json)

## 4. Quyết định

1. Table-child architecture tiếp tục được giữ: cải thiện lớn và verifier đạt
   100%.
2. Lexical-only chưa đủ cho broad composition/source-trace behavior.
3. Candidate tiếp theo cần:
   - detect query underspecification;
   - expand multiple relevant tables theo family/group;
   - thêm note/title/row structure prior;
   - đánh giá dense BGE-M3 trên development/exploratory data sau human gate.
4. Formal holdout vẫn chỉ được mở sau independent review và candidate freeze.
