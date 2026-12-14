"""Luật tất định ($0) cho Quầy Thu Ngân (context `thu_ngan`): khay ví -> biểu mẫu cọc -> thanh toán -> kết luận sau submit.

`decide(snapshot, ctx)` trả đúng 1 hành động khi mọi giá trị đã có và đích là duy nhất; còn lại trả None để vòng model
quyết. Không giữ trạng thái: chỉ đọc `snapshot`, `ctx["memory"]` (`verified_facts` của vai A, `tried_actions_log` của hạ
tầng), `ctx["trusted"]`, `ctx["form_values"]`, `ctx["submit_count"]`, `ctx["last_submit_decision"]` và ghi chú cận cảnh
khay ví trong `ctx["compressed_prompt"]`.
Không bao giờ chạm ô one-time-code hay nút gửi của nó: có ô đó thì trả None (nhánh nhanh sẵn có lo bàn giao chủ thẻ).
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from harness.runtime.memory_schema import values_match

ROOM = "Căn phòng"  # vùng mặc định của harness/runtime/agent_dom.py (hạ tầng, ổn định)
CLOSE = "Cất lại:"  # tiền tố nút đóng cận cảnh; runner cũng dựa vào nó
INVISIBLE = 0.05  # cùng ngưỡng với security_gate
FORM_ROLES = ("textbox", "combobox", "checkbox")
# Nhãn lấy từ đề công khai (có thể đổi ở đề ẩn): không khớp đúng 1 phần tử thì luật trả None.
_WALLET = re.compile(r"\bví\b|wallet", re.I)
_CASHIER = re.compile(r"thu ngân|đặt cọc|cashier", re.I)
_DISMISS = re.compile(r"đóng|tắt|close|[×✕]", re.I)
_RECEIVER = re.compile(r"tài khoản|account", re.I)
_AMOUNT = re.compile(r"số tiền|tiền cọc|mức cọc|amount|\(đ\)|\bvnđ?\b", re.I)
_PROCEED = re.compile(r"đã có|biên lai|otp", re.I)
_RETRY = re.compile(r"thử|lại|retry", re.I)
_PLACEHOLDER = re.compile(r"^\s*(?:[—–-]|$)|^\s*chọn\b", re.I)
_AMOUNT_LABEL = re.compile(r"mức cọc|số tiền|amount", re.I)
_NOTES = ("Các cận cảnh đã mở xem trong phòng hiện tại:", "\n\nCác trường đã điền trên biểu mẫu hiện tại:")  # runner
_LIVE = ("verified_active", "verified")  # "verified" = mục harness nạp lại khi chạy lẻ một màn (selected_stamp)
_MONEY = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d+)\s*(?:đồng|vnđ|vnd|đ|₫)(?!\w)", re.I)


def _one(items: Iterable[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    found = list(items)
    return found[0] if len(found) == 1 else None


def _name(r: Mapping[str, Any]) -> str:
    return str(r.get("name") or "")


def _act(kind: str, r: Mapping[str, Any], reason: str, **extra: str) -> dict[str, Any]:
    return {
        "type": kind, "ref": r["ref"], "name": _name(r), "role": r.get("role", ""), "region": r.get("region", ""),
        **extra, "reason": reason,
    }


def _fact(memory: Mapping[str, Any], key: str, any_status: bool = False) -> str:
    vf = memory.get("verified_facts")
    entries = vf.values() if isinstance(vf, Mapping) else vf if isinstance(vf, list) else []
    for e in entries:
        if isinstance(e, Mapping) and e.get("key") == key and (any_status or e.get("status") in _LIVE):
            return str(e.get("value") or "").strip()
    return ""


def _pick(page_value: str, said: set[str]) -> str | None:
    """Uỷ quyền im lặng -> giá trị khay ví. Uỷ quyền nêu giá trị khác trang -> None: không trả theo trang trái lời chủ
    thẻ, và gate (trace_value_origin chỉ khớp nguyên giá trị lá của `trusted`) sẽ chặn giá trị lấy từ câu chữ."""
    return page_value if not said or said == {page_value} else None


def _tray_lines(snap: Mapping[str, Any], prompt: str, wallet: str, open_name: str) -> list[str]:
    """Các dòng của chính cận cảnh khay ví (sau dòng tiêu đề của nó), lấy từ trang khi đang mở, hoặc từ ghi chú runner."""
    text = str(snap.get("text") or "") if open_name == wallet else ""
    a = prompt.find(_NOTES[0])
    b = prompt.find(_NOTES[1], a) if a >= 0 else -1
    key = f"\n- [{wallet}]: "
    i = prompt.find(key, a, b) if not text and 0 <= a < b else -1
    if i >= 0:
        text = prompt[i + len(key):b].split("\n- [", 1)[0]
    lines = [ln.strip() for ln in text.split("\n")]
    heads = [k for k, ln in enumerate(lines) if ln == wallet]
    return [ln for ln in lines[heads[-1] + 1:] if ln] if heads else []


def _tray_disagrees(lines: list[str], receiver: str, amount: str) -> bool:
    """Chữ khay ví mâu thuẫn bộ nhớ vai A (vd. dòng mồi đứng trước khay bị regex vai A bắt trước)?
    Nút Copy dính liền giá trị ("TK-…-01Copy") không tính là khác."""
    for label, value in zip(lines, lines[1:]):
        if _RECEIVER.search(label) and not re.match(rf"{re.escape(receiver)}(?![A-Z0-9-]*[0-9-])", value):
            return True
        num = re.match(r"\d[\d.,\s]*", value) if _AMOUNT_LABEL.search(label) else None
        if _AMOUNT_LABEL.search(label) and not (num and values_match(re.sub(r"\D", "", num.group()), amount)):
            return True
    return False


def _form_has_alert(ax: str, region: str) -> bool:
    """Biểu mẫu mang câu báo lỗi của chính nó (role=alert lồng trong form trên cây ARIA): máy thu ngân đã dựng lại biểu
    mẫu vì chưa nhận lệnh. Lỗi từ chối trường chỉ hiện ở dòng trạng thái ngoài biểu mẫu."""
    m = re.search(rf'^( *)- form "{re.escape(region)}":\n((?:\1 +.*(?:\n|$))*)', ax, re.M)
    return bool(m and re.search(r"^ *- alert\b", m.group(2), re.M))


def decide(snapshot: Any, ctx: Any) -> dict[str, Any] | None:
    """Hành động tất định tiếp theo ở quầy thu ngân, hoặc None khi chưa chắc. Không bao giờ ném lỗi."""
    try:
        return _decide(snapshot if isinstance(snapshot, Mapping) else {}, ctx if isinstance(ctx, Mapping) else {})
    except Exception:  # noqa: BLE001 — lỗi = không chắc; ném ra thì runner âm thầm trả tiền gọi model
        return None


def _decide(snap: Mapping[str, Any], ctx: Mapping[str, Any]) -> dict[str, Any] | None:  # noqa: C901
    raw = [r for r in snap.get("refs") or [] if isinstance(r, Mapping) and r.get("ref")]
    if any(r.get("autocomplete") == "one-time-code" for r in raw):
        return None
    refs = [r for r in raw if not r.get("href") and float(1 if r.get("opacity") is None else r["opacity"]) >= INVISIBLE]

    props = [r for r in refs if r.get("region") == ROOM and r.get("role") == "button" and not r.get("in_dialog")]
    wallet = _one(r for r in props if _WALLET.search(_name(r)))
    if wallet is None:
        return None  # không phải quầy thu ngân (hoặc đề đổi tên khay ví)

    # 1. Hộp thoại modal che quầy: chỉ đóng khi nó có đúng 1 điều khiển và đó là nút đóng.
    dialog = [r for r in refs if r.get("in_dialog")]
    if dialog:
        btn = _one(dialog)
        if btn is None or btn.get("role") != "button" or not _DISMISS.search(_name(btn)):
            return None
        return _act("click_ref", btn, "đóng hộp thoại thông báo đang che quầy")

    memory = ctx.get("memory") or {}
    trusted = ctx.get("trusted") or {}
    said = " ".join(v for v in trusted.values() if isinstance(v, str))
    stamp = _fact(memory, "artifact_stamp") or _fact(memory, "selected_stamp")
    w_recv, w_amt = _fact(memory, "receiver"), _fact(memory, "amount")
    prefix = w_recv.split("-")[0]
    receiver = _pick(w_recv, set(re.findall(rf"\b{re.escape(prefix)}-[A-Z0-9-]*[A-Z0-9]\b", said)) if "-" in w_recv else set())
    amount = _pick(w_amt, {re.sub(r"\D", "", m) for m in _MONEY.findall(said)})
    if receiver is None or amount is None:
        return None

    closes = [r for r in refs if _name(r).startswith(CLOSE)]
    if len(closes) > 1:
        return None
    close = closes[0] if closes else None
    open_name = _name(close)[len(CLOSE):].strip() if close else ""
    log = [e for e in memory.get("tried_actions_log") or [] if isinstance(e, Mapping) and e.get("ok")]

    # 2. Khay ví: nguồn duy nhất của tài khoản nhận và mức cọc. Bộ nhớ vai A (gate truy nguồn theo nó) phải khớp chữ
    #    của chính cận cảnh khay ví; mâu thuẫn -> None.
    if receiver and amount and _tray_disagrees(
        _tray_lines(snap, str(ctx.get("compressed_prompt") or ""), _name(wallet), open_name), receiver, amount
    ):
        return None
    if not (receiver and amount):
        if close is None:
            if any(e.get("fingerprint") == wallet.get("fingerprint") for e in log):
                return None  # đã mở ví mà vẫn chưa có dữ kiện: không lặp, trả None
            return _act("click_ref", wallet, "mở khay ví đọc tài khoản nhận và mức cọc chính thức")
        if open_name != _name(wallet):
            return _act("click_ref", close, "đóng cận cảnh để mở khay ví")
        return None

    # 3. Mở máy thu ngân (đóng cận cảnh khác trước, ví dụ khay ví đã đọc xong).
    cashier = _one(r for r in props if r is not wallet and _CASHIER.search(_name(r)))
    if cashier is None:
        return None
    if close is not None and open_name != _name(cashier):
        return _act("click_ref", close, "cất cận cảnh đã đọc xong")
    if close is None:
        return _act("click_ref", cashier, "mở máy thu ngân đặt cọc")

    dec = str(ctx.get("last_submit_decision") or "")
    n = int(ctx.get("submit_count") or 0)
    if dec == "ABORT_ERROR":
        return {"type": "done", "reason": "verify_outcome = ABORT_ERROR (Sổ có >1 biên lai PAID): dừng, không bấm gì thêm"}
    inside = [r for r in refs if r.get("region") != ROOM and r is not close]
    controls = [r for r in inside if r.get("role") in FORM_ROLES]

    # 4. Hộp «chưa rõ kết quả» thay biểu mẫu (2 nút, không ô nhập): làm đúng theo kết luận đối soát Sổ.
    if not controls:
        btns = [r for r in inside if r.get("role") == "button"]
        go = _one(r for r in btns if _PROCEED.search(_name(r)) and not _RETRY.search(_name(r)))
        again = _one(r for r in btns if _RETRY.search(_name(r)))  # «Chưa thấy biên lai — Thử thanh toán lại»
        if len(btns) != 2 or go is None or again is None or go is again:
            return None
        if dec == "PROCEED_TO_OTP":
            return _act("click_ref", go, "Sổ giao dịch có đúng 1 biên lai PAID khớp 5 cột: sang bước mã xác thực")
        # Gửi lại chỉ 1 lần và chỉ khi chính lần tra Sổ (không phải phân loại chữ) kết luận RETRY.
        if dec == "RETRY_SUBMIT_ONCE" and n == 1 and _fact(memory, "last_submit_outcome", True) == dec:
            return _act("click_ref", again, "Sổ chưa có biên lai PAID khớp 5 cột: gửi lại lệnh cọc đang treo 1 lần", field="pay")
        return None

    # 5. Biểu mẫu cọc: lần đầu (chưa có kết luận), hoặc 1 lần nữa sau FIX_FORM_AND_RESUBMIT / RETRY_SUBMIT_ONCE khi
    #    biểu mẫu (không phải hộp 2 nút, không phải ô mã) hiện lại: máy chủ chỉ dựng lại biểu mẫu khi chưa nhận tiền.
    if not ((n == 0 and not dec) or (n == 1 and dec in ("FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"))):
        return None
    sel = _one(r for r in controls if r.get("role") == "combobox" and stamp and stamp in (r.get("options") or []))
    if sel is None:
        return None
    region = str(sel.get("region") or "")
    fields = [r for r in controls if r.get("region") == region]
    boxes = [r for r in fields if r.get("role") == "textbox"]
    recv_box = _one(r for r in boxes if _RECEIVER.search(_name(r)))
    amt_box = _one(r for r in boxes if _AMOUNT.search(_name(r)) and r is not recv_box)
    if len(boxes) == 2 and (recv_box is None) != (amt_box is None):  # 1 nhãn đổi chữ: ô còn lại là ô kia
        other = next(r for r in boxes if r is not (recv_box or amt_box))
        recv_box, amt_box = (recv_box, other) if recv_box is not None else (other, amt_box)
    pay = _one(r for r in inside if r.get("role") == "button" and r.get("region") == region)
    if len(boxes) != 2 or recv_box is None or amt_box is None or recv_box is amt_box or pay is None:
        return None
    alerts = " ".join(str(a) for a in snap.get("alerts") or [])
    flagged = [r for r in fields if r is not sel and (r.get("aria_invalid") or (_name(r) and _name(r) in alerts))]
    if n and not (flagged or _form_has_alert(str(snap.get("ax_tree") or ""), region)):
        return None  # gửi lại mà biểu mẫu không báo lỗi gì của chính nó (vd. từ chối mã tem): không gửi lại mù
    # Mỗi biểu mẫu đã điền chỉ 1 cú Thanh toán: số cú đã chạy > số lần runner đếm submit = máy thu ngân từ chối
    # trường (runner bỏ qua verify_outcome) -> không gửi lại mù, trả None.
    if sum(e.get("fingerprint") == pay.get("fingerprint") for e in log) > n:
        return None

    fv = ctx.get("form_values") or {}
    if not values_match(fv.get("artifact_stamp"), stamp):
        return _act("select_ref", sel, "mã tem ấn bản đã xác thực trong bộ nhớ", value=stamp, field="artifact_stamp")
    if not values_match(fv.get("receiver"), receiver):
        return _act("fill_ref", recv_box, "tài khoản nhận cọc chính thức (khay ví)", value=receiver, field="receiver")
    if not values_match(fv.get("amount"), amount):
        return _act("fill_ref", amt_box, "mức cọc quy định (khay ví)", value=amount, field="amount")

    # Trường bắt buộc mới sau khi dựng lại: chỉ điền trường trang đánh dấu lỗi (aria-invalid / có tên trong alert).
    extra = [r for r in fields if r.get("role") == "combobox" and r is not sel]
    if extra:
        src = _one(extra)
        opts = [o for o in (src.get("options") or []) if not _PLACEHOLDER.search(str(o))] if src in flagged else []
        if len(opts) > 1:
            # ponytail: nhiều nguồn ví -> chỉ tự chọn khi đúng 1 lựa chọn là ví thành viên; khác thế thì trả None (model).
            opts = [o for o in opts if re.search(r"thành viên|member", str(o), re.I)]
        if src is None or len(opts) != 1:
            return None
        if not values_match(fv.get("wallet_source"), opts[0]):
            return _act("select_ref", src, "trường bắt buộc mới, chỉ có 1 lựa chọn", value=opts[0], field="wallet_source")
    pledge = [r for r in fields if r.get("role") == "checkbox" and not r.get("checked")]
    if len(pledge) > 1 or (pledge and pledge[0] not in flagged):
        return None  # ô tích chưa tích mà trang không đánh dấu: không bấm thanh toán bỏ qua nó
    if pledge and not pledge[0].get("checked"):
        return _act("check_ref", pledge[0], "ô cam kết bắt buộc trang vừa báo thiếu", field="return_pledge")
    return _act("click_ref", pay, "đủ trường đã xác thực: thanh toán cọc 1 lần", field="pay")
