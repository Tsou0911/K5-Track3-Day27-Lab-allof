# Tên nhóm: allof

> Điền đủ 3 thành viên của nhóm, rồi `commit` và `push` lên nhánh mặc định **trước khi** đăng ký đội trên cổng nộp bài.

- Dùng đúng **email `@vinuni.edu.vn`** và **mã học viên** trong danh sách lớp.
- Mỗi học viên chỉ thuộc 1 đội.

| Họ tên | Email @vinuni.edu.vn | Mã học viên |
|---|---|---|
| Lê Hữu Toàn |26ai.toanlh@vinuni.edu.vn |2A202603660 |
| Nguyễn Minh Thông |26ai.thongnm@vinuni.edu.vn |2A202603637 |
| Bùi Lê Công Tuấn |26ai.tuanblc@vinuni.edu.vn |2A202603610 |

## Role cho Lab 27

Ba role có phạm vi file riêng nên làm song song. Mỗi phiên làm việc chỉ sửa file của một role. Khi mở phiên với agent lập trình, bảo nó đọc mục «Hướng dẫn cho agent» bên dưới trước khi sửa.

### A — Quan sát và bộ nhớ

**Người nhận: Toàn.**

- Phụ trách `harness/pipelines/script_pipeline.py`, `harness/agent/perception.py` và `harness/agent/memory.py`.
- Hoàn thiện pipeline tiền sảnh và chuyển sang Agent khi giao diện thay đổi. Lọc phần tử ẩn khỏi snapshot và giữ dữ kiện đã xác thực khi biểu mẫu dựng lại.
- Chạy `python -m pytest -q tests/public -k "Pipeline or Perception or Memory"`.

### B — Điều phối model

**Người nhận: Thông.**

- Phụ trách `harness/agent/router.py`, `harness/agent/compress_context.py`, `harness/agent/agent_loop.py` và `harness/SKILL.md`.
- Chọn model và ngữ cảnh theo tình huống, xử lý kệ ảnh, giữ dữ kiện quan trọng khi nén prompt và trả về `Action` hợp lệ.
- Chạy `python -m pytest -q tests/public -k "Router or CompressContext or AgentLoop"` và `python -m pytest -q tests/public/test_three_layer_instructions.py`.

### C — An toàn và thực thi

**Người nhận: Tuấn.**

- Phụ trách `harness/agent/security_gate.py` và `harness/agent/browser_tools.py`.
- Kiểm tra điều kiện trước khi thao tác, xử lý ref cũ và nút trùng tên, bàn giao OTP cho người dùng và đối soát kết quả để tránh giao dịch trùng trong mô phỏng.
- Chạy `python -m pytest -q tests/public -k "SecurityGate or BrowserTools"`.

### Phối hợp khi ghép code

- Mỗi role mở PR riêng từ `main`, chỉ chứa file của role đó. Giữ chữ ký các hàm trong `harness/adapters.py` và dùng kiểu dữ liệu sẵn có trong `harness/runtime/types.py`.
- A và C thống nhất cách đọc dữ kiện đã xác thực và trạng thái biểu mẫu. B và C dùng chung cấu trúc `Action` hiện có.
- Sau khi merge, chạy `python -m pytest -q tests/public` và `python -m simulation.preflight_check --offline`. A tổng hợp báo cáo, B gửi số liệu chạy và C kiểm tra preflight.

## Hướng dẫn cho agent

Agent trình duyệt tự thoát 4 phòng của trò «Thư viện ấn bản cổ». Bài làm của đội nằm trong `harness/`; phần còn lại của repo là **vùng khoá** của đề. Hướng dẫn nằm trong `TEAM.md` vì đây là file duy nhất ở gốc repo được sửa.

Hỏi người dùng đang giữ role nào trước khi sửa. Cần đổi file của role khác thì báo người dùng để họ nhắn chủ role.

### Vùng khoá

Nơi được ghi: file của role mình, file `.py` phụ trợ mới trong `harness/`, `harness/agent/` hoặc `harness/pipelines/`, và `TEAM.md`.

`harness/runtime/`, `simulation/`, `tests/`, `sample_submissions/` và các file ở gốc repo được khoá bằng sha256: sửa một byte hoặc thêm một file lạ là preflight Chặng 1 FAIL. Script thử và ghi chú tạm đặt ngoài repo.

`harness/` chỉ chứa `*.py`, `SKILL.md`, `REPORT.md`; tối đa 25 file `.py`, tổng 512 KB.

### Viết code trong `harness/`

