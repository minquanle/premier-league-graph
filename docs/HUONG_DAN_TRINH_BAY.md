# Hướng dẫn trình bày và demo

Kịch bản cho buổi bảo vệ theo đề: 20 phút trình bày, 5 phút demo, 5 phút hỏi đáp. Bộ slide có 48 slide trình bày, đi đúng thứ tự thang điểm (mỗi slide một ý, lời nói nằm trong ghi chú người nói); 11 slide sau slide "Phụ lục" chỉ mở khi được hỏi. Mọi số liệu dưới đây lấy từ `dataset/` và đã được đối chiếu lại; mọi câu demo đã chạy thử trên graph nạp từ `dataset/` (commit `b4bc078`).

## 1. Chuẩn bị trước buổi (30 phút trước)

1. Bật Docker Desktop, chạy `docker compose up -d` trong thư mục dự án.
2. Chỉ khi Neo4j chưa có graph: `.\.venv\Scripts\python.exe scripts/load_dataset.py`. Lệnh này xóa graph đang có rồi nạp lại. Nạp xong, Neo4j có 45.922 nút (2.506 thực thể, 6.169 bài, 37.247 assertion).
3. Bật mô hình trên Kaggle (xem README, mục "Hỏi đáp đồ thị qua mô hình Kaggle"). Endpoint cần 5–8 phút mới sẵn sàng, nên bật trước ít nhất 15 phút.
4. Chạy `.\.venv\Scripts\python.exe app/web/server.py`, mở http://127.0.0.1:8600 và hỏi thử một câu.
5. Mở sẵn hai ảnh dự phòng: `reports/arxiv/figures/app_qa.png` và `reports/arxiv/figures/app_portrait.png`.
6. Tùy chọn: `.\.venv\Scripts\python.exe -m pytest -q` phải ra `480 passed`. Nếu báo thiếu `underthesea`, cài lại theo `requirements.lock.txt`.

## 2. Trình bày 20 phút, theo thang điểm

Tổng khoảng 19 phút 20 giây, dư 40 giây. Slide ngăn phần (5, 20, 30) chỉ cần nói một câu. Lời đầy đủ nằm trong ghi chú người nói.

| Slide | Mục trong đề | Điểm | Thời gian | Ý chính cần nói |
|---|---|---|---|---|
| 1–4 | Mở đầu: đạt đề, nội dung, pipeline | | 1:35 | 2.506 nút, 5.074 cạnh, 12 loại, 93,1%, Qwen3-4B; ba phần theo đề. |
| 5–7 | 1. Thu thập và lựa chọn dữ liệu | 0,5 | 1:00 | Báo chí thay vì Wikipedia vì có chuyển nhượng, sa thải, chỉ trích; 28.746 → 6.576 → 6.169 bài; song ngữ. |
| 8–11 | 1. Mô hình nhận dạng thực thể | 0,5 | 1:50 | Qwen3-4B đề xuất người, CLB có kiểu; bộ kiểm tra underthesea, spaCy, từ điển (F1 0,832); gom tên, 98,2% có QID. |
| 12–15 | 1. Mô hình nhận dạng quan hệ | 0,5 | 1:35 | Chưng cất Gemini → Qwen3-4B, F1 0,357 → 0,681; luật ngữ nghĩa; mỗi cạnh có câu bằng chứng. |
| 16–19 | 1. Đánh giá chất lượng đồ thị | 0,5 | 1:45 | LLM chấm theo bài gốc; 55 lỗi, nhầm CLB nhiều nhất; bộ lọc Wikidata; 86,2% → 93,1%. |
| 20–23 | 2. Thế giới nhỏ | 0,5 | 1:20 | Mạng từ báo gần như hai phía nên dựng mạng đồng đội; L = 2,43 gần ngẫu nhiên, C gấp 12 lần, σ = 10,49. |
| 24–25 | 2. Xếp hạng PageRank | 0,5 | 0:50 | CLB: Big Six dẫn đầu; cầu thủ: Lukaku, Welbeck, Moses. |
| 26–29 | 2. Cộng đồng và hạt nhân | 0,5 | 1:45 | Leiden 10 cụm, NMI 0,569; 43-core 665 người; hạt nhân Arsenal k = 38. |
| 30–32 | 3. Mô hình nhỏ ≤ 9B | 1 | 1:05 | Qwen3-4B cho trích xuất (LoRA) và hỏi đáp (bản gốc); 14B tốt hơn chút nhưng vượt 9B. |
| 33–35 | 3. Đồ thị tri thức và GraphRAG | 0,5 | 1:20 | Neo4j giữ nút, cạnh, bằng chứng; truy xuất cục bộ và tóm tắt cộng đồng, ví dụ C7 Arsenal. |
| 36–44 | 3. Ứng dụng suy luận đa bước | 3 | 4:10 | Bước nhảy thay Text2Cypher (21/24 so với 12/24); kế hoạch Saka; V0–V5; 96, 97/100; giao diện, chân dung, đường có điều kiện, bộ nhớ. |
| 45–47 | Ba phép đo, hạn chế, chuyển sang demo | | 1:05 | Ba con số không gộp; ba hạn chế; mở ứng dụng. |
| 48 | Cảm ơn, để trong lúc hỏi đáp | | | |

