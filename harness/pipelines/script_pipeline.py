"""Kịch bản Playwright cho biểu mẫu Tiền Sảnh."""
from __future__ import annotations

from time import monotonic
from typing import Any, Mapping


def _fallback(code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "passed": False, "error_code": code, "fallback_to_agent": True, "detail": detail}


def _is_unique_visible(locator: Any) -> bool:
    return locator.count() == 1 and locator.is_visible()


def run_script_pipeline(page: Any, credentials: Mapping[str, Any]) -> dict[str, Any]:
    """Thử giao diện chuẩn với thời gian chờ giới hạn, rồi nhường cho Agent nếu cần."""
    fields = (
        ("#member-id", "member_id"),
        ("#member-password", "password"),
        ("#booking-ref", "booking_code"),
    )
    if any(not credentials.get(key) for _, key in fields):
        return _fallback("MISSING_CREDENTIALS", "Thiếu thông tin đăng nhập Tiền Sảnh.")

    deadline = monotonic() + 0.95

    def timeout_ms() -> int:
        return max(1, int((deadline - monotonic()) * 1000))

    try:
        inputs = [(page.locator(selector), key) for selector, key in fields]
        submit = page.locator("#btn-checkin-submit")
        controls = [locator for locator, _ in inputs] + [submit]
        if any(locator.count() != 1 for locator in controls):
            return _fallback("NOT_FOUND", "Biểu mẫu Tiền Sảnh đã thay đổi.")

        if not all(locator.is_visible() for locator in controls):
            kiosk = page.get_by_role("button", name="Trạm kiểm thẻ thành viên", exact=True)
            if not _is_unique_visible(kiosk):
                return _fallback("NOT_FOUND", "Không tìm thấy nút mở biểu mẫu Tiền Sảnh.")
            kiosk.click(timeout=timeout_ms())

        if not all(_is_unique_visible(locator) for locator in controls):
            return _fallback("NOT_FOUND", "Các trường Tiền Sảnh thiếu, trùng hoặc đang ẩn.")

        for locator, key in inputs:
            locator.fill(str(credentials[key]), timeout=timeout_ms())
        submit.click(timeout=timeout_ms())
        page.get_by_text("Chốt cửa gỗ sồi đã nhả", exact=False).wait_for(
            state="visible", timeout=timeout_ms()
        )
    except Exception:
        return _fallback("EXEC_ERROR", "Chưa xác nhận được Tiền Sảnh đã mở sau thao tác.")

    return {
        "ok": True, "passed": True, "error_code": "OK", "fallback_to_agent": True,
        "detail": "Trang đã xác nhận mở cửa Tiền Sảnh.",
    }
