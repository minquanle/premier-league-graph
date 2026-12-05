# Tiến độ Player Graph

Ghi chú để tiếp tục công việc nếu tắt máy hoặc mở phiên mới. Các số liệu chi tiết nằm trong `reports/` và `data/*/summary.json`.

## Trạng thái cuối (nộp bài, commit `b4bc078`)

Graph chính để nộp là `student_4b_v2`: Qwen3-4B fine-tune bằng LoRA trích xuất toàn bộ 6.843 đoạn, rồi lọc bằng Wikidata. 2.506 nút, 5.074 cạnh, 12 loại quan hệ, 6.169 bài đóng góp; độ chính xác ước lượng 93,1% (KTC 95%: 90,8–95,5%) do LLM chấm, chưa có người chấm độc lập. Bộ dữ liệu công bố nằm trong `dataset/` (xem `dataset/summary.json`). `student_v4` (Qwen3-14B) chỉ còn là bản đối chứng, vì vượt giới hạn 9B của đề, lưu trong `dataset/comparison_14b/`. Ứng dụng hỏi đáp ở commit `b4bc078` đạt 480/480 kiểm thử phần mềm.

Các mục bên dưới là nhật ký lịch sử đến 06/11/2026, giữ lại để tra cứu.

## Trạng thái ngày 06/11 (lịch sử)

Khi đó, graph dự kiến nộp là `student_v4`: Qwen3-14B trên 6.843 đoạn, có lọc Wikidata (`--confirm-clubs`). 2.147 nút, 5.111 cạnh, 12 loại, đã nạp Neo4j cùng cạnh suy diễn. Mẫu 150 cạnh chấm nội bộ: 94,0–97,2%; còn thiếu người chấm độc lập (`reports/sample_student_v4_blank.csv`). Bảng dưới là lịch sử đến 04/11, khi `main_v7` còn là ứng viên.

## Trạng thái hiện tại

| Bước | Trạng thái | File chính |
|---|---|---|
| Thu bài | Xong: kho 5.201 bài (pilot 244, v2 1.907, v3 1.000, v4 2.050) | `data/processed/articles.jsonl` |
| Lọc chất lượng | Xong cho bản chụp cuối: 5.023 bài | `data/processed/snapshot_v6.jsonl`, loại: `data/interim/excluded_articles_v2.jsonl` |
| Teacher LLM (`ag/gemini-3-flash` qua 9Router) | Xong `main_v6` trên 5.023 bài; 33 đoạn lỗi JSON | `data/llm/main_v6/` |
| Gom tên + lọc phạm vi + kiểm tra ngữ nghĩa | Xong `main_v6`: 2.229 nút, 5.206 cạnh, 12 loại; đã lọc bóng đá nữ theo câu bằng chứng; đã loại người chưa có mã Wikidata (trừ người đại diện tên đầy đủ) và 27 bài 24h lẫn nội dung | `data/graph/main_v6/`, log `reports/pipeline_v6.log` |
| Neo4j | Xong: đang chứa `main_v7` (2.225 nút, 5.199 cạnh, khớp file); nhãn 1.704 Player, 243 Coach, 30 Agent, 302 Club, 58 người vừa Player vừa Coach, 5 người không vai trò | `reports/import_neo4j_main_v7.log` |
| Student Qwen3-14B (Kaggle) | Xong: train trên `sft_main_v6` (4.322 mẫu, 2 epoch); F1 so với teacher 0,695 (chặt), 0,775 (lỏng); model gốc 0,456 và 0,545 | `data/train/kaggle_run2/`,  `notebooks/kaggle_qwen3_14b_sft.ipynb` |

| Sửa danh tính và luật (04/11) | Xong `main_v7`: 2.225 nút, 5.199 cạnh; tên phải khớp, siết tên riêng phổ biến một chữ, sửa 9 ca ngữ nghĩa, có cờ kiểm tra tên; đã nạp Neo4j | `data/graph/main_v7/`, `reports/compare_main_v6_main_v7.json`, danh sách soát `reports/review_priority_main_v7.csv` |
| Bộ nhận dạng tên và vai trò | Có module và đánh giá so với Gemini; chưa có số chấm tay | `src/player_graph/ner_role.py`, `reports/ner_eval_main_v6.json` |
| Mạng chiếu và thuật toán | Xong trên `main_v7`: 46.259 TEAMMATE_OF, 5.483 PLAYED_UNDER, 3.031 TRANSFER_FLOW (đếm riêng); đã nạp Neo4j, có GDS | `src/player_graph/derived.py`, `algorithms.py`, `reports/sna_main_v7.json`, `queries/main.cypher` |
| Qwen trích toàn bộ (không gọi API) | Đang chạy thử 300 đoạn trên Kaggle; quyết định sau khi có tốc độ | `docs/HUONG_DAN_KAGGLE_INFER.md`, `data/kaggle_upload/` |

Các bản `main_v1`–`main_v5`, `pilot*` là bản trung gian, **không dùng để nộp**. `main_v6` là bản dự phòng; `main_v7` là ứng viên nộp cho đến khi có kết quả `student_v1`.

## Mục tiêu đề bài
≥2.000 nút, ≥5.000 cạnh, ≥10 loại quan hệ, độ chính xác >90% (cần người chấm độc lập; các rà soát hiện có là rà soát nội bộ).

## Khi bật máy lại
1. Mở Docker Desktop (Neo4j), rồi `docker compose up -d` trong `C:\Player_graph`.
2. Chạy `9router` trong một terminal (chỉ cần nếu chạy lại teacher).
3. Kiểm tra file kho không bị cắt dở: mọi dòng của `data/processed/articles.jsonl` phải là JSON hợp lệ (có bản sao `snapshot_raw_v3b.jsonl`).
4. Chạy tiếp bước còn dở. Mọi bước đều có cache, chạy lại chỉ làm phần chưa xong:

```
.venv\Scripts\python.exe -m player_graph.cli build-graph --run-name main_v6
.venv\Scripts\python.exe -m player_graph.cli graph-stats --run-name main_v6
.venv\Scripts\python.exe -m player_graph.cli import-neo4j --run-name main_v6
.venv\Scripts\python.exe -m player_graph.cli export-sft --run-name main_v6
```

## Việc còn lại
- Lưu thêm câu trước/sau cho bằng chứng trong mẫu chấm (rà soát R04).
- 33 đoạn lỗi JSON của teacher: bỏ qua, ghi vào báo cáo (dưới 1%).
- Xuất mẫu chấm mới từ `main_v6` cho người chấm độc lập.
- Student Qwen3-14B train trên `sft_main_v6` (Kaggle, 2 epoch, 2,8 giờ train): F1 so với teacher trên 200 mẫu test tăng từ 0,456 lên 0,695 (khớp chặt), 0,545 lên 0,775 (khớp lỏng). Kết quả ở `data/train/kaggle_run2/` và `reports/student_eval_kaggle_run2.json`.
- Viết báo cáo, đẩy GitHub (chưa commit lần nào; `data/` đã nằm trong `.gitignore`).