Mốc canh giờ: hết slide 19 khoảng 7:45; hết slide 29 khoảng 11:40; hết slide 44 khoảng 18:15. Nếu chậm, nói lướt slide 7, 21, 32 và 43–44.

Gợi ý chia người theo phân công: Quân trình bày slide 5–15 (dữ liệu, nhận dạng thực thể và quan hệ) và 30–32 (mô hình 4B); Mi trình bày slide 16–29 (chất lượng, phân tích mạng) và 33–46 (GraphRAG, ứng dụng, kết luận); ai mở đầu thì nhóm tự chọn. Khi bị hỏi, mở slide phụ lục tương ứng.

## 3. Demo 5 phút (sau slide 47)

Hỏi đúng các câu dưới đây; chúng đã được chạy thử trên graph công bố.

**0:00–1:00 · Toàn cảnh.** Mở trang Toàn cảnh, chỉ vào L, C, σ, cộng đồng Leiden và lõi 43-core (số liệu như mục 2).

**1:00–2:30 · Câu hai bước (cần mô hình Kaggle).**
- Hỏi: `Các HLV từng huấn luyện Bukayo Saka đã dẫn dắt những CLB nào?`
- Kết quả đúng: 3 HLV (Arsène Wenger, Unai Emery, Mikel Arteta) và 5 CLB: Arsenal, Aston Villa, Paris Saint-Germain, Sevilla, Villarreal.
- Mở "Cách tìm ra câu trả lời" để chỉ kế hoạch `coaches_of_player → clubs_managed`, số thực thể sau mỗi bước, kết quả kiểm tra và Cypher. Sau đó chỉ đồ thị con.
- Lưu ý khi nói: đây là các CLB mà các HLV của Saka từng dẫn dắt, không phải CLB Saka từng chơi.

**2:30–4:00 · Bộ nhớ, lọc nối tiếp, đường có điều kiện.**
1. `Mình là fan của Arsenal`, rồi `Những ai từng thi đấu cho đội tôi thích?`: ứng dụng hiểu "đội tôi thích" là Arsenal. Câu thứ hai cần mô hình Kaggle để lập kế hoạch.
2. `Ai từng chơi cho ít nhất 4 CLB?` trả về 81 cầu thủ. Hỏi tiếp `Trong nhóm này ai từng khoác áo Liverpool?` còn 17 cầu thủ (James Milner, Luis Suárez, Xabi Alonso…): điều kiện "ít nhất 4 CLB" được giữ lại chứ không lọc trên danh sách đang hiển thị.
3. `Đường đi từ Kane đến Saka qua đúng 2 người trung gian` cho ra Harry Kane → Nicolas Jackson → Calum Chambers → Bukayo Saka. Có 113 đường thỏa điều kiện; ứng dụng trả một đường.

