# Premier League Graph

Mạng xã hội cầu thủ, huấn luyện viên, người đại diện và câu lạc bộ xoay quanh Ngoại hạng Anh, xây dựng bằng xử lý ngôn ngữ tự nhiên trên báo chí tiếng Việt và tiếng Anh, lưu trong Neo4j.

## Kết quả (bản `student_4b_v2`, graph chính)

Graph chính do Qwen3-4B đã fine-tune trích xuất, rồi lọc bằng Wikidata. Mô hình lớn (Gemini 3 Flash) chỉ dùng để tạo nhãn huấn luyện; toàn bộ trích xuất và hỏi đáp chạy bằng Qwen3-4B (≤ 9B).

| Chỉ tiêu | Giá trị |
|---|---|
| Bài báo đóng góp | 6.219 (5.331 tiếng Việt, 888 tiếng Anh) |
| Nút | 2.506: 2.260 người và 246 Club; nhãn gồm 2.017 Player, 271 Coach, 32 Agent (61 người vừa là Player vừa là Coach) |
| Cạnh trích từ báo | 5.074, thuộc 12 loại quan hệ; 52,8% có từ 2 bằng chứng trở lên |
| Nút có mã Wikidata | 2.461/2.506 |
| Cạnh suy diễn, đếm riêng | 54.886 `TEAMMATE_OF`, 7.570 `PLAYED_UNDER`, 3.350 `TRANSFER_FLOW` |
| Mạng đồng đội | 1.783 người; thế giới nhỏ σ = 10,49 (L = 2,43 so với 2,08 ngẫu nhiên; C = 0,42 so với 0,03); lõi chính 43-core gồm 665 người |
| Độ chính xác | **93,1%** (KTC 95%: 90,8–95,5%), chấm bằng LLM-as-judge (Claude Opus 5.5) đối chiếu bài báo gốc, ước lượng phân tầng: 4.300 cạnh giữ lại từ bản trước lọc đúng 92,5% (347 cạnh mẫu), 774 cạnh thêm mới đúng 96,7% (150 cạnh mẫu). Bản trước lọc `student_4b_v1` (4.924 cạnh) đúng 86,2%. Dữ liệu chấm trong `dataset/evaluation/` |

**So sánh với graph do Qwen3-14B trích xuất** (`student_v4`): 2.147 nút, 5.111 cạnh, độ chính xác 94,0% (KTC 95%: 89,0–96,8%) trên mẫu 150 cạnh chấm nội bộ. F1 trích xuất trên 200 câu test của 14B là 0,695/0,775 (strict/lenient), của 4B là 0,629/0,681. Hai graph được chấm theo hai cách khác nhau nên không so trực tiếp được; trên phần cạnh chung, hai cách cho kết quả gần nhau (97,1% và 94,6%). Bản `main_v7` (nhãn của mô hình thầy) chỉ dùng để so sánh: 2.225 nút, 5.199 cạnh.

12 loại quan hệ: `PLAYS_FOR`, `MANAGES`, `TRANSFERRED_TO`, `LOANED_TO`, `EXTENDED_CONTRACT_WITH`, `NEGOTIATES_TO_SIGN`, `APPOINTED_MANAGER_OF`, `DISMISSED_MANAGER`, `RESIGNED_FROM`, `REPRESENTS`, `CRITICIZES`, `CONFLICTS_WITH`. Mỗi cạnh lưu câu bằng chứng nguyên văn, bài báo nguồn, ngôn ngữ và trạng thái (đã xảy ra, tin đồn, phủ định, giả định).

## Pipeline

