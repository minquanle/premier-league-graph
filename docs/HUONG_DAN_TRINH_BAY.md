# Hướng dẫn trình bày và demo

Kịch bản cho buổi bảo vệ: trình bày theo bộ slide 47 trang (mỗi trang một ý, lời nói nằm trong ghi chú người nói của từng slide), demo 5 phút theo slide 46, và các câu hỏi có thể gặp. Mọi số liệu dưới đây lấy từ `dataset/` và đã được đối chiếu lại; mọi câu demo đã chạy thử trên graph nạp từ `dataset/` (commit `b4bc078`).

## 1. Chuẩn bị trước buổi (30 phút trước)

1. Bật Docker Desktop, chạy `docker compose up -d` trong thư mục dự án.
2. Chỉ khi Neo4j chưa có graph: `.\.venv\Scripts\python.exe scripts/load_dataset.py`. Lệnh này xóa graph đang có rồi nạp lại. Nạp xong, Neo4j có 45.922 nút (2.506 thực thể, 6.169 bài, 37.247 assertion).
3. Bật mô hình trên Kaggle (xem README, mục "Hỏi đáp đồ thị qua mô hình Kaggle"). Endpoint cần 5–8 phút mới sẵn sàng, nên bật trước ít nhất 15 phút.
4. Chạy `.\.venv\Scripts\python.exe app/web/server.py`, mở http://127.0.0.1:8600 và hỏi thử một câu.
5. Mở sẵn hai ảnh dự phòng: `reports/arxiv/figures/app_qa.png` và `reports/arxiv/figures/app_portrait.png`.
6. Tùy chọn: `.\.venv\Scripts\python.exe -m pytest -q` phải ra `480 passed`. Nếu báo thiếu `underthesea`, cài lại theo `requirements.lock.txt`.

## 2. Trình bày 20 phút

Mỗi slide chỉ có một ý và ít chữ, nên khoảng 25 giây một slide. Lời cần nói cho từng slide nằm trong ghi chú người nói.

| Slide | Phần | Thời gian | Ý chính cần nói |
|---|---|---|---|
| 1–3 | Mở đầu, đạt đề bài, pipeline | 1,5 phút | 2.506 nút, 5.074 cạnh, 12 loại quan hệ, 93,1%, Qwen3-4B. Gemini 3 Flash chỉ tạo nhãn. |
| 4–6 | Dữ liệu | 1,5 phút | 28.746 bài ứng viên → 6.576 bài sạch → 6.169 bài đóng góp cạnh. VnExpress chiếm 85%. |
| 7–13 | Lược đồ và trích xuất | 3 phút | 12 loại cạnh có chiều; vai trò gốc 1.950 / 210 / 69 / 31. F1 lenient 0,357 → 0,681. Mỗi cạnh truy ngược về bài báo. |
| 14–20 | Liên kết và chất lượng | 3 phút | 2.461/2.506 nút có QID. 86,2% → 93,1% (KTC 90,8–95,5%). Ví dụ Igor Thiago. Bộ lọc: −2.042, −147, −230, +774. |
| 21–33 | Phân tích mạng | 5 phút | Mạng trích từ báo gần như hai phía; σ = 10,49; Leiden 10 cụm, NMI 0,569; 43-core 665 người; Lukaku, Milner, Ranieri. |
| 34–43 | Hỏi đáp | 4 phút | Lập kế hoạch 21/24 so với Text2Cypher 12/24; V0–V5; suy nghĩ có chọn lọc; 96 và 97/100 khi tên cho sẵn; ngày đăng không phải ngày sự kiện. |
| 44–47 | Ba phép đo, hạn chế, demo, kết | 2 phút | Ba con số không gộp thành một điểm; ba hạn chế; chuyển sang demo. |

Gợi ý chia người theo phân công: Quân trình bày slide 4–13 (dữ liệu, trích xuất), Mi trình bày slide 14–43 (chất lượng, phân tích mạng, hỏi đáp); ai mở đầu và demo thì nhóm tự chọn.

## 3. Demo 5 phút (slide 20)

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
