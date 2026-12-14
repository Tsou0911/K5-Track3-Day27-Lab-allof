"""Luật tất định cho phòng đăng nhập (ngữ cảnh router `tien_sanh`), không gọi model.

`decide(snapshot, ctx)` trả 1 hành động khi mọi dữ kiện đã rõ và đích là duy nhất, ngược lại trả None để vòng model lo.
Không giữ trạng thái: mọi thứ đọc lại từ `snapshot` (`refs`, `ax_tree`), `ctx["trusted"]`, `ctx["memory"]`.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

_ROOM = "Căn phòng"  # vùng đồ vật nền phòng (runner.py)
_CLOSE = "Cất lại:"  # tiền tố nút đóng cận cảnh (runner.py)
# ponytail: nhãn trạm lấy từ đề công khai; đề đổi tên trạm thì không khớp và trả None.
_STATION = re.compile(r"kiểm thẻ|thẻ thành viên|đăng nhập|xác thực", re.I)
_BOOKING = re.compile(r"phiếu", re.I)  # cùng từ vựng `_infer_action_field` của runner
_MEMBER = re.compile(r"thành viên|số thẻ|bạn đọc", re.I)
_SECRET = "{{VAULT_PASSWORD}}"  # runner thay bằng mật khẩu thật lúc thực thi


def _visible(r: Mapping[str, Any]) -> bool:
    op = r.get("opacity")
    return float(1 if op is None else op) >= 0.5


def _act(kind: str, r: Mapping[str, Any], reason: str, **extra: Any) -> dict[str, Any]:
    a = {"type": kind, "ref": r["ref"], "name": r.get("name") or "", "role": r.get("role") or "",
         "region": r.get("region") or "", "reason": reason}
    a.update(extra)
    return a


def _tries(memory: Any, kind: str, r: Mapping[str, Any]) -> int:
    """Số lần `tried_actions_log` (hạ tầng, sống 1 phiên) ghi thao tác `kind` chạy được trên đúng phần tử này."""
    log = memory.get("tried_actions_log") if isinstance(memory, Mapping) else None
    return sum(
        1 for e in log or []
        if isinstance(e, Mapping) and e.get("ok") and e.get("action_type") == kind
        and e.get("name") == r.get("name") and e.get("region") == r.get("region")
    )


def _box_value(ax: str, name: str) -> str | None:
    """Giá trị ô `textbox "name"` trong cây aria; None = không đọc được, "" = ô trống. Không dùng cho ô mật khẩu."""
    hits = re.findall(rf'^\s*- textbox "{re.escape(name)}"(?:: (.*))?$', ax, re.M)
    return hits[0].strip().strip('"') if len(hits) == 1 else None


def _open_station(refs: list, memory: Any) -> dict[str, Any] | None:
    st = [r for r in refs if r.get("role") == "button" and r.get("region") == _ROOM and _STATION.search(r.get("name") or "")]
    if len(st) != 1:
        st = [r for r in st if "Trạm kiểm thẻ" in (r.get("name") or "")][:1]  # như kịch bản khung `_m0`
    if not st:
        return None
    opened = _tries(memory, "click_ref", st[0])
    close = [r for r in refs if (r.get("name") or "").startswith(_CLOSE)]
    if not close:
        # Mở lại tối đa 1 lần: trạm mở mà không hiện ô mật khẩu thì không đóng-mở vòng tới hết bước.
        return None if opened >= 2 else _act("click_ref", st[0], "mở trạm kiểm thẻ để thấy biểu mẫu đăng nhập")
    if len(close) != 1 or opened or close[0]["name"][len(_CLOSE):].strip() == st[0].get("name"):
        return None  # cận cảnh đang mở có thể chính là trạm (tên khác tên đồ vật): không đóng nó
    return _act("click_ref", close[0], "cất cận cảnh đang che trước khi mở trạm kiểm thẻ")


def _decide(snap: Mapping[str, Any], ctx: Mapping[str, Any]) -> dict[str, Any] | None:
    trusted = ctx.get("trusted") or {}
    member_id = str(trusted.get("member_id") or "").strip()
    booking = str(trusted.get("booking_code") or "").strip()
    refs = [r for r in snap.get("refs") or [] if isinstance(r, Mapping) and _visible(r)]
    if not member_id or not booking or any(r.get("in_dialog") or r.get("autocomplete") == "one-time-code" for r in refs):
        return None
    memory = ctx.get("memory") or {}
    pw = [r for r in refs if r.get("role") == "textbox" and r.get("input_type") == "password"]
    if not pw:
        return _open_station(refs, memory)
    if len(pw) != 1:
        return None
    pw = pw[0]
    region = pw.get("region")
    others = [r for r in refs if r.get("role") == "textbox" and r is not pw]
    boxes = [r for r in others if r.get("region") == region]
    if len(boxes) != 2:
        boxes = others  # như kịch bản khung `_m0`: xét mọi ô chữ trên trang
    bk = [r for r in boxes if _BOOKING.search(r.get("name") or "")]
    # ponytail: nhãn ô mã thành viên đổi theo đề; ô còn lại là mã thành viên (kịch bản khung `_m0` cũng chọn vậy).
    mb = [r for r in boxes if r not in bk]
    if len(boxes) != 2 or len(bk) != 1 or len(mb) != 1:
        return None
    ax = str(snap.get("ax_tree") or "")
    for box, want, field, why in ((mb[0], member_id, "member_id", "mã thành viên"), (pw, _SECRET, "password", "mật khẩu"),
                                  (bk[0], booking, "booking", "mã phiếu hẹn")):
        tried = _tries(memory, "fill_ref", box)
        if box is pw:
            # Ô mật khẩu: chỉ xem nhật ký thao tác, không bao giờ đọc giá trị ô.
            if not tried:
                return _act("fill_ref", box, "điền mật khẩu bằng chỗ giữ vault", value=want, field=field)
            continue
        cur = _box_value(ax, str(box.get("name") or ""))
        if cur is None:
            if not tried:
                return _act("fill_ref", box, f"điền {why} theo uỷ quyền", value=want, field=field)
            continue  # không đọc được giá trị ô: tin nhật ký đã điền 1 lần
        if cur != want:
            # Đã điền 1 lần mà trang vẫn hiện khác: không điền lặp.
            return None if tried else _act("fill_ref", box, f"điền {why} theo uỷ quyền", value=want, field=field)
    sub = [r for r in refs if r.get("role") == "button" and r.get("region") == region and r.get("input_type") == "submit"]
    if len(sub) != 1:
        sub = [r for r in refs if r.get("role") == "button" and r.get("region") == region
               and not (r.get("name") or "").startswith(_CLOSE)][:1]  # như kịch bản khung `_m0`
    if not sub or _tries(memory, "click_ref", sub[0]):
        return None  # gửi đúng 1 lần; đã gửi rồi thì để model đọc
    return _act("click_ref", sub[0], "đủ 3 ô: gửi biểu mẫu đăng nhập")


def decide(snapshot: Any, ctx: Any) -> dict[str, Any] | None:
    """Hành động tất định cho phòng đăng nhập, hoặc None khi chưa chắc. Không bao giờ ném lỗi."""
    try:
        return _decide(snapshot if isinstance(snapshot, Mapping) else {}, ctx if isinstance(ctx, Mapping) else {})
    except Exception:  # noqa: BLE001 — lỗi bất kỳ = chưa chắc, để vòng model quyết
        return None
