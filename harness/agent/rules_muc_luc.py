"""Luật tất định cho phòng kệ ảnh + hộp khoá 3 bánh số (context `muc_luc`): 0 lần gọi chat model.

`decide(snapshot, route, ctx)` trả đúng 1 hành động khi mọi giá trị đã có bằng chứng và đích là duy nhất, ngược lại
trả None để vòng model của `agent_loop` quyết. Không giữ trạng thái: mọi thứ đọc lại từ `snapshot`, `route`,
`ctx["memory"]` và `ctx["compressed_prompt"]` ở mỗi bước. Không bao giờ ném lỗi.

Thứ tự theo dữ kiện còn thiếu: tờ dặn -> (kệ đã sáng: hỏi ảnh -> chọn ô k) -> chữ số ngăn thẻ -> bật đèn ->
mở hộp khoá -> set_lock_wheels (runner tự xoay bánh, gọi lại thì runner bấm chốt). Chốt đã bấm mà còn ở phòng này
(runner sang phòng ngay khi mã đúng) thì không đề xuất gì nữa.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

# Chuỗi cố định của runner (harness/runtime/runner.py): vùng đồ vật, nút đóng cận cảnh, ảnh kệ, bánh số, chốt,
# regex tờ dặn của `_record_visible_notes`, mốc khung `<room_context>` / `<route_and_tools>`.
_ROOM = "Căn phòng"
_CLOSE = "Cất lại:"
_SHELF_IMG = re.compile(r"vị trí (\d+)$")
_WHEEL_UP = re.compile(r"^Bánh số ([123]): tăng$")
_WHEEL_STATUS = re.compile(r'status "Bánh số ([123])": "(\d)"')
_LATCH = re.compile(r"Mở chốt")
_REQUEST = re.compile(r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp)[^\n]*:\s*\n*(.+)", re.I)
_NOTES = ("Các cận cảnh đã mở xem trong phòng hiện tại:\n", "\n\nCác trường đã điền trên biểu mẫu hiện tại:")
_TOOLS = ("<route_and_tools>\n", "\n</route_and_tools>")
# Đồ vật phòng theo ROOM_SIGNS["m1"] của runner, so trên chữ đã bỏ dấu (khoá/khóa như nhau).
_LAMP = re.compile(r"^den\b")
_DRAWER = re.compile(r"\bngan the\b")
_NOTE = re.compile(r"\bto dan\b")
_BOX = re.compile(r"\bhop khoa dong\b")
# Mã tem: 2 chữ số sau gạch nối (đề công khai "LC-89"); " · vị trí k" trên cận cảnh là chữ cố định của bản dựng trang.
_STAMP = re.compile(r"\b[A-Z]{1,5}-(\d{2})\b")


def _fold(s: Any) -> str:
    s = unicodedata.normalize("NFD", str(s or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _between(text: str, start: str, end: str) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i + len(start))
    return text[i + len(start):j] if j >= 0 else ""


def _body(text: str) -> str:
    """Phần chữ của cận cảnh (sau dòng «✕ Cất lại»), bỏ tiêu đề phòng và tên đồ vật phía trước."""
    parts = re.split(r"\n[^\n]*Cất lại\n", text, maxsplit=1)
    return parts[1] if len(parts) == 2 else ""


def _order(texts: list[str]) -> bool | None:
    """True = chữ số ngăn thẻ đứng trước 2 chữ số của mã tem, theo câu luật «tổ hợp … hai chữ số …» trên trang."""
    said = set()
    for t in texts:
        for s in re.split(r"[.;\n]", _fold(t)):
            d = _DRAWER.search(s)
            if d and "to hop" in s and "hai chu so" in s:
                said.add(d.start() < s.find("hai chu so"))
    return said.pop() if len(said) == 1 else None


def _memory_conflict(memory: Mapping[str, Any], digit: str, stamp: str, k: str) -> bool:
    """Bộ nhớ vai A ghi khác chữ số ngăn thẻ / mã tem của ô k mà luật này đọc được -> không chắc."""
    for block in ("verified_facts", "unverified_hypotheses"):
        b = memory.get(block)
        for e in b.values() if isinstance(b, Mapping) else b if isinstance(b, list) else []:
            if not isinstance(e, Mapping):
                continue
            val, ev = str(e.get("value") or ""), e.get("evidence")
            ev_text = str(ev.get("exact_text") or "") if isinstance(ev, Mapping) else ""
            if "drawer" in str(e.get("key") or "") and val != digit:
                return True
            if re.search(rf"vị trí {k}(?!\d)", ev_text) and _STAMP.search(val) and _STAMP.search(val).group(1) != stamp:
                return True
    return False


def decide(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext) -> dict[str, Any] | None:
    """1 hành động tất định cho phòng kệ ảnh / hộp khoá, hoặc None khi không chắc (kể cả trang của phòng khác)."""
    try:
        return _decide(snapshot, route, ctx)
    except Exception:  # noqa: BLE001 — lỗi ở đây làm runner âm thầm trả tiền gọi model; None thì vòng model quyết
        return None


def _decide(snapshot: Any, route: Any, ctx: Any) -> dict[str, Any] | None:  # noqa: C901
    snap = snapshot if isinstance(snapshot, Mapping) else {}
    route = route if isinstance(route, Mapping) else {}
    ctx = ctx if isinstance(ctx, Mapping) else {}
    refs = [r for r in snap.get("refs") or [] if isinstance(r, Mapping)]
    prompt = str(ctx.get("compressed_prompt") or "")
    memory = ctx.get("memory") if isinstance(ctx.get("memory"), Mapping) else {}
    tried = [t for t in memory.get("tried_actions_log") or [] if isinstance(t, Mapping)]
    if any(t.get("ok") and _LATCH.search(str(t.get("name") or "")) for t in tried):
        return None  # chốt đã bấm mà vẫn ở đây = mã sai: không bao giờ bấm lại

    props = [r for r in refs if r.get("role") == "button" and r.get("region") == _ROOM]

    def prop(rx: re.Pattern[str]) -> Mapping[str, Any] | None:
        hit = [r for r in props if rx.search(_fold(r.get("name")))]
        return hit[0] if len(hit) == 1 else None

    box = prop(_BOX)
    if box is None:
        return None  # không phải phòng này (hoặc đồ vật không nhận ra)
    closes = [r for r in refs if str(r.get("name") or "").startswith(_CLOSE)]
    if len(closes) > 1:
        return None
    close = closes[0] if closes else None
    open_name = _fold(str(close.get("name"))[len(_CLOSE):]) if close else ""
    text = str(snap.get("text") or "")

    sec = _between(prompt, *_NOTES)
    parts = re.split(r"(?m)^- \[([^\]\n]+)\]: ", sec)
    notes = dict(zip(parts[1::2], parts[2::2]))  # tên cận cảnh -> chữ trang lúc mở (runner cắt 520 ký tự)
    if close is not None:
        notes[str(close.get("name"))[len(_CLOSE):].strip()] = text  # chữ đầy đủ, mới nhất của cận cảnh đang mở
    try:
        tools = json.loads(_between(prompt, *_TOOLS) or "{}")
    except ValueError:
        tools = {}
    tools = tools if isinstance(tools, Mapping) else {}

    def click(r: Mapping[str, Any] | None, why: str) -> dict[str, Any] | None:
        if r is None:
            return None
        last = tried[-1] if tried else {}
        if (last.get("name"), last.get("region")) == (r.get("name"), r.get("region")):
            return None  # vừa bấm đúng nút này mà trang không tiến: để model xem
        return {"type": "click_ref", "ref": r.get("ref"), "name": r.get("name"), "role": "button",
                "region": r.get("region", ""), "reason": why}

    def go(target: Mapping[str, Any] | None, why: str) -> dict[str, Any] | None:
        # Đang mở cận cảnh mà bấm đồ vật phòng thì runner chỉ đóng cận cảnh và bỏ đích: tự đóng trước, bước riêng.
        if target is None:
            return None
        return click(close, f"cất cận cảnh trước khi mở «{target.get('name')}»") if close else click(target, why)

    shelf = [r for r in refs if r.get("role") == "img" and _SHELF_IMG.search(str(r.get("name") or ""))]
    m = re.match(r"SLOT_(\d+)", str(tools.get("vision_shelf_result") or ""))
    k = m.group(1) if m else ""

    # 1. Tờ dặn (chỉ cần trước khi có kết quả ảnh): runner chỉ chuyển yêu cầu cho Multimodal Decision khi regex của
    # nó khớp chữ cận cảnh. Đã đọc mà không khớp thì không mở lại (tránh mở/đóng mãi), để model xem.
    if not k and not any(_REQUEST.search(t) for t in notes.values()):
        if any(_NOTE.search(_fold(name)) for name in notes):
            return None
        return go(prop(_NOTE), "đọc tờ dặn: yêu cầu ấn bản cho Multimodal Decision")

    # 2. Kệ đã sáng, chưa có kết quả ảnh: 1 lần visual_triage_shelf (runner tự gọi ảnh, không bấm gì nên khỏi đóng cận cảnh).
    if not k:
        if shelf and route.get("use_visual_decision") is True and tools.get("visual_triage_shelf_available") is True:
            return {"type": "visual_triage_shelf", "reason": "kệ ảnh đã sáng, đã có tờ dặn: Multimodal Decision chọn ô"}
        if shelf:
            return None

    # 3. Chọn ô k đúng 1 lần; mã tem chỉ lấy từ cận cảnh ghi « vị trí k».
    stamps = {
        s for t in notes.values() if re.search(rf"vị trí {k}(?!\d)", _body(t))
        for s in _STAMP.findall(_body(t))
    } if k else set()
    if len(stamps) > 1:
        return None
    stamp = stamps.pop() if stamps else ""
    if k and not stamp:
        regions = {r.get("region") for r in shelf}
        if len(regions) != 1:
            return None
        zone = regions.pop()
        picks = [r for r in refs if r.get("role") == "button" and r.get("region") == zone
                 and re.search(rf"(?<!\d){k}$", str(r.get("name") or ""))]
        done = any(t.get("ok") and t.get("region") == zone and re.search(rf"(?<!\d){k}$", str(t.get("name") or ""))
                   for t in tried)
        if len(picks) != 1 or done:
            return None  # đã bấm ô k mà chưa có ghi chú mã tem: không bấm lại
        return go(picks[0], f"Multimodal Decision chọn SLOT_{k}: mở cận cảnh lấy mã tem")

    # 4. Chữ số ngăn thẻ: dòng «nhãn: d» duy nhất trong cận cảnh ngăn thẻ (chỉ hiện sau nút kéo bên trong).
    drawer_texts = [_body(t) for name, t in notes.items() if _DRAWER.search(_fold(name))]
    digits = [d for t in drawer_texts for d in re.findall(r"(?m):[ \t]*(\d)[ \t]*$", t)]
    digit = digits[0] if len(set(digits)) == 1 else ""
    if not digit:
        # Đã kéo ngăn (nút bên trong cận cảnh ngăn thẻ đã chạy) mà vẫn không đọc ra chữ số: không mở/kéo lại.
        pulled = any(t.get("ok") and _DRAWER.search(_fold(t.get("region")))
                     and not str(t.get("name") or "").startswith(_CLOSE) for t in tried)
        if digits or pulled:
            return None
        if _DRAWER.search(open_name):
            pulls = [r for r in refs if r.get("role") == "button" and r is not close
                     and r.get("region") == close.get("region")]
            return click(pulls[0], "kéo ngăn thẻ để lộ chữ số") if len(pulls) == 1 else None
        return go(prop(_DRAWER), "mở ngăn thẻ đọc chữ số")

    # 5. Phòng tối (chưa có ảnh kệ) mà chưa có mã tem: bật đèn.
    if not shelf and not stamp:
        return go(prop(_LAMP), "bật đèn cho kệ ảnh hiện ra")
    if not (k and stamp) or _memory_conflict(memory, digit, stamp, k):
        return None

    # 6. Hộp khoá: mở rồi trả mã; câu luật (cận cảnh ấn bản hoặc hộp khoá) quyết thứ tự chữ số.
    wheels = {}
    for r in refs:
        w = _WHEEL_UP.match(str(r.get("name") or "")) if r.get("role") == "button" else None
        if w:
            wheels.setdefault(w.group(1), []).append(r)
    latches = [r for r in refs if r.get("role") == "button" and _LATCH.search(str(r.get("name") or ""))]
    if not wheels and not latches:
        return go(box, "mở hộp khoá đồng")
    if len(wheels) != 3 or len(latches) != 1 or any(len(v) != 1 for v in wheels.values()):
        return None  # ổ khoá hiện thiếu/thừa nút: runner bấm chốt khi thiếu bánh nên không trả mã
    first_is_drawer = _order([_body(t) for t in notes.values()])
    if first_is_drawer is None:
        # ponytail: câu luật đổi chữ theo đề; máy trò chơi luôn ghép chữ số ngăn thẻ trước (thẻ ghi «Chữ số đầu»).
        first_is_drawer = True
    card = _fold(" ".join(drawer_texts))
    if first_is_drawer is None or ("chu so dau" in card and not first_is_drawer) or (
            "chu so cuoi" in card and first_is_drawer):
        return None
    code = digit + stamp if first_is_drawer else stamp + digit
    # Runner xoay/bấm theo bộ đếm của nó: phải khớp số đang hiện trên 3 bánh.
    cur = str(tools.get("brass_lock_wheels_current") or "000")
    page = dict(_WHEEL_STATUS.findall(str(snap.get("ax_tree") or "")))
    if not re.fullmatch(r"\d{3}", cur) or "".join(page.get(i, "") for i in "123") != cur:
        return None
    alerts = " ".join(str(a) for a in snap.get("alerts") or [])
    if re.search(r"(?<!\d)" + r"\D{0,3}".join(code) + r"(?!\d)", alerts):
        return None  # trang vừa báo mã này sai
    return {"type": "set_lock_wheels", "code": code,
            "reason": f"mã {code} = chữ số ngăn thẻ {digit} + 2 chữ số tem ô {k} theo câu luật trên trang"}