**4:00–5:00 · Giới hạn dữ liệu.**
- Hỏi: `Salah gia nhập Liverpool khi nào?`
- Ứng dụng từ chối có giải thích: mốc thời gian trong dữ liệu là ngày đăng bài, không phải ngày sự kiện. Nói thêm: `PLAYS_FOR` là quan hệ lịch sử, không khẳng định đội hình hiện tại.

**Khi Kaggle mất kết nối:** vẫn chạy được câu "fan của Arsenal", câu "ít nhất 4 CLB" và câu hỏi tiếp về Liverpool, câu đường đi Kane → Saka và câu ngày tháng, vì kết quả do code tính; phần lời văn tự chuyển sang câu trả lời dự phòng có căn cứ. Câu Saka và câu "đội tôi thích" cần mô hình: câu Saka thay bằng ảnh `app_qa.png`, trang chân dung dùng `app_portrait.png`.

## 4. Câu hỏi có thể gặp

**93,1% có đáng tin không?** Đây là ước lượng phân tầng do LLM chấm theo bài báo gốc: 4.300 cạnh giữ lại đúng 92,5% (mẫu 347 cạnh), 774 cạnh thêm mới đúng 96,7% (mẫu 150 cạnh). Có hai hạn chế: chưa có người chấm độc lập, và mẫu giữ lại từng được dùng để thiết kế bộ lọc nên có thể lạc quan. Nhãn chấm nằm trong `dataset/evaluation/`.

**97/100 có phải chatbot đúng 97% không?** Không. Đó là độ khớp kết quả truy vấn khi tên chuẩn được cho sẵn, nên không đo khâu liên kết tên hay câu trả lời văn xuôi. Một lần chạy lại trên máy nhóm ngày 02/12 cũng cho 97/100 trên v2b.

**480 test nghĩa là gì?** Đây là kiểm thử hồi quy (luật, luồng hội thoại, đường đi, HTTP), không phải 480 câu hỏi được chấm.

**Sao số Player/Coach lại khác nhau?** Vai trò gốc trong CSV là 1.950 chỉ Player, 210 chỉ Coach, 69 cả hai, 31 chưa có. Khi nạp Neo4j, nhãn được suy từ các cạnh người đó tham gia, nên ra 2.014 Player, 272 Coach, 58 cả hai và 32 Agent. Đây là hai phép đếm khác nhau.

**Neo4j có bao nhiêu nút?** Nạp từ `dataset/` công bố thì có 45.922 nút (2.506 + 6.169 + 37.247). Con số 52.422 trong báo cáo là của bản dựng đầy đủ, có giữ câu bằng chứng; nó khớp với 2.506 thực thể + 43.697 khẳng định + 6.219 bài trong kho.

**Thế giới nhỏ có phải do cách dựng mạng không?** Một phần là vậy: mỗi đội là một cụm dày nên tạo nhiều tam giác. Báo cáo đã nói rõ điều này. Kết luận cũng giữ nguyên trên bản dựng đầu tiên (σ = 9,23).

**Sao Label Propagation kém?** Thuật toán gộp 1.767/1.783 người vào một cụm, modularity chỉ 0,0004. Lý do là mạng đồng đội quá dày.

**Sao Barcelona, Real Madrid vào top PageRank?** Nhờ 774 cạnh người–CLB ngoài Ngoại hạng Anh được Wikidata xác nhận.

**Sao không dùng mô hình lớn cho toàn bộ?** Đề giới hạn mô hình ≤ 9B. Gemini chỉ tạo nhãn huấn luyện; Qwen3-4B chạy toàn kho trên GPU miễn phí và chạy lại được. Qwen3-14B chỉ dùng để đối chứng (`dataset/comparison_14b/`).

**Sao không để mô hình viết Cypher?** Trên 24 câu test v1, Text2Cypher chỉ đạt 6/24 khi chỉ có lược đồ, 12/24 khi có ví dụ và 14/24 khi có thêm suy nghĩ (`docs/CHATBOT_QA.md`). Mô hình 4B hay viết truy vấn đúng cú pháp nhưng sai chiều quan hệ, nên nhóm cho mô hình chọn bước nhảy có kiểu, còn code tự biên dịch Cypher.
