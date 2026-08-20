# R2 local incremental index release — 2026-07-24

## 1. Mục tiêu và ranh giới

Tài liệu này ghi lại việc dựng một **offline preproduction candidate** cho R2
từ 293 báo cáo tài chính Markdown đã audit. Công việc dừng trước deploy:

- không publish document version;
- không đổi `retrieval_acceptance` hoặc `answer_acceptance`;
- không bật chunk cho AI Chat;
- không mở holdout;
- không xem simulation label là human acceptance;
- không restore đè database đang phục vụ.

Candidate database:
`tradingweb_knowledge_r2_candidate_20260724`.

Candidate corpus:
`vn100-r2-release-candidate-20260724-v1`.

Candidate index:
`vn100-bge-m3-r2-release-candidate-20260724-v1`.

## 2. Mười bước thực thi

| Bước | Công việc | Trạng thái |
|---:|---|---|
| 1 | Freeze BGE-M3 manifest và preprocessing | Hoàn thành |
| 2 | Giữ và kiểm kê 20.099 vector page đã tính trước | Hoàn thành |
| 3 | Dựng corpus ứng viên đủ 293 tài liệu | Hoàn thành |
| 4 | Copy vector cũ khi model contract và `content_sha256` khớp chính xác | Hoàn thành — 20.099 vector |
| 5 | Encode 1.121 page chunk chưa tồn tại trong index cũ | Hoàn thành |
| 6 | Encode các table-child và passage mới | Hoàn thành — tổng vector encode mới của bước 5–6 là 28.050 |
| 7 | Giữ cell evidence deterministic, không embed từng cell | Hoàn thành |
| 8 | Dựng immutable candidate index ID mới | Hoàn thành — index `staged`, 48.149/48.149 |
| 9 | Kiểm định count, content hash, dimension, provenance và retrieval | Hoàn thành — mọi local gate đạt |
| 10 | Tạo `pg_dump` và release bundle để restore lên VPS | Hoàn thành local; chưa deploy |

## 3. Model contract đã freeze

- model: `BAAI/bge-m3`;
- revision:
  `5617a9f61b028005a4858fdac845db406aefb181`;
- vector dimension: `1024`;
- distance: cosine;
- normalize embeddings: `true`;
- maximum sequence length: `2048`;
- query/document prefix: không dùng;
- runtime: CPU;
- batch size: `1`;
- local model cache: `D:\TRADINGWEB_R2_HF_CACHE`;
- `sentence-transformers`: `5.2.2`;
- `transformers`: `4.44.2`.

Không được trộn vector tạo bởi revision, preprocessing hoặc dimension khác vào
cùng generation.

## 4. Corpus và retrieval units

Corpus có:

- 293 document versions;
- 21.220 page/section chunks;
- 26.929 `financial_note_table` child chunks;
- tổng cộng 48.149 retrieval units.

Narrative được giữ trong page/section parent chunk. Bảng thuyết minh có child
chunk để tăng độ chính xác retrieval. Cell evidence được parse và kiểm chứng
deterministic từ source table nhưng không tạo một vector cho mỗi cell, nhằm
tránh phình index và mất ngữ cảnh hàng/cột/đơn vị.

Tất cả version vẫn:

- `lifecycle=staged`;
- `mechanical_acceptance=accepted`;
- `retrieval_acceptance=pending`;
- `answer_acceptance=pending`;
- `is_active=false`;
- mọi chunk có `searchable=false`.

## 5. Incremental reuse

Nguồn reuse:

- database: `tradingweb_knowledge_simulation_eval`;
- index: `vn100-bge-m3-20260722-simulation-eval-v1`.

Reuse chỉ xảy ra khi:

1. model ID, revision, dimension, distance và preprocessing giống hệt;
2. `content_sha256` của retrieval unit giống hệt;
3. vector nguồn có hash gắn với content nguồn hợp lệ.

Kết quả: 20.099 vector được copy vào generation mới. Đây là tái sử dụng artifact
đã tính, không phải tái sử dụng lifecycle hoặc acceptance của simulation.

## 6. Freeze inventory

Freeze manifest:
`output/ai_knowledge_eval/r2_release_candidate_20260724/corpus_freeze_manifest.json`.

- version inventory SHA-256:
  `d74e7f68761ead32f469ced55b04dd0a646976861623ed83b68351698c406e9e`;
- chunk inventory SHA-256:
  `9b4a4c0a13e74b6249c07517eb306516cd0a77fb16133370133dcbf71dcee2c9`;
- embedding contract SHA-256:
  `25fe163eab31c9d6202c493b0a37ff4ef756b6f97e02b693ec4ef8e2ebc33b52`;
- source audit manifest SHA-256:
  `6177feeb5f85e42f0da352c50fc4aa6760b1d26da3c824ba54ba4bdd3f44185c`.

> Lưu ý: các hash trong freeze manifest là nguồn sự thật. Nếu số liệu trong
> phần tường thuật khác manifest, phải dùng manifest và sửa lại tài liệu này
> trước khi đóng bundle.

## 7. Kiểm thử và validation

Automated backend tests:

- R2 knowledge: `103/103` pass;
- isolated Chat process: `57/57` pass;
- tổng: `160/160` pass.

Chat process settings now register both `ai_knowledge` and
`django.contrib.postgres`; this is required because the R2 Chat knowledge
adapter imports the governed knowledge repository and its PostgreSQL models.

Validator cuối cùng phải xác nhận:

- đúng 293 versions và 48.149 chunks;
- actual embeddings bằng 48.149;
- `content_sha256` lưu trên chunk khớp nội dung thực;
- hash gắn với embedding khớp hash của chunk;
- không embedding nào thuộc corpus khác;
- mọi vector có đúng 1.024 chiều;
- không trùng `(index, chunk)`;
- index đạt `staged`, không đạt `active`;
- toàn bộ lifecycle và product gates vẫn đóng.

Benchmark preview gồm 401 simulation judgments đã được rebase sang candidate
corpus bằng cách chỉ đổi `filters.corpus_id`. Labels, relevant version IDs,
pages và source hashes không thay đổi. Dataset vẫn
`acceptance_eligible=false` và `acceptance_promoted=false`.

Sau khi index hoàn tất, một database clone riêng có hậu tố `eval` sẽ được mở
chỉ cho 316 development queries. Final gate chạy cả dense và hybrid
route-aware retrieval, bắt buộc:

- không có filter leakage;
- đúng 316 development queries;
- index report có đủ 48.149 embeddings;
- không chạy holdout;
- Recall@10 và MRR@10 không giảm quá 0,01 so với simulation baseline đã freeze;
- hybrid Recall@10 không thấp hơn dense Recall@10.

Evaluation clone không được dùng làm restore artifact và không được xem là
human acceptance.

Một gate development thứ hai chạy 240 investor-note queries trên 20 tài liệu
thuộc bốn reporting profiles. Nó đối chiếu trực tiếp `table_id`/table group
trong metadata của table-child chunk và yêu cầu:

- dense Recall@30 tối thiểu 0,90;
- hybrid Hit@10 tối thiểu 0,95;
- hybrid Recall@30 tối thiểu 0,98;
- hybrid MRR@30 tối thiểu 0,75;
- không có filter leakage;
- không đọc 60-case cell holdout hoặc formal note-table holdout.

Gate này chứng minh vector mới có ích cho thuyết minh; nó vẫn không phải căn cứ
để tự động publish corpus.

## 8. Bundle và restore contract

Bundle chỉ được tạo sau khi validator báo `ready`. Bundle hiện gồm:

- PostgreSQL custom-format dump;
- embedding validation report;
- retrieval regression validation report;
- investor-note retrieval validation report;
- corpus freeze manifest;
- embedding manifest;
- release manifest;
- SHA-256 checksums.

Sau restore rehearsal, `audit_r2_local_release_bundle.py` kiểm tra độc lập:

- đủ chín artifact bắt buộc;
- mọi dòng trong `SHA256SUMS` khớp file thực;
- candidate validation và restore validation đều `ready`;
- cả hai database đều có đúng 48.149 embeddings;
- không gate deploy, activate hoặc promotion nào được mở.

Restore contract:

- PostgreSQL 16;
- pgvector 0.8.2;
- restore vào database mới;
- không restore đè database đang phục vụ;
- không tự activate sau restore;
- deployment phải là một quyết định riêng sau các gate con người, holdout,
  quyền dữ liệu, concurrent-load và product/ops sign-off.

## 9. Kết quả cuối

Generation đã hoàn tất và vẫn khóa ở trạng thái offline candidate:

- 293 document versions;
- 48.149 chunks và 48.149 embeddings;
- 20.099 vector tái sử dụng bằng exact content hash;
- 28.050 vector encode mới;
- 0 content/hash/dimension/duplicate/foreign-corpus error;
- lifecycle, Chat, holdout, activation và deployment gates đều đóng.

Retrieval regression trên 316 development queries:

| Candidate | Recall@10 | MRR@10 | Kết quả |
|---|---:|---:|---|
| Dense BGE-M3 | 0,645570 | 0,335140 | Đạt regression budget 0,01 |
| Hybrid route-aware | 0,873418 | 0,674612 | Đạt; tăng 0,101266 Recall và 0,141184 MRR so với baseline |

Investor-note UAT trên 240 câu hỏi:

| Candidate | Hit@10 | Recall@30 | MRR@30 |
|---|---:|---:|---:|
| Lexical table-child | 0,945833 | 0,966667 | 0,743662 |
| Dense table-child | 0,912500 | 0,950000 | 0,733394 |
| Hybrid + deterministic BM25/family prior | 0,958333 | 0,991667 | 0,811903 |

Trong quá trình validation, evaluator cũ từng đếm parent page và nhiều table-child
trên cùng trang như nhiều relevance labels, làm Recall/NDCG vượt 1. Lỗi đã được
sửa theo page-level unique credit; validator hiện fail-closed nếu metric nằm ngoài
`[0, 1]`.

PostgreSQL FTS cũng được đổi thành recall-first candidate generation, giới hạn
riêng `financial_note_table`, sau đó dùng deterministic BM25 và reporting-family
prior. Neural reranker không được thêm vào ASGI.

Restore rehearsal:

- database: `tradingweb_knowledge_r2_restore_rehearsal_20260724`;
- status: `ready`;
- 48.149/48.149 embeddings, 0 validation failure;
- restore vào database mới, không ghi đè candidate hoặc production.

Release bundle:

`output/ai_knowledge_release/r2_candidate_20260724`

- dump size: 319.330.035 bytes;
- bundle audit: `pass`;
- 9 required artifacts, 8 checksum entries hợp lệ, 0 failure;
- `promotion_eligible=false`;
- `deployment_authorized=false`;
- `deployment_executed=false`.

Các gate còn lại trước production vẫn là independent human review, approved
holdout, source-rights/retention, staging concurrent load và product/ops sign-off.
