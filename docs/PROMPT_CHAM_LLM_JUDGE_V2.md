# Prompt chấm bổ sung: 150 cạnh mới của graph student_4b_v2

Gửi kèm file `reports/sample_v2_added_150.csv` (không có trên GitHub). Dùng cùng mô hình chấm với lần trước (Claude Opus 5.5) để hai kết quả gộp được với nhau.

---

````text
Bạn là người chấm độc lập (LLM-as-judge) cho một đồ thị tri thức về bóng đá. Tôi gửi kèm file sample_v2_added_150.csv gồm 150 cạnh, các cột: stt, relation_id, subject, relation, object, evidence_count, urls (tối đa 3 link bài báo làm bằng chứng, cách nhau bằng |).

Với mỗi cạnh, mở các bài báo trong cột urls (lần lượt, chỉ cần một bài ủng hộ là đủ) và chấm cạnh theo NỘI DUNG BÀI BÁO, không theo hiểu biết bóng đá của bạn. Bài viết tiếng Việt hoặc tiếng Anh; tên có thể viết khác (MU = Manchester United, tên không dấu...).

Ý nghĩa quan hệ (chủ thể → đối tượng):
- PLAYS_FOR: cầu thủ → CLB, đang/đã thi đấu cho CLB
- TRANSFERRED_TO: cầu thủ → CLB nhận, chuyển nhượng (đã hoàn tất hoặc được công bố)
- LOANED_TO: cầu thủ → CLB nhận, cho mượn
- EXTENDED_CONTRACT_WITH: người → CLB, gia hạn hợp đồng
- MANAGES: HLV → CLB, đang/đã dẫn dắt (HLV tạm quyền tính là đúng; trợ lý, HLV đội trẻ là sai)
- APPOINTED_MANAGER_OF: HLV → CLB, được bổ nhiệm làm HLV
- DISMISSED_MANAGER: CLB → HLV, CLB sa thải HLV

Nhãn:
- D (đúng): đúng người, đúng CLB, đúng loại quan hệ, đúng chiều, và bài báo nêu rõ hoặc ngụ ý rõ ràng quan hệ đó tại thời điểm đăng.
- S (sai): bài báo đọc được nhưng không ủng hộ cạnh.
- K (không đủ căn cứ): không mở được bài nào, hoặc bài quá mơ hồ.
Nếu S, ghi loai_loi bằng MỘT mã: sai_nguoi, sai_clb, sai_chieu, sai_loai, khong_phai_su_that, khac.

Quy tắc giống lần chấm trước: quan hệ trong quá khứ ("cựu cầu thủ", "từng dẫn dắt") tính là đúng với PLAYS_FOR/MANAGES; CLB bán bị ghi là CLB nhận là sai_clb; tên chỉ có họ mà thực thể là người khác cùng họ là sai_nguoi.

Đầu ra:
File 1: cham_llm_judge_v2_added_150.csv (UTF-8), đúng 150 dòng theo thứ tự stt, các cột:
stt,relation_id,subject,relation,object,nhan,loai_loi,url_da_doc,ghi_chu
(ghi_chu tối đa 25 từ, không chép đoạn dài từ bài báo)

File 2: cham_llm_judge_v2_added_150_meta.json:
{"judge_model": "...", "date": "YYYY-MM-DD", "n": 150, "counts": {"D": 0, "S": 0, "K": 0}, "error_types": {}, "articles_opened": 0, "articles_failed": 0, "notes": "..."}

Cuối cùng in ra số D/S/K và precision = D / (D + S).
````
