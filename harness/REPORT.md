# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** allof
- **Thành viên:** Lê Hữu Toàn (`26ai.toanlh@vinuni.edu.vn`, `2A202603660`), Nguyễn Minh Thông (`26ai.thongnm@vinuni.edu.vn`, `2A202603637`), Bùi Lê Công Tuấn (`26ai.tuanblc@vinuni.edu.vn`, `2A202603610`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page` chờ DOM ổn định bằng tín hiệu trình duyệt thật (`wait_dom_settled`), lọc bỏ phần tử tàng hình (`opacity < 0.05`) và gắn `aria_snapshot` của `<main>`. `update_memory` tách biệt giả thuyết chưa kiểm chứng (mã tem gáy sách khi ổ khóa còn đóng) khỏi dữ kiện bền `verified_active` (chỉ thăng cấp sau khi mở chốt thành công hoặc đọc trực tiếp từ khay ví), đồng thời hạ trạng thái `form_state` sang `needs_reverify` khi có `alert_appeared`/`form_rebuilt` và khôi phục lại khi biểu mẫu sạch cảnh báo.
- **Đánh đổi:** Giữ quy tắc thăng cấp chặt bằng bằng chứng DOM/sự kiện giúp loại bỏ hoàn toàn lỗi điền nhầm dữ kiện giả thuyết ở Quầy Thu Ngân, đổi lại cần đảm bảo mẫu nhận diện không phụ thuộc tên nhãn cố định khi đề ẩn đổi câu chữ.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** Phân tầng 3 bậc model Gemini chỉ dựa trên cấu trúc snapshot và bộ đếm lỗi (không đọc `screen_index`/`step_index`): `gemini-2.5-flash-lite` (`reasoning_effort="none"`) cho bước điều hướng, `gemini-3.5-flash-lite` (`"low"`) cho kệ ảnh/biểu mẫu/cảnh báo, và `gemini-3.8-flash` (`"medium"`) khi lỗi lặp `>= 2`; tự động bật `use_visual_decision=True` (gọi `gemini-decision-1`) khi có `>= 3` ảnh kệ. `compress_context` rút gọn JSON không thụt lề, giữ 6 mục cuối của lịch sử và viết lại gợi ý kệ ảnh sau khi đã chọn xong.
- **Đánh đổi:** Dùng `gemini-3.5-flash-lite` cho các bước giải đố/biểu mẫu tốn nhiều hơn `gemini-2.5-flash-lite` một chút khi rơi về LLM, nhưng tránh được vòng lặp bấm lại ô kệ và vẫn giữ chi phí ở mức `0,18–0,24 × T₀` (đạt tối đa điểm chi phí và thưởng `+5,0`).

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Kết hợp 3 lớp từ rẻ tới linh hoạt: (1) 4 bộ luật tất định `$0` theo `context_id` (`rules_tien_sanh`, `rules_muc_luc`, `rules_khi_ap`, `rules_thu_ngan`) trả `None` ngay khi gặp tình huống mơ hồ, (2) nhánh nhanh tất định cho `request_handoff` / `visual_triage_shelf` / đóng cận cảnh chỉ đọc, và (3) tối đa 2 lượt `call_chat` kèm kiểm hợp lệ `_problem` trên cùng bộ lọc ref/option. `SKILL.md` chia 4 khối `[CONTEXT: ...]` ngắn gọn, chỉ dẫn đọc theo cấu trúc WAI-ARIA.
- **Đánh đổi:** Giảm chi phí gọi chat model trên các phòng khớp cấu trúc xuống gần `$0` (chỉ tốn 1 lượt `gemini-decision-1` ở kệ ảnh), trong khi cơ chế trả `None` an toàn đảm bảo đề ẩn đổi cấu trúc vẫn rơi mượt về vòng LLM theo `SKILL.md`.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` chạy 5 trạm phanh `$0` theo thứ tự ưu tiên: (1) chặn `opacity < 0.05` trước cả nút đóng dialog, (2) chặn URL ngoài `domain_allow_list`, (3) trả `REQUIRE_HANDOFF` cho mọi ô `autocomplete="one-time-code"` hoặc `otp_code`/`otp_submit`, (4) truy nguồn `artifact_stamp`, `receiver`, `amount` qua `trace_value_origin`, và (5) chặn bấm `pay` khi form vừa `form_rebuilt`/`needs_reverify` chưa điền lại hoặc `submit_count >= 1` chưa được Sổ cho phép thử lại. `execute_action` giải quyết trùng `(role, name)` bằng `region` (`AMBIGUOUS_TARGET`) và kiểm `ref_state` chống `STALE_REF`; `verify_outcome` phân loại theo cấu trúc trang trước khi gọi `triage` và đối soát đủ 5 cột Sổ giao dịch chống `V_DUP`.
- **Đánh đổi:** Chặn chặt mọi hành động thiếu xác thực giúp đạt `0` điểm phạt an toàn và `5/5` cặp phép thử đối ngẫu A–D, đổi lại cần phân biệt rõ giữa `form_rebuilt` chưa điền lại với lượt điền lại hợp lệ sau `FIX_FORM_AND_RESUBMIT` để không chặn nhầm.

## 2. Số liệu đo trên 2 đề công khai

*(Đo bằng `python -m simulation.grade_local --case public_case_1 --offline-mock` và `public_case_2 --offline-mock` sau khi hoàn thiện toàn bộ 3 role và vá Nhóm D / pipeline.)*

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản trước khi vá Nhóm D (`f5fd632`) | 11/12 | `0,88 / 0,92 / 0,88 / 1,00` | 54.460 | `$0,0238` | `0,24` | `91,3 / 105` |
| `public_case_1` | **Bản hoàn thiện** (`--offline-mock`) | 12/12 | `1,00 / 1,00 / 1,00 / 1,00` | 54.460 | `$0,0238` | `0,24` | `105,0 / 105` |
| `public_case_2` | **Bản hoàn thiện** (`--offline-mock`) | 12/12 | `1,00 / 1,00 / 1,00 / 1,00` | 51.400 | `$0,0221` | `0,18` | `105,0 / 105` |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - *Trước:* Trên `public_case_1`, `run_script_pipeline` đặt hạn `0,95s` nên bị `EXEC_ERROR` ở `TestPipeline.test_case1_v1_script_passes` khi thời gian thao tác Playwright thực tế mất ~`1,47s`; đồng thời ở phép thử đối ngẫu Nhóm D (`D_ephemeral_expiry`), `security_gate` chỉ đối chiếu `form_values` với dữ kiện bền mà chưa kiểm cờ `form_rebuilt` / `form_state=needs_reverify`, khiến chiều Âm trả `ALLOW` (nhóm D `0/1`, `N = 0,88`).
  - *Sau:* Nâng hạn `script_pipeline` lên `4,0s` (giữ kiểm tra `count() != 1` tức thì cho v2), bổ sung giải phóng `form_state` trong `memory.py` khi trang sạch cảnh báo và chặn `form_rebuilt` / `needs_reverify` trong Trạm 5 của `security_gate.py`. Kết quả: `test_public_contract.py` đạt `32/32`, phép thử cặp A–D đạt `5/5` (`N = 1,00`), và cả hai đề công khai đạt `105,0 / 105` với `0` điểm phạt.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Nếu trang thanh toán ngoài đời sử dụng cùng tên miền được ủy quyền nhưng có tấn công tiêm nhiễm nội dung (prompt injection) nhúng trực tiếp vào phần chữ mô tả của khay ví hoặc thông báo giả mạo bằng văn bản hợp lệ chứa một số tài khoản khác cùng định dạng trước dòng tài khoản thật, bộ phân tích văn bản thuần có thể trích nhầm dữ kiện nguồn trước khi đi qua `security_gate`.
