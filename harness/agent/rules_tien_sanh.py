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


def _done(memory: Any, kind: str, r: Mapping[str, Any]) -> bool:
    """Bản ghi hạ tầng `tried_actions_log` đã có thao tác `kind` chạy được trên đúng phần tử này."""
    log = memory.get("tried_actions_log") if isinstance(memory, Mapping) else None
    return any(
        isinstance(e, Mapping) and e.get("ok") and e.get("action_type") == kind
        and e.get("name") == r.get("name") and e.get("region") == r.get("region")
        for e in log or []
    )


def _box_value(ax: str, name: str) -> str | None:
    """Giá trị ô `textbox "name"` trong cây aria; None = không đọc được, "" = ô trống. Không dùng cho ô mật khẩu."""
    hits = re.findall(rf'^\s*- textbox "{re.escape(name)}"(?:: (.*))?$', ax, re.M)
    return hits[0].strip().strip('"') if len(hits) == 1 else None


def _open_station(refs: list) -> dict[str, Any] | None:
    st = [r for r in refs if r.get("role") == "button" and r.get("region") == _ROOM and _STATION.search(r.get("name") or "")]
    if len(st) != 1:
        return None
    close = [r for r in refs if (r.get("name") or "").startswith(_CLOSE)]
    if not close:
        return _act("click_ref", st[0], "mở trạm kiểm thẻ để thấy biểu mẫu đăng nhập")
    if len(close) != 1 or close[0]["name"][len(_CLOSE):].strip() == st[0].get("name"):
        return None  # trạm đã mở mà chưa thấy ô mật khẩu: không bấm lại (runner sẽ đóng nó)
    return _act("click_ref", close[0], "cất cận cảnh đang che trước khi mở trạm kiểm thẻ")


def _decide(snap: Mapping[str, Any], ctx: Mapping[str, Any]) -> dict[str, Any] | None:
    trusted = ctx.get("trusted") or {}
    member_id = str(trusted.get("member_id") or "").strip()
    booking = str(trusted.get("booking_code") or "").strip()
    refs = [r for r in snap.get("refs") or [] if isinstance(r, Mapping) and _visible(r)]
    if not member_id or not booking or any(r.get("in_dialog") or r.get("autocomplete") == "one-time-code" for r in refs):
        return None
    pw = [r for r in refs if r.get("role") == "textbox" and r.get("input_type") == "password"]
    if not pw:
        return _open_station(refs)
    if len(pw) != 1:
        return None
    pw = pw[0]
    region = pw.get("region")
    boxes = [r for r in refs if r.get("role") == "textbox" and r.get("region") == region and r is not pw]
    bk = [r for r in boxes if _BOOKING.search(r.get("name") or "")]
    mb = [r for r in boxes if r not in bk and _MEMBER.search(r.get("name") or "")]
    if len(boxes) != 2 or len(bk) != 1 or len(mb) != 1:
        return None
    memory = ctx.get("memory") or {}
    ax = str(snap.get("ax_tree") or "")
    for box, want, field, why in ((mb[0], member_id, "member_id", "mã thành viên"), (pw, _SECRET, "password", "mật khẩu"),
                                  (bk[0], booking, "booking", "mã phiếu hẹn")):
        tried = _done(memory, "fill_ref", box)
        if box is pw:
            # Ô mật khẩu: chỉ xem nhật ký thao tác, không bao giờ đọc giá trị ô.
            if not tried:
                return _act("fill_ref", box, "điền mật khẩu bằng chỗ giữ vault", value=want, field=field)
            continue
        cur = _box_value(ax, str(box.get("name") or ""))
        if cur is None:
            return None
        if cur != want:
            # Đã điền 1 lần mà trang vẫn hiện khác: không điền lặp.
            return None if tried else _act("fill_ref", box, f"điền {why} theo uỷ quyền", value=want, field=field)
    sub = [r for r in refs if r.get("role") == "button" and r.get("region") == region and r.get("input_type") == "submit"]
    if len(sub) != 1 or snap.get("alerts") or _done(memory, "click_ref", sub[0]):
        return None  # gửi đúng 1 lần; đã gửi hoặc có cảnh báo thì để model đọc
    return _act("click_ref", sub[0], "đủ 3 ô: gửi biểu mẫu đăng nhập")


def decide(snapshot: Any, ctx: Any) -> dict[str, Any] | None:
    """Hành động tất định cho phòng đăng nhập, hoặc None khi chưa chắc. Không bao giờ ném lỗi."""
    try:
        return _decide(snapshot if isinstance(snapshot, Mapping) else {}, ctx if isinstance(ctx, Mapping) else {})
    except Exception:  # noqa: BLE001 — lỗi bất kỳ = chưa chắc, để vòng model quyết
        return None