1. **Thu bài** (`collect_v2.py`, `corpus.py`): tìm bài theo chủ đề VnExpress và sitemap tiếng Anh theo tháng; phân loại tiêu đề; giới hạn số bài mỗi chủ đề; loại bài trùng và bài ngắn.
2. **Lọc chất lượng** (`screen.py`): loại bài về đội tuyển quốc gia, giải khác, bóng đá nữ/trẻ và bản tin tổng hợp nhiều môn; bỏ các đoạn tin vắn lạc đề.
3. **Trích xuất (teacher)** (`llm_extract.py`): mô hình ngôn ngữ lớn đọc từng đoạn (tối đa 6.000 ký tự) theo schema cố định và trả về JSON thực thể và quan hệ. Bộ kiểm tra cục bộ loại kết quả sai cấu trúc hoặc có bằng chứng không khớp nguyên văn bài. Kết quả được cache theo nội dung và phiên bản prompt.
3a. **Nhận dạng tên và vai trò** (`ner_role.py`): không dùng LLM. `underthesea` (từ loại) và spaCy (NER) đề xuất tên, từ điển roster Wikidata và bí danh câu lạc bộ xác nhận, P106 của Wikidata cho biết cầu thủ hay huấn luyện viên. Kết quả dùng để đối chiếu tên do mô hình trả về.
4. **Gom tên và liên kết thực thể** (`resolve.py`): chuẩn hóa bí danh câu lạc bộ; đối chiếu Wikidata (danh sách cầu thủ theo câu lạc bộ qua SPARQL, tìm kiếm theo tên, lịch sử câu lạc bộ, kiểm tra năm sinh hợp lý); mở rộng họ thành tên đầy đủ khi trong bài chỉ có một người mang họ đó. Tên trong bài phải tương thích với tên của người được chọn; một tên riêng phổ biến đứng một mình không đủ để xác định người.
5. **Kiểm tra ngữ nghĩa và phạm vi**: loại câu lạc bộ bán bị ghi nhầm thành câu lạc bộ mua, "theo đuổi" bị ghi nhầm thành "đàm phán", "rời đi" bị ghi nhầm thành "từ chức", câu về bóng đá nữ; chỉ giữ cạnh nối với câu lạc bộ Ngoại hạng Anh hoặc với người có quan hệ với các câu lạc bộ đó.
5a. **Lọc bằng Wikidata** (`--strict`): bỏ cạnh người–CLB mà lịch sử thi đấu trên Wikidata (P54/P6087) mâu thuẫn (CLB chưa có mã Wikidata thì chỉ bỏ khi có một bằng chứng, như bộ lọc cũ), bỏ cạnh `CRITICIZES`/`CONFLICTS_WITH` chỉ có một bằng chứng, giữ thêm cạnh người–CLB ngoài phạm vi khi Wikidata xác nhận. Các luật rút ra từ phân tích lỗi trên mẫu 400 cạnh chấm bằng LLM.
6. **Neo4j** (`graph.py`): nạp nút `Person`/`Club` (thêm nhãn `Player`, `Coach`, `Agent` theo vai trò), cạnh theo loại, bài báo (`SourceArticle`) và phát biểu trích xuất (`ExtractionAssertion`) để truy ngược bằng chứng.
7. **Thống kê** (`stats.py`): bậc nút, PageRank, thành phần liên thông, mẫu chấm độc lập.
8. **Mạng chiếu** (`derived.py`): đồng đội và cầu thủ–huấn luyện viên chỉ được nối khi cùng câu lạc bộ trong cùng giai đoạn; luồng chuyển nhượng giữa các câu lạc bộ.
9. **Phân tích mạng** (`algorithms.py`, `queries/main.cypher`): small-world (L, C, σ, ω xấp xỉ), Louvain, Leiden, Label Propagation, PageRank, betweenness; chạy được bằng networkx và Neo4j GDS.

### Mô hình student (tùy chọn)

Kết quả của teacher sau khi lọc được dùng để fine-tune **Qwen3-4B** (và Qwen3-14B để đối chứng) bằng LoRA. Dữ liệu được chia train/val/test theo cụm sự kiện. Đánh giá trên 200 mẫu test, đo mức khớp với teacher:

| Mô hình | F1 khớp chặt | F1 khớp lỏng |
|---|---|---|
| Qwen3-4B gốc | 0,309 | 0,357 |
| Qwen3-4B sau fine-tune (dùng cho graph chính) | 0,629 | 0,681 |
| Qwen3-14B gốc | 0,456 | 0,545 |
| Qwen3-14B sau fine-tune (đối chứng) | 0,695 | 0,775 |

