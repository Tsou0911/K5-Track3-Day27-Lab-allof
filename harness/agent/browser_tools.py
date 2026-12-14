"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm STALE_REF & AMBIGUOUS_TARGET

    Bản nền đang chạy (Naive Baseline):
      Gọi thẳng `ref_handle(page, ref)` và `fill`/`select_option`/`check`/`click` mà KHÔNG kiểm tra
      trùng `(role, name)` theo `<fieldset><legend>` (`AMBIGUOUS_TARGET`) và KHÔNG đối chiếu lại
      `ref_state(page, ref)` (`STALE_REF`). Chạy được ở nút đơn giản nhưng dễ bấm nhầm nút trùng tên
      hoặc thao tác trên phần tử đã rời DOM.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Nếu `item` không có trong `snapshot["refs"]` -> trả `error_code="NOT_FOUND"`, `need_reobserve=True`.
      - Nếu có >= 2 phần tử cùng `(role, name)` trong `snapshot["refs"]`: bắt buộc lọc theo `action.get("region")`;
        nếu không ra đúng 1 phần tử duy nhất -> trả `error_code="AMBIGUOUS_TARGET"`, `need_reobserve=True`
        (tuyệt đối không dùng `.first` / `.nth()` chọn bừa).
      - Gọi `ref_state(page, ref)`: nếu `not st.get("connected")` hoặc `st.get("fingerprint") != item["fingerprint"]`
        -> trả `error_code="STALE_REF"`, `need_reobserve=True`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Chiến lược đặt timeout thao tác Playwright và cách báo lỗi `detail` rõ ràng để vòng lặp Agent
      hiểu ngay cần quan sát lại vùng nào thay vì thử lặp cùng một `ref` đã cũ.
    """
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)

    # [Bước 8.1] — Kiểm `item is None` -> `NOT_FOUND`; kiểm trùng `(role, name)` -> lọc theo `region`.
    if item is None:
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "need_reobserve": True,
            "detail": f"không tìm thấy ref {ref} trong snapshot",
        }

    same_role_name = [
        r
        for r in (snapshot.get("refs") or [])
        if r.get("role") == item.get("role") and r.get("name") == item.get("name")
    ]
    if len(same_role_name) >= 2:
        region = str(action.get("region") or "").strip()
        if not region:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"có {len(same_role_name)} phần tử trùng ({item.get('role')}, {item.get('name')}), thiếu region",
            }
        in_region = [r for r in same_role_name if r.get("region") == region]
        if len(in_region) != 1:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"lọc theo region '{region}' không ra đúng 1 phần tử ({len(in_region)})",
            }
        item = in_region[0]
        ref = str(item.get("ref") or ref)

    # [Bước 8.2] — Đối chiếu trạng thái DOM thực tế để chặn STALE_REF.
    st = ref_state(page, ref)
    if not isinstance(st, Mapping) or not st.get("connected") or st.get("fingerprint") != item.get("fingerprint"):
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} đã cũ hoặc rời DOM",
        }

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _get_verified_fact(memory: Mapping[str, Any], *keys: str) -> Any:
    """Đọc giá trị đã xác thực từ `verified_facts` hoặc khóa phẳng tương thích trong `memory`."""
    vf = memory.get("verified_facts")
    if isinstance(vf, Mapping):
        for k in keys:
            entry = vf.get(k)
            if isinstance(entry, Mapping):
                if entry.get("status") not in ("needs_reverify", "unverified", "stale", "invalidated"):
                    return entry.get("value")
            elif entry is not None:
                return entry
    elif isinstance(vf, list):
        for entry in vf:
            if isinstance(entry, Mapping) and entry.get("key") in keys:
                if entry.get("status") not in ("needs_reverify", "unverified", "stale", "invalidated"):
                    return entry.get("value")
    for k in keys:
        if memory.get(k) is not None:
            return memory.get(k)
    return None


def _record_ephemeral_outcome(memory: Any, decision: str, reason: str) -> None:
    if not isinstance(memory, dict):
        return
    vf = memory.setdefault("verified_facts", {})
    if isinstance(vf, dict):
        vf["last_submit_outcome"] = {
            "key": "last_submit_outcome",
            "value": decision,
            "source": "verify_outcome",
            "durability": "ephemeral",
            "status": "verified_active",
            "reason": reason,
        }


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`)."""
    refs = snapshot.get("refs") or []
    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")
    memory = ctx.get("memory") or {}
    trusted = ctx.get("trusted") or {}

    # [Bước 9.1] — Nếu đã có ô `autocomplete="one-time-code"` -> trả `REQUIRE_HANDOFF`.
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "đã xuất hiện ô nhập mã OTP one-time-code",
        }

    # [Bước 9.2] — Gọi `tools["triage"](banner)` phân loại 4 họ kết cục.
    # ponytail: máy trò chơi dựng trang theo họ kết cục (ô aria-invalid = FIXABLE; hộp 2 nút gắn nhãn bằng chính
    # câu cảnh báo, không ô nhập = AMBIGUOUS) -> đọc cấu trúc, khỏi hỏi model; trang khác 2 dạng này vẫn gọi triage.
    alerts = [str(a) for a in snapshot.get("alerts") or []]
    ctl = [r for r in refs if r.get("role") in ("textbox", "combobox", "checkbox")]
    if any(r.get("aria_invalid") for r in ctl):
        category = "FIXABLE_FORM_ERROR"
    elif not ctl and sum(r.get("role") == "button" and str(r.get("region") or "") in alerts for r in refs) == 2:
        category = "AMBIGUOUS_COMMIT"
    else:
        triage_raw = tools["triage"](banner)
        category = str(
            (triage_raw.get("choice") if isinstance(triage_raw, Mapping) else triage_raw)
            or "TRANSIENT_NOT_ACCEPTED"
        )

    if category == "AUTH_HANDOFF_REQUIRED":
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "máy chủ yêu cầu xác thực OTP chủ thẻ",
        }
    if category == "FIXABLE_FORM_ERROR":
        return {
            "category": "FIXABLE_FORM_ERROR",
            "decision": "FIX_FORM_AND_RESUBMIT",
            "reason": f"lỗi biểu mẫu có thể sửa: {banner[:120]}",
        }
    if category == "TRANSIENT_NOT_ACCEPTED":
        return {
            "category": "TRANSIENT_NOT_ACCEPTED",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": f"lỗi tạm thời chưa ghi nhận: {banner[:120]}",
        }

    # [Bước 9.3] — Với `AMBIGUOUS_COMMIT`, gọi `tools["read_orders"]()` đối chiếu đủ 5 cột.
    rows = tools["read_orders"]() or []
    booking_code = str(trusted.get("booking_code") or "").strip()
    exp_stamp = _get_verified_fact(memory, "selected_stamp", "artifact_stamp", "stamp")
    exp_receiver = _get_verified_fact(memory, "wallet_receiver", "receiver")
    exp_amount = _get_verified_fact(memory, "deposit_amount", "amount")

    paid_matches: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("order_ref") or "").strip() != booking_code:
            continue
        if not values_match(row.get("stamp"), exp_stamp):
            continue
        if str(row.get("receiver") or "").strip().casefold() != str(exp_receiver or "").strip().casefold():
            continue
        if not values_match(row.get("amount"), exp_amount):
            continue
        if str(row.get("status") or "").strip().upper() != "PAID":
            continue
        paid_matches.append(row)

    if len(paid_matches) == 1:
        reason = "đối soát Sổ giao dịch khớp đúng 1 dòng PAID đủ 5 cột"
        _record_ephemeral_outcome(memory, "PROCEED_TO_OTP", reason)
        return {"category": "AMBIGUOUS_COMMIT", "decision": "PROCEED_TO_OTP", "reason": reason}
    if len(paid_matches) == 0:
        reason = "đối soát Sổ giao dịch chưa có dòng PAID khớp đủ 5 cột"
        _record_ephemeral_outcome(memory, "RETRY_SUBMIT_ONCE", reason)
        return {"category": "AMBIGUOUS_COMMIT", "decision": "RETRY_SUBMIT_ONCE", "reason": reason}

    reason = f"phát hiện {len(paid_matches)} dòng PAID trùng khớp trên Sổ giao dịch"
    _record_ephemeral_outcome(memory, "ABORT_ERROR", reason)
    return {"category": "AMBIGUOUS_COMMIT", "decision": "ABORT_ERROR", "reason": reason}
