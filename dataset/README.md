# Premier League Graph: bộ dữ liệu

Mạng xã hội cầu thủ, huấn luyện viên, người đại diện và câu lạc bộ xoay quanh Ngoại hạng Anh. Dữ liệu được trích từ 6.169 bài báo tiếng Việt và tiếng Anh (12/2011–10/2026) bằng Qwen3-4B đã fine-tune, sau đó liên kết và lọc bằng Wikidata: bỏ cạnh người–CLB mà lịch sử thi đấu trên Wikidata mâu thuẫn, bỏ cạnh CRITICIZES/CONFLICTS_WITH chỉ có một bằng chứng, và giữ thêm cạnh người–CLB ngoài phạm vi Ngoại hạng Anh khi Wikidata xác nhận (graph `student_4b_v2`). Bộ dữ liệu được sinh lại bằng lệnh `python scripts/export_dataset.py`.

## Cấu trúc

| File | Số dòng | Nội dung |
|---|---|---|
| `graph/nodes.csv` | 2.506 | `entity_id` (mã Wikidata khi có), tên chuẩn, loại `Person`/`Club`, vai trò `Player`/`Coach`/`Agent`, tên khác |
| `graph/edges.csv` | 5.074 | Cạnh trích từ báo thuộc 12 loại quan hệ, kèm số câu bằng chứng, ngôn ngữ, ngày xuất hiện đầu và cuối |
| `graph/edge_sources.csv` | 37.247 | Mỗi cạnh nối với các bài báo làm bằng chứng (link bài) |
| `graph/articles.csv` | 6.160 | Danh mục bài báo: link, tiêu đề, nguồn, ngôn ngữ, ngày đăng (5.291 tiếng Việt, 878 tiếng Anh) |
| `graph/derived/teammate_of.csv` | 54.886 | Hai cầu thủ cùng CLB trong giai đoạn trùng nhau ít nhất 3 tháng (từ mốc thời gian sự nghiệp trên Wikidata) |
| `graph/derived/played_under.csv` | 7.570 | Cầu thủ thi đấu dưới quyền một HLV (cùng CLB, cùng giai đoạn) |
| `graph/derived/transfer_flow.csv` | 3.350 | Dòng cầu thủ giữa hai CLB liên tiếp trong sự nghiệp, kèm số lượt |
| `comparison_14b/` | 2.147 nút / 5.111 cạnh | Graph do Qwen3-14B trích xuất, dùng làm đối chứng |
| `analysis/` | | Kết quả phân tích mạng (thế giới nhỏ, cộng đồng, nhân vật trung tâm, k-core) và thống kê graph |
| `evaluation/` | 400 + 150 + 150 | Mẫu cạnh chấm bằng LLM-as-judge (Claude Opus 5.5) đối chiếu bài báo gốc: `llm_judge_400.csv` là 400 cạnh ngẫu nhiên của bản trước lọc `student_4b_v1` (seed 2026), 347 cạnh trong đó còn trong graph chính; `llm_judge_v2_added_150.csv` là 150 cạnh ngẫu nhiên trong 774 cạnh mà bản lọc thêm vào (seed 2027). Độ chính xác graph chính, tính phân tầng: 93,1% (KTC 95%: 90,8–95,5%). `graded_sample_14b_150.csv`: mẫu nhóm tự chấm của graph 14B |

Các bộ câu hỏi đánh giá chatbot nằm trong `configs/chatbot_benchmark*.json` ở gốc repository.

## 12 loại quan hệ

| Quan hệ | Chiều | Quan hệ | Chiều |
|---|---|---|---|
| `PLAYS_FOR` | người → CLB | `APPOINTED_MANAGER_OF` | HLV → CLB |
| `TRANSFERRED_TO` | người → CLB (đội nhận) | `DISMISSED_MANAGER` | CLB → HLV |
| `LOANED_TO` | người → CLB | `RESIGNED_FROM` | HLV → CLB |
| `MANAGES` | HLV → CLB | `REPRESENTS` | người đại diện → người |
| `EXTENDED_CONTRACT_WITH` | người → CLB | `CRITICIZES` | người → người/CLB |
| `NEGOTIATES_TO_SIGN` | CLB → người | `CONFLICTS_WITH` | người → người/CLB |

## Những gì không công bố

Toàn văn bài báo và câu bằng chứng nguyên văn thuộc bản quyền của các toà soạn (VnExpress, Nhân Dân, Việt Nam News, Bóng Đá+), nên không đưa vào bộ dữ liệu. Mỗi cạnh vẫn truy được về bài gốc qua `edge_sources.csv`, và có thể tải lại nội dung bài từ các link đó.
