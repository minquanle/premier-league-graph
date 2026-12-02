# Hội thoại và bộ nhớ

Ứng dụng web và Streamlit cùng dùng `ConversationService` để hiểu và trả lời một cuộc hội thoại. `pipeline.ask` vẫn là luồng truy vấn độc lập, dùng được cho benchmark cũ.

## Hành vi

- Mỗi cuộc trò chuyện có bộ nhớ riêng, tiếp tục được sau khi tải lại trang hoặc khởi động lại ứng dụng.
- Nhớ chủ đề, câu hỏi đã làm rõ, kết quả gần nhất, tên người dùng, CLB yêu thích nếu được giới thiệu, ghi chú được yêu cầu lưu và cách trả lời ngắn/chi tiết.
- Sở thích được nhận diện trước luồng truy vấn bóng đá: “tôi rất thích liver”, “mình là fan của Liverpool” lưu cùng tên chuẩn; “tôi thích đội bóng nào”, “đội bóng yêu thích của tôi”, “dội tôi thích” đều hỏi lại bộ nhớ. Cách nói lạ được phân loại ý định bằng mô hình với dữ liệu trả về có cấu trúc; không cho phép tự tạo CLB hoặc biến câu hỏi thành thông tin mới. Hội thoại cũ có thể phục hồi lời khai sở thích đã bị bỏ sót từ chính câu người dùng viết.
- “Ai từng huấn luyện anh ấy?” dùng nhân vật trong ngữ cảnh. “Còn Chelsea thì sao?” giữ ý câu hỏi trước và đổi CLB.
- “Người thứ hai…” chọn theo thứ tự tên đã hiển thị trong câu trả lời, không lấy tùy tiện một người theo thứ tự truy vấn.
- Khi chưa rõ người được nhắc tới, trợ lý hỏi lại; có thể chọn tên hoặc số thứ tự trong các lựa chọn.
- “Ngắn gọn hơn”, “giải thích kỹ hơn”, “nguồn đâu?” dùng lại kết quả và bằng chứng vừa lấy. Câu trả lời trước không trở thành sự thật mới.
- Câu hỏi toàn dữ liệu không cần tên riêng: “những ai từng chơi cho 4 câu lạc bộ trở lên”, “HLV nào từng dẫn dắt ít nhất 4 CLB”, “CLB nào có trên 20 cầu thủ”. Đếm tên khác nhau, phân biệt điều kiện lọc với số kết quả hiển thị; có tổng số khớp và danh sách dùng để tính.
- “Trong số đó ai từng chơi cho Liverpool?” giữ định nghĩa toàn bộ tập kết quả trước, thêm điều kiện Liverpool rồi mới giới hạn hiển thị. “Còn Chelsea?” đổi điều kiện CLB cuối cùng; “trong số đó ai chơi cho Chelsea?” thêm giao với Chelsea. Bộ nhớ lưu điều kiện truy vấn, không dùng danh sách tên trong văn bản làm sự thật mới.
- Chào hỏi, hướng dẫn, giải thích một số khái niệm và xem lại bộ nhớ hoạt động khi endpoint mô hình chưa bật. Truy vấn bóng đá mới vẫn cần Neo4j và Qwen3-4B.

## Chạy ứng dụng

```powershell
.\.venv\Scripts\python.exe app/web/server.py
```

Mở `http://127.0.0.1:8600`. Chọn hoặc tạo cuộc trò chuyện ở thanh phía trên. Trình duyệt giữ ID đang mở; nội dung lưu cục bộ trên máy chạy ứng dụng. Nút Xóa xóa cả lịch sử và bộ nhớ tương ứng. Cuộc trò chuyện mới không kế thừa thông tin của cuộc cũ.

Streamlit dùng cùng tầng hội thoại:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

## Luồng xử lý

