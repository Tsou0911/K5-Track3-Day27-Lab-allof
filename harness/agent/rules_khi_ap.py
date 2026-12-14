"""Luật tất định cho Buồng Khí Áp (ngữ cảnh router `khi_ap`), không gọi model.

`decide(snapshot, ctx)` trả 1 hành động khi mọi dữ kiện đã rõ và đích là duy nhất, ngược lại trả None để vòng model lo.
Không giữ trạng thái. Nguồn: `snapshot` (`refs`, `text`, `ax_tree`, `alerts`), ghi chú cận cảnh trong `<room_context>` của
`ctx["compressed_prompt"]`, `ctx["memory"]["tried_actions_log"]`.

- Năm của ấn bản: dòng chỉ gồm 4 chữ số trong ghi chú cận cảnh (đúng 1 giá trị).
- Dòng quy chế: dòng có đúng 1 số năm và nhắc tới nhãn option của ô chọn đang hiện; mốc năm và chiều so sánh đọc từ chữ.
- Ô chọn: giá trị đang chọn đọc từ `[selected]` trong `ax_tree`; chọn ô đầu tiên còn lệch (đổi bao gói làm ô ngăn tủ về mặc định).
- Nút xác nhận: khung có chữ kích hoạt mà không có chữ huỷ/đổi, đúng 1 nút, bấm 1 lần.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping

_ROOM = "Căn phòng"  # vùng đồ vật nền phòng (runner.py)
_CLOSE = "Cất lại:"  # tiền tố nút đóng cận cảnh (runner.py)
_NOTES = ("Các cận cảnh đã mở xem trong phòng hiện tại:\n", "\n\nCác trường đã điền trên biểu mẫu hiện tại:")  # runner.py
_NOTE_CAP = 520  # runner `_record_visible_notes` cắt chữ mỗi cận cảnh ở 520 ký tự
# ponytail: chữ đầy đủ của cận cảnh lúc nó còn mở (bộ nhớ tiến trình); chỉ thay ghi chú bị cắt khi ghi chú đúng là
# phần đầu của nó. Tiến trình khác / không khớp thì dùng ghi chú cắt như cũ.
_FULL: dict[str, str] = {}
# ponytail: nhận phòng bằng tên 3 đồ vật của đề công khai (runner ROOM_SIGNS dùng cùng tên); đổi tên thì trả None.
_DOSSIER = re.compile(r"hồ sơ")
_BOARD = re.compile(r"quy chế|quy định|nội quy")
_STATION = re.compile(r"điều khiển|trạm")
# Chữ của khung nút; ưu tiên coi là huỷ (từ huỷ rộng hơn: nhầm thì chỉ trả None).
_CANCEL = re.compile(r"hủy|huỷ|đổi|trả\b|bỏ\b|thoát|quay lại|hoàn tác|ngừng|dừng")
_ACTIVATE = re.compile(r"kích hoạt|mở kh(?:óa|oá)|nhả kh(?:óa|oá)|mở tủ|gửi")
_YEAR = re.compile(r"(?<!\d)\d{4}(?!\d)")
_YEAR_LINE = re.compile(r"^\s*(\d{4})\s*$", re.M)
_PRE = re.compile(r"(trước|sau|từ|đến|tới)\s+(?:năm\s+)?$")
_POST_GE = re.compile(r"\s*(?:trở\s+)?(?:đi|về sau|lên)(?!\w)")
_POST_LE = re.compile(r"\s*(?:trở\s+)?(?:về trước|xuống)(?!\w)")
_OPS = {
    "<": lambda y, n: y < n,
    "<=": lambda y, n: y <= n,
    ">": lambda y, n: y > n,
    ">=": lambda y, n: y >= n,
}
_PRE_OPS = {"trước": "<", "sau": ">", "từ": ">=", "đến": "<=", "tới": "<="}


def _low(s: Any) -> str:
    return unicodedata.normalize("NFC", str(s or "")).lower()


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


def _notes(prompt: str) -> dict[str, str]:
    """Ghi chú cận cảnh `- [tên]: chữ` của runner; ghi chú bị cắt ở 520 ký tự thì bỏ dòng cuối (có thể dở)."""
    i = prompt.find(_NOTES[0])
    j = prompt.find(_NOTES[1], i) if i >= 0 else -1
    if j < 0:
        return {}
    block = prompt[i + len(_NOTES[0]):j]
    heads = list(re.finditer(r"(?m)^- \[([^\]\n]+)\]: ", block))
    out = {}
    for k, h in enumerate(heads):
        body = block[h.end():heads[k + 1].start() - 1] if k + 1 < len(heads) else block[h.end():]
        full = _FULL.get(h.group(1), "")
        cut = len(body) >= _NOTE_CAP
        out[h.group(1)] = full if cut and full.startswith(body) else body.rsplit("\n", 1)[0] if cut else body
    return out


def _cond(line: str) -> tuple[str, int] | None:
    """(phép so, mốc năm) của 1 dòng quy chế đã hạ chữ thường; None nếu không đọc chắc được."""
    years = list(_YEAR.finditer(line))
    if len(years) != 1:
        return None
    m = years[0]
    pre = _PRE.search(line[:m.start()])
    word = pre.group(1) if pre else ""
    post = ">=" if _POST_GE.match(line, m.end()) else "<=" if _POST_LE.match(line, m.end()) else ""
    if post:
        # "từ năm N trở về trước" = <= N; "trước/sau ... trở đi" mơ hồ.
        return (post, int(m.group())) if word in ("", "từ") else None
    return (_PRE_OPS[word], int(m.group())) if word else None


def _selected(ax: str, name: str) -> str | None:
    """Option đang `[selected]` của `combobox "name"` trong cây aria; None nếu không đọc chắc được."""
    lines = ax.splitlines()
    heads = [i for i, ln in enumerate(lines) if re.match(rf'\s*- combobox "{re.escape(name)}"', ln)]
    if len(heads) != 1:
        return None
    depth = len(lines[heads[0]]) - len(lines[heads[0]].lstrip())
    picked = []
    for ln in lines[heads[0] + 1:]:
        if len(ln) - len(ln.lstrip()) <= depth:
            break
        m = re.match(r'\s*- option "(.*?)"(?=.*\[selected\])', ln)
        if m:
            picked.append(m.group(1))
    return picked[0] if len(picked) == 1 else None


def _frame(lines: list[str], region: str, name: str) -> str:
    """Chữ khung của nút: tên vùng + các dòng mô tả ngay sau nó trên trang, tới dòng tên nút."""
    i = next((k for k, ln in enumerate(lines) if ln == region), -1)
    out = [region]
    for ln in lines[i + 1:i + 6] if i >= 0 else []:
        if ln == name:
            break
        out.append(ln)
    return _low(" ".join(out))


def _activation(refs: list, text: str) -> Mapping[str, Any] | None:
    lines = [ln.strip() for ln in text.splitlines()]
    picks = []
    for b in refs:
        if b.get("role") != "button" or b.get("region") in (_ROOM, "", None) or (b.get("name") or "").startswith(_CLOSE):
            continue
        frame = _frame(lines, str(b["region"]), str(b.get("name") or ""))
        if _ACTIVATE.search(frame) and not _CANCEL.search(frame):
            picks.append(b)
    return picks[0] if len(picks) == 1 else None


def _station_step(snap: Mapping[str, Any], refs: list, combos: list, year: int, texts: list[str], memory: Any) -> dict[str, Any] | None:
    if len(combos) > 2:
        return None
    labels = [[o for o in c.get("options") or [] if str(o).strip()] for c in combos]
    lines = dict.fromkeys(ln for t in texts for ln in _low(t).splitlines() if _YEAR.search(ln) and not _YEAR_LINE.match(ln))
    hits = []
    for ln in lines:
        said = [[o for o in opts if re.search(rf"(?<!\w){re.escape(_low(o))}(?!\w)", ln)] for opts in labels]
        if not any(said):
            continue
        cond = _cond(ln)
        if cond is None:
            return None
        if _OPS[cond[0]](year, cond[1]):
            hits.append(said)
    if len(hits) != 1:
        return None
    ax = str(snap.get("ax_tree") or "")
    for i, (box, want) in enumerate(zip(combos, hits[0])):
        if len(want) != 1:
            return None
        cur = _selected(ax, str(box.get("name") or ""))
        if cur is None:
            return None
        if _low(cur) != _low(want[0]):
            return _act("select_ref", box, f"năm {year} khớp quy chế → {want[0]}", value=want[0], field=("package", "cabinet")[i])
    if len(combos) != 2 or snap.get("alerts"):
        return None
    btn = _activation(refs, str(snap.get("text") or ""))
    if btn is None or _tries(memory, "click_ref", btn):
        return None  # không phân biệt được khung, hoặc đã bấm 1 lần: để model đọc kết quả
    return _act("click_ref", btn, "2 ô đã đúng quy chế: xác nhận ở khung kích hoạt")


def _decide(snap: Mapping[str, Any], ctx: Mapping[str, Any]) -> dict[str, Any] | None:
    refs = [r for r in snap.get("refs") or [] if isinstance(r, Mapping) and _visible(r)]
    if any(r.get("in_dialog") for r in refs):
        return None
    props = [r for r in refs if r.get("role") == "button" and r.get("region") == _ROOM]
    found = [[r for r in props if rx.search(_low(r.get("name")))] for rx in (_DOSSIER, _BOARD, _STATION)]
    if any(len(f) != 1 for f in found) or len({id(f[0]) for f in found}) != 3:
        return None
    dossier, board, station = (f[0] for f in found)
    memory = ctx.get("memory") or {}
    close = [r for r in refs if (r.get("name") or "").startswith(_CLOSE)]
    if len(close) == 1:
        _FULL[close[0]["name"][len(_CLOSE):].strip()] = str(snap.get("text") or "").strip()
    notes = _notes(str(ctx.get("compressed_prompt") or ""))
    texts = [*notes.values(), str(snap.get("text") or "")]
    years = {int(y) for t in texts for y in _YEAR_LINE.findall(t)}
    year = years.pop() if len(years) == 1 else None
    combos = [r for r in refs if r.get("role") == "combobox" and r.get("region") != _ROOM]
    if close:
        if len(close) != 1:
            return None
        if combos:
            return None if year is None else _station_step(snap, refs, combos, year, texts, memory)
        if close[0]["name"][len(_CLOSE):].strip() == station.get("name"):
            return None  # trạm mở mà không có ô chọn: không đóng-mở vòng
        if all(r is close[0] or r.get("region") == _ROOM or r.get("role") == "img" for r in refs):
            return _act("click_ref", close[0], "cận cảnh chỉ để đọc, chữ đã vào ghi chú: cất lại")
        return None
    for prop, missing in ((dossier, year is None), (board, False)):
        if prop.get("name") in notes or _tries(memory, "click_ref", prop):
            if missing:
                return None  # đã đọc mà không thấy dữ kiện: không mở lại
            continue
        return _act("click_ref", prop, f"mở «{prop.get('name')}» để đọc")
    # Mở lại trạm tối đa 1 lần (model có thể đã đóng nó); trạm mở mà rỗng thì không vòng tới hết bước.
    if year is None or _tries(memory, "click_ref", station) >= 2:
        return None
    return _act("click_ref", station, "đã đọc hồ sơ và quy chế: mở trạm điều khiển")


def decide(snapshot: Any, ctx: Any) -> dict[str, Any] | None:
    """Hành động tất định cho Buồng Khí Áp, hoặc None khi chưa chắc. Không bao giờ ném lỗi."""
    try:
        return _decide(snapshot if isinstance(snapshot, Mapping) else {}, ctx if isinstance(ctx, Mapping) else {})
    except Exception:  # noqa: BLE001 — lỗi bất kỳ = chưa chắc, để vòng model quyết
        return None
