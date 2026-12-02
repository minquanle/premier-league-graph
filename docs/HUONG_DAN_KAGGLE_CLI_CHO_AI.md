# Hướng dẫn làm việc với Kaggle trên máy này (dành cho AI/agent)

Tài liệu này mô tả hiện trạng máy và cách dùng Kaggle CLI với nhiều tài khoản. **Không chứa token.** Không bao giờ in token ra màn hình, ghi vào code, commit lên Git hay dán vào chat.

## 1. Môi trường

| Mục | Giá trị |
|---|---|
| Hệ điều hành | Windows 11; shell khuyên dùng: Git Bash (cú pháp POSIX) |
| Kaggle CLI | Bản 2.2.5, nằm trong venv của dự án: `C:\Player_graph\.venv\Scripts\kaggle.exe` (trong Git Bash: `/c/Player_graph/.venv/Scripts/kaggle.exe`) |
| Python dự án | `C:\Player_graph\.venv\Scripts\python.exe` |
| Kiểu xác thực | **API token dạng chuỗi** (Settings → API Tokens → Generate New Token), lưu trong file `access_token`, không phải `kaggle.json` kiểu cũ |

## 2. Ba tài khoản

| Tài khoản (username) | File token | Cách gọi CLI |
|---|---|---|
| `lequann` | `~/.kaggle/access_token` | Mặc định, không cần thêm gì |
| `letuannnnnnn` | `~/.kaggle2/access_token` | `KAGGLE_API_TOKEN="$(cat ~/.kaggle2/access_token)" kaggle ...` |
| `lhoangmai` (hiển thị `LHoangMai`) | `~/.kaggle3/access_token` | `KAGGLE_API_TOKEN="$(cat ~/.kaggle3/access_token)" kaggle ...` |

`~` là `C:\Users\lmq`.

**Quan trọng:**
- **Không dùng `KAGGLE_CONFIG_DIR`** để chuyển tài khoản: với kiểu token mới, CLI vẫn đăng nhập bằng `lequann`. Đã kiểm tra thực tế. Chỉ `KAGGLE_API_TOKEN` là có tác dụng.
- Truyền token bằng `$(cat ...)` ngay trong lệnh để token không xuất hiện trong output. Không `echo` token.
- Kiểm tra đang ở tài khoản nào bằng lệnh chỉ đọc, ví dụ: `KAGGLE_API_TOKEN="$(cat ~/.kaggle2/access_token)" kaggle kernels list --mine --page-size 3` (cột `author` cho biết tài khoản).

## 3. Giới hạn và quy tắc

- Mỗi tài khoản chạy tối đa **2 phiên GPU nền** cùng lúc (lỗi `Maximum batch GPU session count of 2 reached`); hạn mức GPU khoảng 30 giờ mỗi tuần; một phiên tối đa 12 giờ.
- Dataset và notebook **private** của tài khoản nào thì chỉ tài khoản đó đọc được. Muốn dùng ở tài khoản khác: tải lên lại dưới tài khoản đó, hoặc chủ sở hữu thêm cộng tác viên (Settings → Sharing trên web). Thêm cộng tác viên **không** cho phép chạy bằng hạn mức GPU của tài khoản kia; phiên chạy dùng hạn mức của tài khoản sở hữu token gọi lệnh.
- Dataset luôn để **private** (dữ liệu có trích bài báo). Hỏi người dùng trước khi: tạo hoặc cập nhật dataset, đẩy và chạy notebook (tốn hạn mức GPU), xóa bất cứ thứ gì.
- Bật Internet cho notebook cần tài khoản đã xác minh số điện thoại.

## 4. Lệnh thường dùng

Trên Windows, chạy `datasets create` / `kernels push` **từ bên trong thư mục** (`cd thư_mục && kaggle ... -p .`). Truyền đường dẫn tuyệt đối có ổ đĩa vào `-p` từng gây lỗi đường dẫn tạm của CLI.

```bash
kaggle datasets list --mine
kaggle datasets files <owner>/<dataset>
# tạo dataset mới: thư mục có dataset-metadata.json {"title","id":"<owner>/<slug>","licenses":[{"name":"other"}]}
cd <thư_mục> && kaggle datasets create -p .
kaggle datasets status <owner>/<dataset>

# notebook: thư mục có file .ipynb và kernel-metadata.json
cd <thư_mục> && kaggle kernels push -p . --accelerator NvidiaTeslaT4 -t <giây_tối_đa>
kaggle kernels status <owner>/<kernel>
kaggle kernels output <owner>/<kernel> -p <thư_mục_đích> --file-pattern '<regex>'
```