1. Đọc bộ nhớ; xử lý chào hỏi, sở thích và yêu cầu nhớ lại.
2. Giải quyết đại từ, thứ tự tên và câu hỏi nối tiếp bằng quy tắc; dùng Qwen viết lại câu độc lập khi cần thêm ngữ cảnh. Tên mới phải đến từ câu hiện tại hoặc ngữ cảnh được phép; chưa rõ thì hỏi lại.
3. Liên kết thực thể và truy vấn graph qua bộ lập kế hoạch/công cụ hiện có. Câu giới thiệu lấy chân dung và quan hệ của node.
4. Qwen viết câu trả lời tiếng Việt từ các dòng dữ liệu và bằng chứng của lượt này. Tham chiếu dòng được kiểm tra, đổi thành link bài thật; mã dòng không thay thế tên người. Số liệu ngoài dữ liệu và link tự sinh bị từ chối; khi không tạo được văn bản hợp lệ, trả lời bằng câu dựng từ dữ kiện.
5. Lưu câu hỏi, câu trả lời và trạng thái ngữ cảnh theo một giao dịch. Chi tiết dữ liệu, nguồn và truy vấn nằm trong phần mở rộng.

Nhánh tổng quan lấy số liệu cộng đồng tính từ graph, không dùng số lượng trong đoạn tóm tắt cũ do LLM sinh. Danh sách thành viên minh họa được phân biệt với kích thước toàn hạt nhân.

## Lưu trữ và giới hạn

- SQLite: `data/chatbot/conversations.sqlite3`, đã được Git bỏ qua. Không thêm dịch vụ bộ nhớ hoặc vector database.
- Bộ nhớ giữ chủ đề/kết quả mới nhất và sở thích theo cuộc trò chuyện. Ngữ cảnh gửi cho mô hình giới hạn tối đa 8 lượt gần nhất và rút gọn văn bản.
- API phục hồi tối đa 100 lượt gần nhất; các lượt cũ vẫn ở cơ sở dữ liệu. API danh sách trả 50 cuộc gần nhất.
- Không lưu reasoning của mô hình. Thông tin tự khai như tên và CLB yêu thích được giữ riêng với dữ kiện bóng đá truy xuất.
- Kiểm tra mã dẫn nguồn và số liệu không chứng minh mọi diễn giải đều đúng nghĩa. Chất lượng dữ liệu và đánh giá hội thoại đầu cuối cần được theo dõi riêng, không gộp vào điểm benchmark truy vấn cũ.

## API

- `POST /api/conversations`: tạo cuộc trò chuyện.
- `GET /api/conversations`: danh sách đã lưu.
- `GET /api/conversations/{id}`: phục hồi lịch sử và ngữ cảnh công khai.
- `DELETE /api/conversations/{id}`: xóa lịch sử và bộ nhớ tương ứng.
- `POST /api/ask`: `{"question":"Ai huấn luyện anh ấy?", "conversation_id":"..."}`. Có thể bỏ ID ở lượt đầu; server trả ID mới.

## Kiểm chứng

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

`tests/test_conversation.py` kiểm tra lưu/mở lại, cách ly cuộc trò chuyện, tên riêng/sở thích, đại từ, câu tỉnh lược, hỏi lại, thứ tự tên hiển thị, câu trả lời có nguồn và HTTP API. Không dùng nhãn benchmark để viết lại câu hỏi hoặc sửa câu trả lời.

Đợt rà soát hội thoại ngày 02/12/2026 bổ sung kiểm tra tên người dùng (không ghi đè bằng câu “tôi tên gì”), lời nhắc “đừng quên”, sở thích ngoài bóng đá, chọn CLB bằng số, quy chiếu “đội đó” và việc sở thích mới không bị lịch sử cũ ghi đè. Câu xin nguồn có dấu câu hoặc diễn đạt khác dùng lại bằng chứng đã truy xuất. Các lượt hỏi đội hình/HLV hiện tại cần nguồn cập nhật nên không dùng quan hệ lịch sử để khẳng định hiện tại. Lọc phủ định trong tập kết quả được thực hiện bằng NOT EXISTS; thiếu cạnh chỉ có nghĩa chưa ghi nhận trong kho dữ liệu. Phép hợp hoặc phủ định chưa xác định nhóm ban đầu yêu cầu làm rõ thay vì âm thầm chạy phép giao/quan hệ dương.
