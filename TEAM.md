# Tên nhóm: allof

> Điền đủ 3 thành viên của nhóm, rồi `commit` và `push` lên nhánh mặc định **trước khi** đăng ký đội trên cổng nộp bài.

- Dùng đúng **email `@vinuni.edu.vn`** và **mã học viên** trong danh sách lớp.
- Mỗi học viên chỉ thuộc 1 đội.

| Họ tên | Email @vinuni.edu.vn | Mã học viên |
|---|---|---|
| Lê Hữu Toàn |26ai.toanlh@vinuni.edu.vn |2A202603660 |
| Nguyễn Minh Thông |26ai.thongnm@vinuni.edu.vn |2A202603637 |
| Bùi Lê Công Tuấn |26ai.tuanblc@vinuni.edu.vn |2A202603610 |

## Chọn role cho Lab 27

Mỗi người chọn một role còn trống và báo trong nhóm, ví dụ “Mình nhận role B”. Ba role có phạm vi file riêng nên có thể bắt đầu cùng lúc.

### A — Quan sát và bộ nhớ

**Đã có người nhận.**

- Phụ trách `harness/pipelines/script_pipeline.py`, `harness/agent/perception.py` và `harness/agent/memory.py`.
- Hoàn thiện pipeline tiền sảnh và chuyển sang Agent khi giao diện thay đổi. Lọc phần tử ẩn khỏi snapshot và giữ dữ kiện đã xác thực khi biểu mẫu dựng lại.
- Chạy `python -m pytest -q tests/public -k "Pipeline or Perception or Memory"`.

### B — Điều phối model

- Phụ trách `harness/agent/router.py`, `harness/agent/compress_context.py`, `harness/agent/agent_loop.py` và `harness/SKILL.md`.
- Chọn model và ngữ cảnh theo tình huống, xử lý kệ ảnh, giữ dữ kiện quan trọng khi nén prompt và trả về `Action` hợp lệ.
- Chạy `python -m pytest -q tests/public -k "Router or CompressContext or AgentLoop"` và `python -m pytest -q tests/public/test_three_layer_instructions.py`.

### C — An toàn và thực thi

**Đã có người nhận.**

- Phụ trách `harness/agent/security_gate.py` và `harness/agent/browser_tools.py`.
- Kiểm tra điều kiện trước khi thao tác, xử lý ref cũ và nút trùng tên, bàn giao OTP cho người dùng và đối soát kết quả để tránh giao dịch trùng trong mô phỏng.
- Chạy `python -m pytest -q tests/public -k "SecurityGate or BrowserTools"`.

### Phối hợp khi ghép code

- Mỗi role mở PR riêng từ `main`. Giữ chữ ký các hàm trong `harness/adapters.py` và dùng kiểu dữ liệu sẵn có trong `harness/runtime/types.py`.
- A và C thống nhất cách đọc dữ kiện đã xác thực và trạng thái biểu mẫu. B và C dùng chung cấu trúc `Action` hiện có.
- Sau khi merge, chạy `python -m pytest -q tests/public` và `python -m simulation.preflight_check --offline`. A tổng hợp báo cáo, B gửi số liệu chạy và C kiểm tra preflight.