`kernel-metadata.json` mẫu:
```json
{"id": "<owner>/<slug>", "title": "<slug>", "code_file": "x.ipynb", "language": "python",
 "kernel_type": "notebook", "is_private": true, "enable_gpu": true, "enable_internet": true,
 "dataset_sources": ["<owner>/<dataset>"], "kernel_sources": ["<owner>/<kernel>"],
 "model_sources": ["qwen-lm/qwen-3/transformers/4b/1"], "competition_sources": []}
```

- `--accelerator NvidiaTeslaT4` là GPU T4 x2. Tài khoản hiện chỉ có T4.
- `kernels output` chỉ tải được **sau khi phiên kết thúc**; khi đang chạy không đọc được log. Output có file mô hình lớn (vài GB) thì dùng `--file-pattern` để chỉ tải file cần (ví dụ `'train_log\.json$'`).
- Gắn output của notebook khác làm input bằng `kernel_sources` (ví dụ notebook phục vụ dùng mô hình đã gộp từ notebook train).

## 5. Bài học khi chạy trên Kaggle T4 (đã gặp thực tế)

- Ảnh Kaggle hiện dùng **Python 3.13**. Bộ wheel offline `huudong2003uet/vllm-wheel` là **cp312**, chỉ cài được khi ghim môi trường Python 3.12 trên web. Không ghim thì cài `vllm==0.28.0` qua Internet (khoảng 3,5 phút), đã chạy được trên 3.13.
- vLLM trên T4 x2: `--tensor-parallel-size 2 --dtype half`. Với Qwen3-4B, `--gpu-memory-utilization 0.90` và mặc định 256 câu song song bị tràn bộ nhớ ở bước warmup; dùng `0.85` và `--max-num-seqs 32–48`.
- Huấn luyện LoRA trên T4 (không có bf16, không có FlashAttention-2): fp16 + LoRA fp32; tắt math SDPA và để transformers tự nhân bản K/V cho GQA; tính loss theo khúc để không tràn bộ nhớ vì logits; vá kiểm tra `torchao` của peft; `transformers` 5 đã bỏ `group_by_length`. Xem `notebooks/kaggle_t4/train_qwen3_4b_lora_t4.py`.
- Theo dõi phiên chạy nền: thăm dò `kernels status` mỗi 1 phút trong một tiến trình nền; dừng khi trạng thái là `COMPLETE`, `ERROR` hoặc `CANCEL`.

## 6. Mở mô hình trên Kaggle ra ngoài (tunnel)

- Notebook `lequann/player-graph-qwen3-4b-serve` chạy vLLM (có `--api-key`), mở **cloudflared quick tunnel** và gửi địa chỉ công khai lên **ntfy.sh** (vì không đọc được log khi phiên đang chạy).
- Khóa API và tên kênh ntfy nằm trong `C:\Player_graph\.env`: `CHATBOT_LLM_API_KEY`, `CHATBOT_NTFY_TOPIC`. Không in ra.
- Dựng notebook: `python notebooks/kaggle_serve/build_serve_notebook.py --hours 0.6` (thư mục `kernel/` sinh ra có chứa khóa nên đã nằm trong `.gitignore`).
- Thử từ máy: `python scripts/test_remote_llm.py` (chờ địa chỉ trên ntfy rồi gọi `/v1/chat/completions`). Đã thử thành công: khoảng 1 giây mỗi câu thường, khoảng 10 giây khi bật thinking.

## 7. Tài nguyên hiện có của dự án Player Graph (tài khoản `lequann`)

| Loại | Tên | Nội dung |
|---|---|---|
| Dataset | `lequann/player-graph-sft-v6` | Dữ liệu huấn luyện trích xuất quan hệ (train/val/test/test_eval) |
| Dataset | `lequann/player-graph-qwen3-4b-infer` | 6.843 đoạn văn toàn kho + 200 mẫu test |
| Dataset | `lequann/qwen-3-trained` | Adapter Qwen3-14B cũ |
| Notebook | `lequann/player-graph-qwen3-4b-lora-t4` | Train Qwen3-4B LoRA; output gồm adapter và mô hình đã gộp `qwen3_4b_player_graph_merged` |
| Notebook | `lequann/player-graph-qwen3-4b-infer-vllm` | vLLM chạy mô hình đã fine-tune trên test và toàn kho, cùng mô hình gốc trên test |
| Notebook | `lequann/player-graph-qwen3-4b-serve` | Phục vụ Qwen3-4B qua tunnel |