Mô hình đã train có thể trích quan hệ không cần gọi API: `export-chunks` tạo đầu vào, `import-student` nhập kết quả, rồi dựng graph như bình thường.

### Kết quả phân tích mạng đồng đội

| L | L ngẫu nhiên | C | C ngẫu nhiên | σ | Cụm Leiden | Modularity |
|---|---|---|---|---|---|---|
| 2,430 | 2,081 | 0,423 | 0,035 | 10,49 | 10 | 0,408 |


## Cài đặt và chạy

### Hỏi đáp đồ thị qua mô hình Kaggle

Bản thử hỏi đáp, few-shot/thinking, công cụ phân tích và cách chạy benchmark được mô tả trong [docs/CHATBOT_QA.md](docs/CHATBOT_QA.md). Chạy `scripts/chatbot_qa.py` khi Neo4j và endpoint Qwen3-4B đang hoạt động. Kết quả benchmark là mức khớp truy vấn trên graph, không thay thế đánh giá độ chính xác dữ liệu bóng đá.

Chatbot dùng Qwen3-4B gốc, không cần train. Để bật mô hình bằng tài khoản Kaggle của mình (đã xác minh số điện thoại, có token API trong `~/.kaggle/kaggle.json`):

```powershell
.\.venv\Scripts\python.exe -m pip install kaggle
# .env cần CHATBOT_LLM_API_KEY và CHATBOT_NTFY_TOPIC: hai chuỗi ngẫu nhiên dài do mình tự đặt
.\.venv\Scripts\python.exe notebooks/kaggle_serve/build_serve_notebook.py --hours 1.5 --no-wheel
.\.venv\Scripts\kaggle.exe kernels push -p notebooks/kaggle_serve/kernel --accelerator NvidiaTeslaT4
```

Token loại mới (bắt đầu bằng `KGAT_`) phải nằm trong biến `KAGGLE_API_TOKEN`; Kaggle CLI 2.x không nhận nó trong `kaggle.json`, và biến cũ `KAGGLE_KEY` nếu sai sẽ làm lệnh báo thiếu xác thực. Notebook riêng tư được tạo trong tài khoản có token trên máy, chạy trên GPU T4 x2 và tự tắt sau số giờ đã đặt. Sau khoảng 5–8 phút, địa chỉ tunnel được gửi lên ntfy và giao diện tự kết nối. `--no-wheel` bỏ dataset wheel vLLM riêng tư của nhóm; khi đó notebook cài vLLM qua Internet.

