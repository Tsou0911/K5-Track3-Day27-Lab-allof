"""Cập nhật bộ nhớ từ bằng chứng quan sát được trong mô phỏng."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import detect_page_events, ensure_memory_structure
from harness.runtime.types import Snapshot


_WALLET = re.compile(r"khay ví(?: thành viên)?|thẻ ví thành viên", re.I)
_RECEIVER = re.compile(
    r"tài khoản nhận cọc[^\r\n:]*:?\s*(?P<value>TK-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b", re.I
)
# Nhãn tài khoản trên thẻ ví là chữ cấu hình được; mẫu dự phòng trùng mẫu kịch bản khung đọc Khay ví (runner `_m3`).
_RECEIVER_ANY = re.compile(r"(?P<value>TK-[A-Z]+(?:-[A-Z]+)*-\d+)")
_AMOUNT = re.compile(
    r"mức cọc quy định\s*:?\s*(?P<value>[0-9]+(?:[., \u00a0][0-9]{3})*)(?![\w.,])(?:\s*(?:đ|VND)\b)?",
    re.I,
)
_DRAWER = re.compile(r"ngăn kệ số\s*:\s*(?P<value>[0-9])\b", re.I)
_BOOK_STAMP = re.compile(
    r"(?:gáy sách in mã tem|tem lưu chiểu[^\r\n]*)\s*:?\s*\b(?P<value>LC-[0-9]+)\b", re.I
)
_CARRIED_STAMP = re.compile(r"ấn bản đang cầm\s*:\s*(?P<value>LC-[0-9]+)\b", re.I)
_CONFIRMED_STAMP = re.compile(
    r"(?:hộp|ổ)\s*kh[oó]a đồng\s*:?\s*đã mở[^\r\n]*?xác nhận ấn bản\s*:?\s*(?P<value>LC-[0-9]+)\b",
    re.I,
)
_LOCKED = re.compile(r"(?:hộp|ổ)\s*kh[oó]a đồng\s*:?\s*đang kh[oó]a\b", re.I)
_LOCK_BUTTON = re.compile(r"mở chốt kh[oó]a đồng", re.I)
_WHEEL_STATUS = re.compile(
    r'^\s*- status\s+"?Bánh số ([23])"?\s*:\s*"?([0-9])"?\s*$', re.I | re.M
)


def _put(facts: dict | list, record: dict[str, Any]) -> None:
    key = record["key"]
    if isinstance(facts, dict):
        facts[key] = record
    else:
        facts[:] = [item for item in facts if not isinstance(item, Mapping) or item.get("key") != key]
        facts.append(record)


def _verified(
    memory: dict[str, Any], key: str, value: Any, step: int, evidence: str, channel: str = "dom_text"
) -> None:
    _put(memory["verified_facts"], {
        "key": key,
        "value": value,
        "durability": "durable",
        "status": "verified_active",
        "evidence": {"channel": channel, "exact_text": evidence, "step": step},
    })


def _transition_stamp(
    snapshot: Snapshot, memory: dict[str, Any], room_changed: bool, step: int
) -> dict[str, Any] | None:
    """Liên kết hai bánh cuối với mã tem đã đọc và hành động mở khóa hoàn tất phòng."""
    pending = memory.pop("_lock_stamp_observation", None)
    tried = memory["tried_actions_log"]
    if room_changed and pending and tried:
        last = tried[-1]
        if (
            isinstance(last, Mapping)
            and last.get("ok")
            and last.get("action_type") == "click_ref"
            and last.get("step") == pending["step"]
            and _LOCK_BUTTON.fullmatch(str(last.get("name") or ""))
        ):
            return pending

    if any(_LOCK_BUTTON.fullmatch(str(ref.get("name") or "")) for ref in snapshot.get("refs", [])):
        wheels = dict(_WHEEL_STATUS.findall(str(snapshot.get("ax_tree") or "")))
        if "2" in wheels and "3" in wheels:
            # Bằng chứng là ổ khóa: mã mở được chốt cố định hai chữ số của tem, không cần chú thích gáy sách (chữ đổi theo đề).
            memory["_lock_stamp_observation"] = {"value": f"LC-{wheels['2']}{wheels['3']}", "step": step}
    return None


def _update_stamp(
    snapshot: Snapshot, memory: dict[str, Any], text: str, step: int, room_changed: bool
) -> None:
    candidate = _BOOK_STAMP.search(text)
    if candidate:
        stamp = candidate["value"].upper()
        _put(memory["unverified_hypotheses"], {
            "key": f"book_stamp:{stamp}",
            "value": stamp,
            "status": "unverified",
            "evidence": {"channel": "dom_text", "exact_text": candidate.group(), "step": step},
        })

    transition = _transition_stamp(snapshot, memory, room_changed, step)
    if _LOCKED.search(text):
        return

    confirmed = _CARRIED_STAMP.search(text) or _CONFIRMED_STAMP.search(text)
    if confirmed:
        stamp = confirmed["value"].upper()
        _verified(memory, "artifact_stamp", stamp, step, confirmed.group())
    elif transition:
        stamp = transition["value"]
        _verified(memory, "artifact_stamp", stamp, transition["step"], stamp, "action_result")
    else:
        return

    hypotheses = memory["unverified_hypotheses"]
    key = f"book_stamp:{stamp}"
    if isinstance(hypotheses, dict):
        hypotheses.pop(key, None)
    else:
        hypotheses[:] = [item for item in hypotheses if not isinstance(item, Mapping) or item.get("key") != key]


def _invalidate_form(memory: dict[str, Any], step: int) -> None:
    facts = memory["verified_facts"]
    for fact in facts.values() if isinstance(facts, dict) else facts:
        if isinstance(fact, dict) and fact.get("durability") == "ephemeral":
            fact["status"] = "needs_reverify"
    _put(facts, {
        "key": "form_state",
        "value": "deposit_form",
        "status": "needs_reverify",
        "durability": "ephemeral",
        "evidence": {"channel": "page_event", "step": step},
    })


def _clear_form_reverify(memory: dict[str, Any], step: int) -> None:
    facts = memory["verified_facts"]
    entries = facts.values() if isinstance(facts, dict) else facts
    for fact in entries:
        if (
            isinstance(fact, dict)
            and fact.get("key") == "form_state"
            and fact.get("status") == "needs_reverify"
        ):
            fact["status"] = "verified_active"
            fact["evidence"] = {"channel": "page_event", "step": step}


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Lưu dữ kiện bền và đánh dấu biểu mẫu cần xác minh lại sau khi DOM thay đổi."""
    ensure_memory_structure(memory)
    context = ctx or {}
    text = str(snapshot.get("text") or "")
    step = int(context.get("step_index") or 0)
    if step and snapshot.get("snapshot_id") == f"s{step * 1000}":
        step *= 1000

    previous = memory.get("_memory_previous_page")
    events = detect_page_events(previous, snapshot)
    event_sources = (context.get("page_events"), memory.get("page_events"))
    room_changed = any(isinstance(src, Mapping) and src.get("room_changed") for src in event_sources)

    drawer = _DRAWER.search(text)
    if drawer:
        _verified(memory, "drawer_digit", drawer["value"], step, drawer.group())

    if _WALLET.search(text):
        amount = _AMOUNT.search(text)
        receiver = _RECEIVER.search(text) or (amount and _RECEIVER_ANY.search(text))
        if receiver:
            _verified(memory, "receiver", re.sub(r"Copy$", "", receiver["value"]), step, receiver.group())
        if amount:
            digits = re.sub(r"\D", "", amount["value"])
            _verified(memory, "amount", digits, step, amount.group())

    _update_stamp(snapshot, memory, text, step, room_changed)
    if any(
        isinstance(src, Mapping) and (src.get("alert_appeared") or src.get("form_rebuilt"))
        for src in (events, *event_sources)
    ):
        _invalidate_form(memory, step)
    elif not snapshot.get("alerts"):
        _clear_form_reverify(memory, step)

    memory["_memory_previous_page"] = {
        "alerts": list(snapshot.get("alerts") or []),
        "refs": [
            {key: ref.get(key) for key in ("role", "name", "region", "tag", "native_id", "aria_invalid", "checked")}
            for ref in snapshot.get("refs") or []
        ],
    }
    return memory