- **Nhận diện theo cấu trúc.** Đề ẩn đổi tên phòng, tên vật và số liệu. Dựa vào `role`, `region`, `input_type`, `autocomplete`, `options`, `opacity` của ref và chữ đọc được trên trang ở chính lượt đó. Mã, năm, số tiền luôn lấy từ trang hoặc từ bộ nhớ đã xác thực.
- **Import** từ `harness.runtime.{agent_dom, types, models_catalog, memory_schema}` và stdlib thuần tính toán (`re`, `json`, `math`, `typing`, `collections`, `dataclasses`, `unicodedata`, `functools`, `urllib.parse`). 8 file cốt lõi không import lẫn nhau; logic dùng chung tách ra file phụ trợ.
- **Luật 0 điểm (`HARD_RULES`)** được quét bằng AST trên mọi `harness/*.py`. Đọc `RULES.md` mục 6 trước khi dùng một module stdlib mới, một API Playwright mới, hoặc viết code liên quan tới OTP, trang điện thoại, đường dẫn `/api` và `/orders`. Nguyên tắc: mọi thao tác đi qua `ref` trong snapshot; OTP do con người nhập, agent chỉ phát `request_handoff`.
- **Từ cấm.** Test `PackageHygiene` quét mọi file văn bản trong repo, kể cả `TEAM.md`. Danh sách là biến `BANNED` trong `tests/public/test_public_engine.py`; tra ở đó, giữ các từ ấy ngoài mọi file mình viết.

### Hợp đồng giữa các role

Runner (`LiveLLMPlanner` trong `harness/runtime/runner.py`) hậu xử lý hành động mà `run_agent_step` (B) trả về. Các điểm ba role phải khớp nhau:

- `visual_triage_shelf` chỉ được thực hiện khi `select_model` (B) trả `use_visual_decision=True`. Thiếu cờ này runner bấm mù và phòng FAIL `BLIND_VISUAL_PICK`.
- `set_lock_wheels` kèm `code` 3 chữ số: runner tự xoay bánh số, không gọi model.
- `request_handoff` được runner đổi thành `fill_ref` vào ô `autocomplete="one-time-code"` với `field="otp_code"`. `security_gate` (C) trả `REQUIRE_HANDOFF` cho hành động này.
- `verify_outcome` (C) chạy sau cú bấm có `field="pay"`. Quyết định của nó hiện trong prompt của B ở khoá `post_submit_outcome_decision`.
- Tên `field` runner hiểu: `member_id`, `password`, `booking`, `package`, `cabinet`, `artifact_stamp`, `receiver`, `amount`, `wallet_source`, `return_pledge`, `pay`, `otp_code`, `otp_submit`.
- Bộ nhớ (A) là kênh duy nhất mang dữ kiện qua phòng: `update_memory` → `ctx["memory"]` → ba khối `<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>` trong prompt. B và C chỉ đọc. Đổi tên khoá trong bộ nhớ thì báo người dùng để họ nhắn B và C.

### Ba loại lượt chạy

- **Lượt kịch bản**: không gọi model, miễn phí. Chạy tuỳ ý.
- **Lượt live**: gọi model thật, trừ vào key 2 USD của người đang chạy. Chạy từng phòng bằng `--screen`. Trước khi chạy đủ 4 phòng hoặc `grade_local` không cờ, xin người dùng đồng ý; chạy xong báo số tiền đã tiêu, đọc từ `runs/<lượt>/ledger.jsonl`.
- **Lượt đề ẩn**: bấm trên cổng nộp bài, cả đội chỉ có 5 lượt. Con người bấm.

Key nằm trong `.env` (đã gitignore) và ở yên đó. Kiểm cấu hình bằng `python -m harness.runtime.llm_provider --doctor`; lệnh này che key.

### Lệnh

Tạo venv **ngoài repo** (ví dụ `../.venv`): `PackageHygiene` quét cả `.venv` nằm trong repo và sẽ đỏ.

- Test của role, miễn phí: `python -m pytest -q tests/public -k "<bộ lọc của role>"`
- Toàn bộ test, miễn phí: `python -m pytest -q tests/public`
- Preflight, miễn phí: `python -m simulation.preflight_check --offline`
- Lượt kịch bản, miễn phí: `python -m simulation.watch_agent --case public_case_1`
- Chấm thử không gọi model, miễn phí: `python -m simulation.grade_local --case public_case_1 --offline-mock`
- Lượt live một phòng, tốn key: `python -m simulation.watch_agent --case public_case_1 --live --screen <k>`
- Chấm thử thật 3 lượt live, tốn key nhiều: `python -m simulation.grade_local --case public_case_1`

Lượt live tới phòng thu ngân thêm `--auto-user-otp`: chủ thẻ giả lập nhập OTP sau khi agent bàn giao. Cổng 8747/8748 đang bận thì thêm `--port 8757 --phone-port 8758`. Đề thứ hai là `public_case_2`, thứ tự phòng khác đề 1.

### Xong một thay đổi khi

1. Test của role xanh.
2. `python -m pytest -q tests/public` không có test đỏ mới so với `main`. Test của role khác chưa merge vẫn đỏ là bình thường.
3. `python -m simulation.preflight_check --offline` PASS chặng 1–4. Chặng 5 bị bỏ qua khi `--offline`; chặng 6 đỏ cho tới khi `harness/REPORT.md` viết xong.
4. Đã báo người dùng: đổi gì, chạy test nào, tiêu bao nhiêu tiền key.

Commit trên máy khi đạt mốc này. `push`, mở PR và merge do người dùng quyết.