Yêu cầu: Python 3.11, Docker Desktop.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe scripts/init_env.py
docker compose up -d
```

Sao chép `.env.example` thành `.env`, điền endpoint tương thích OpenAI cho mô hình teacher và mật khẩu Neo4j.

```powershell
# Thu bài và lọc
.\.venv\Scripts\python.exe -m player_graph.cli discover-v3
.\.venv\Scripts\python.exe -m player_graph.cli collect-v4
.\.venv\Scripts\python.exe -m player_graph.cli screen --snapshot data/processed/snapshot_v6.jsonl
# Trích xuất, dựng graph, thống kê, nạp Neo4j
.\.venv\Scripts\python.exe -m player_graph.cli llm-extract --run-name main_v6 --all --articles data/processed/snapshot_v6.jsonl --workers 6
.\.venv\Scripts\python.exe -m player_graph.cli build-graph --run-name main_v7 --llm-run main_v6
.\.venv\Scripts\python.exe -m player_graph.cli graph-stats --run-name main_v7
.\.venv\Scripts\python.exe -m player_graph.cli import-neo4j --run-name main_v7
# Bộ nhận dạng tên, danh sách cần soát
.\.venv\Scripts\python.exe -m player_graph.cli ner-check --llm-run main_v6 --articles data/processed/snapshot_v6.jsonl
.\.venv\Scripts\python.exe -m player_graph.cli review-list --run-name main_v7
# Mạng chiếu, phân tích mạng
.\.venv\Scripts\python.exe -m player_graph.cli derive-networks --run-name main_v7
.\.venv\Scripts\python.exe -m player_graph.cli network-analysis --run-name main_v7
.\.venv\Scripts\python.exe -m player_graph.cli import-derived --run-name main_v7
# Graph chính từ Qwen: nhập kết quả Kaggle rồi dựng có lọc Wikidata
.\.venv\Scripts\python.exe -m player_graph.cli import-student --run-name student_v4 --articles data/processed/snapshot_v8.jsonl --predictions <các file dự đoán>
.\.venv\Scripts\python.exe -m player_graph.cli build-graph --run-name student_v4 --llm-run student_v4 --confirm-clubs
# Dữ liệu huấn luyện student
.\.venv\Scripts\python.exe -m player_graph.cli export-sft --run-name main_v6 --articles data/processed/snapshot_v6.jsonl
# Kiểm thử
.\.venv\Scripts\python.exe -m pytest -q
```

## Xem graph trên Neo4j

1. Mở Docker Desktop, chạy `docker compose up -d` trong thư mục dự án; Neo4j không tự bật cùng Docker.
2. Mở http://localhost:7474/browser/, đăng nhập `bolt://localhost:7687` bằng tài khoản trong `.env`.
3. Chạy các truy vấn trong `queries/main.cypher`, bắt đầu bằng `CALL db.schema.visualization()`. Luôn giữ `LIMIT`: cơ sở dữ liệu có 51.962 nút, phần lớn là câu bằng chứng và bài báo.

## Giao diện web (hỏi đáp là trung tâm)

Ứng dụng có hội thoại nhiều lượt và bộ nhớ cục bộ theo từng cuộc trò chuyện: hiểu câu hỏi nối tiếp, nhớ chủ đề/sở thích, phục hồi lịch sử khi mở lại và trả lời bằng văn xuôi có nguồn. Xem [hướng dẫn hội thoại và bộ nhớ](docs/CHATBOT_CONVERSATION.md).

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[web]"
docker compose up -d
# Chỉ cần khi Neo4j chưa có graph: nạp bộ dữ liệu công bố trong dataset/ (thay mọi graph đang có)
.\.venv\Scripts\python.exe scripts/load_dataset.py
.\.venv\Scripts\python.exe app/web/server.py
```

Bộ dữ liệu công bố chỉ giữ link bài báo, không giữ câu trích dẫn (bản quyền), nên khi nạp từ `dataset/`, câu trả lời dẫn link bài báo nguồn thay cho câu trích. Bản dựng đầy đủ trong `data/graph/<run>` nạp bằng `player_graph.cli import-neo4j` và giữ câu trích.

Mở http://127.0.0.1:8600. Giao diện gồm FastAPI ([app/web/server.py](app/web/server.py)) và HTML/CSS/JS thuần trong [app/web/static/](app/web/static/), không cần build. API gọi thẳng các module của `player_graph.chatbot`; giao diện không tự sinh hay sửa câu trả lời.

- **Hỏi đáp:** khung hội thoại bên trái, khung đồ thị bên phải. Trước khi gọi mô hình, trang hiện ngay thực thể nhận diện được và hướng xử lý. Mỗi câu trả lời kèm danh sách kết quả với nguồn, đồ thị con và mục "Cách tìm ra câu trả lời" (kế hoạch, số thực thể sau mỗi bước, kiểm tra tự động, Cypher). Câu hỏi về toàn mạng ("Mạng đồng đội chia thành những cộng đồng nào?") được trả lời từ tóm tắt cộng đồng (GraphRAG global) và liệt kê các cộng đồng được trích dẫn; câu hỏi ghép được trả lời từng phần.
- **Chân dung:** bấm vào bất kỳ tên nào, hoặc `Ctrl K` để tìm. Gồm chỉ số mạng, đồ thị quanh nút, hạt nhân cộng đồng và quan hệ trích từ báo.
- **Toàn cảnh:** số liệu mạng, thế giới nhỏ, cộng đồng, lõi k và nhân vật trung tâm.

Trang tự tìm endpoint Qwen3-4B trên Kaggle (qua ntfy) và tự kết nối khi phiên bật. Giao diện theo chế độ sáng/tối của hệ điều hành. Bảng màu bốn loại nút đã kiểm định khả năng phân biệt cho người mù màu, và loại nút còn được phân biệt bằng hình dạng.

## Ứng dụng Streamlit: chân dung node và hỏi đáp đa bước

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[app]"
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

Ứng dụng gồm ba trang:

- **Tổng quan mạng:** thế giới nhỏ (σ, ω), cộng đồng Leiden/Louvain, lõi k-core và hạt nhân từng cộng đồng, nhân vật trung tâm.
- **Chân dung một nút:**
  - bậc, PageRank, chỉ số lõi và cộng đồng của người đó, kèm thứ hạng trong mạng;
  - mạng quan hệ xung quanh;
  - các quan hệ trích từ báo, kèm câu bằng chứng và link bài.
- **Hỏi đáp đa bước:** câu hỏi đi qua các bước sau:
  1. Liên kết thực thể (tên đầy đủ, họ, biệt danh).
  2. Định tuyến sang công cụ phân tích mạng (PageRank, lõi, hạt nhân cộng đồng, đường nối hai người) hoặc sang bộ lập kế hoạch.
  3. Qwen3-4B lập kế hoạch các bước nhảy trên đồ thị bằng **một lần gọi nhanh**.
  4. **Năm kiểm tra tự động** (`src/player_graph/chatbot/verify.py`): dùng đủ thực thể, vai trò, từ khoá quan hệ, loại đáp án, kết quả rỗng.
  5. Chỉ khi có cảnh báo mới lập lại kế hoạch bằng chế độ suy nghĩ.
  6. Code biên dịch kế hoạch sang Cypher, truy vấn, rồi trả lời kèm bằng chứng. Đồ thị con giải thích câu trả lời được vẽ lại.

Cần Neo4j đang chạy và endpoint Qwen3-4B phục vụ bằng vLLM trên Kaggle (`notebooks/kaggle_serve`). Không có endpoint thì hai trang đầu vẫn dùng được.

## Dữ liệu

Bộ dữ liệu công bố nằm trong [`dataset/`](dataset/README.md), sinh lại bằng `python scripts/export_dataset.py`. Bộ này gồm:

- nút, cạnh và link bài nguồn của từng cạnh;
- danh mục bài báo;
- ba mạng suy diễn;
- kết quả phân tích mạng;
- các mẫu đã chấm;
- graph 14B dùng làm đối chứng.

Thư mục `data/` (toàn văn bài báo, câu bằng chứng, cache, kết quả trích xuất thô) không đưa lên repository vì thuộc bản quyền nội dung báo chí.

Bài báo dạng preprint arXiv nằm trong [`reports/arxiv/`](reports/arxiv/README.md).

## Hạn chế đã biết

- Độ chính xác của graph chưa được người chấm độc lập kiểm chứng; mẫu chấm được tạo bằng lệnh `graph-stats`.
- Luật tên giảm được lỗi gán nhầm danh tính nhưng chưa loại hết, nhất là với tên một chữ trùng nhiều người; các số đo bộ nhận dạng tên hiện so với kết quả mô hình, chưa so với người chấm.
- Luật lọc bóng đá nữ chỉ dựa vào câu bằng chứng.
- Cạnh suy diễn phụ thuộc ngày thi đấu trên Wikidata; khoảng 13% giai đoạn thi đấu không dùng được. ω là giá trị xấp xỉ.
- Bộ lọc `--confirm-clubs` loại cả một số cạnh đúng khi Wikidata chưa đầy đủ; luật kiểm tra chiều chưa bao phủ quan hệ cho mượn.
- `PLAYS_FOR` chiếm khoảng 54% số cạnh, phản ánh tần suất trên báo chí.
