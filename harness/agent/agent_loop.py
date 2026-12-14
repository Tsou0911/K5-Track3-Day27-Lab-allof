"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.agent import rules_khi_ap, rules_muc_luc, rules_thu_ngan, rules_tien_sanh
from harness.runtime.types import Snapshot, StepContext

# Lớp đầu: luật tất định theo khối `context_id` của router ($0, không gọi model). None = chưa chắc -> nhánh nhanh -> model.
_RULES: dict[str, Callable[..., Any]] = {
    "tien_sanh": lambda snap, route, ctx: rules_tien_sanh.decide(snap, ctx),
    "khi_ap": lambda snap, route, ctx: rules_khi_ap.decide(snap, ctx),
    "thu_ngan": lambda snap, route, ctx: rules_thu_ngan.decide(snap, ctx),
    "muc_luc": rules_muc_luc.decide,
}

# Nhãn khoá là chuỗi cố định trong simulation/render_stage.py; regex yêu cầu giống `_record_visible_notes` của runner.
_WHEEL = re.compile(r"^Bánh số [123]: (?:tăng|giảm)$")
_SHELF = re.compile(r"Giá trưng bày", re.I)  # region kệ ảnh, runner.py cũng hardcode (auto-close cận cảnh)
_REQUEST = re.compile(r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp)[^\n]*:\s*\n*(.+)", re.I)
_NOTES = ("Các cận cảnh đã mở xem trong phòng hiện tại:\n", "\n\nCác trường đã điền trên biểu mẫu hiện tại:")
_HISTORY = ("Lịch sử hành động gần nhất trong phòng:\n", "\n</room_context>")
_REF_TYPES = ("click_ref", "fill_ref", "select_ref", "check_ref")
# request_handoff không có ở đây: mọi trang có ô one-time-code đã đi nhánh nhanh, model gọi nó ở chỗ khác là bàn giao sai.
_MODEL_TYPES = (*_REF_TYPES, "set_lock_wheels", "wait", "done")


def _between(text: str, start: str, end: str) -> str:
    # ponytail: lấy lần xuất hiện đầu tiên; chữ trên trang cố tình chứa đúng các mốc này mới đánh lừa được.
    i = text.find(start)
    if i < 0:
        return ""
    i += len(start)
    j = text.find(end, i)
    return text[i:j] if j >= 0 else ""


def _block(prompt: str, tag: str) -> dict[str, Any]:
    """JSON trong `<tag>...</tag>` (route_and_tools) — khối đứng trước phần chữ trang nên không giả mạo được."""
    try:
        val = json.loads(_between(prompt, f"<{tag}>\n", f"\n</{tag}>") or "{}")
    except ValueError:
        return {}
    return val if isinstance(val, dict) else {}


def _shelf_pick(prompt: str, tools: Mapping[str, Any]) -> tuple[str, bool]:
    """(k của `vision_shelf_result: SLOT_k`, đã chọn xong chưa). Xong = ghi chú cận cảnh ấn bản có " · vị trí k"
    (chuỗi cố định của simulation/render_stage.py), tức mã tem của ô k đã nằm trong `<room_context>`."""
    m = re.match(r"SLOT_(\d+)", str(tools.get("vision_shelf_result") or ""))
    if not m:
        return "", False
    return m.group(1), bool(re.search(rf"· vị trí {m.group(1)}(?!\d)", _between(prompt, *_NOTES)))


def _fast_path(refs: list, prompt: str) -> dict[str, Any] | None:
    """Các bước tất định không cần LLM; mơ hồ thì trả None để model quyết."""
    otp = next((r for r in refs if r.get("autocomplete") == "one-time-code"), None)
    if otp is not None:
        return {"type": "request_handoff", "ref": otp["ref"], "reason": "ô one-time-code: bàn giao chủ thẻ"}

    # Không có nhánh tự bấm chốt theo bộ đếm bánh số của runner: luật phòng kệ đã từ chối khi số trên trang lệch bộ đếm,
    # khi đó không gì được bấm chốt.
    tools = _block(prompt, "route_and_tools")
    wheels = str(tools.get("brass_lock_wheels_current") or "")

    if tools.get("visual_triage_shelf_available") is True:
        notes = _between(prompt, *_NOTES)
        m = _REQUEST.search(notes)
        if m:
            act = {"type": "visual_triage_shelf", "reason": "kệ ảnh: hỏi Multimodal Decision theo tờ dặn"}
            rest = notes[m.end():]
            # ponytail: ghi chú cận cảnh bị runner cắt 520 ký tự; yêu cầu chạm cuối ghi chú có thể đã bị cắt,
            # khi đó bỏ `query` để runner dùng bản đầy đủ nó tự đọc được.
            if rest and not rest.startswith("\n- ["):
                act["query"] = m.group(1).strip()
            return act

    k, picked = _shelf_pick(prompt, tools)
    if k and not wheels and not picked:
        btns = [r for r in refs if r.get("role") == "button" and re.search(rf"vị trí {k}$", r.get("name") or "")]
        # Đã bấm = dòng «tên nút» trong lịch sử ngay sau cú bấm, hoặc ghi chú mã tem của ô k.
        if len(btns) == 1 and f"«{btns[0]['name']}»" not in _between(prompt, *_HISTORY):
            # Cận cảnh đang mở thì runner chỉ chạy «Cất lại: …» và bỏ cú bấm ô kệ (runner.py auto-close), nên tự đóng
            # trước: cú bấm ô kệ chỉ phát ra 1 lần và chạy thật.
            close = next((r for r in refs if (r.get("name") or "").startswith("Cất lại:")), None)
            b = close or btns[0]
            return {
                "type": "click_ref", "ref": b["ref"], "name": b["name"], "role": "button", "region": b.get("region", ""),
                "reason": f"đóng cận cảnh trước khi chọn SLOT_{k}" if close else f"Multimodal Decision chọn SLOT_{k}",
            }

    # Cận cảnh chỉ để đọc (ngoài «Cất lại: …» không còn điều khiển nào ngoài phòng/kệ/ảnh) -> đóng không gọi model.
    # Runner đã chép chữ trang vào ghi chú cận cảnh ở chính bước này. Gọi model cũng không giữ thêm được gì: đích nó
    # chọn bị runner auto-close bỏ đi, bước sau vẫn chỉ còn ghi chú (runner cắt 520 ký tự, `_record_visible_notes`).
    close = next((r for r in refs if (r.get("name") or "").startswith("Cất lại:")), None)
    if close is not None and not any(
        r is not close and r.get("role") != "img" and r.get("region") != "Căn phòng"
        and not _SHELF.search(r.get("region") or "")
        for r in refs
    ):
        return {
            "type": "click_ref", "ref": close["ref"], "name": close["name"], "role": "button",
            "region": close.get("region", ""), "reason": "cận cảnh đã đọc xong (chữ nằm trong ghi chú): cất lại",
        }
    return None


def _resolve(act: Mapping[str, Any], refs: list) -> tuple[dict[str, Any] | None, str]:
    ref, name, region = (str(act.get(k) or "").strip() for k in ("ref", "name", "region"))
    item = next((r for r in refs if r.get("ref") == ref), None) if ref else None
    if item is None:
        cands = [r for r in refs if name and r.get("name") == name and (not region or r.get("region") == region)]
        if len(cands) != 1:
            return None, f"ref {ref or '?'} / name {name!r} không chỉ đúng 1 phần tử trong interactive_refs hiện tại"
        item = cands[0]
    twins = [r for r in refs if r.get("role") == item.get("role") and r.get("name") == item.get("name")]
    if len(twins) > 1 and region:
        # Như execute_action của vai C: phần tử trùng (role, name) được chọn theo `region`, không theo `ref`
        # (thiếu region thì runner điền region của chính ref đó).
        in_region = [r for r in twins if r.get("region") == region]
        if len(in_region) != 1:
            regions = ", ".join(f"«{r.get('region')}»" for r in twins)
            return None, f"«{item.get('name')}» có {len(twins)} phần tử trùng tên ở {regions}: trả kèm `region` nguyên văn của đúng một"
        item = in_region[0]
    return item, ""


def _problem(act: Any, refs: list, tools: Mapping[str, Any], picked: bool) -> str:
    """Lỗi của hành động model trả về ("" = hợp lệ)."""
    if not isinstance(act, Mapping):
        return "không phải JSON object"
    t = act.get("type")
    if t == "visual_triage_shelf":
        return "" if tools.get("visual_triage_shelf_available") is True else (
            "visual_triage_shelf chỉ dùng khi visual_triage_shelf_available=true"
        )
    if t not in _MODEL_TYPES:
        return f"type {t!r} không dùng ở bước này (chỉ bàn giao khi có ô one-time-code)"
    if t == "set_lock_wheels":
        if not re.fullmatch(r"\d{3}", str(act.get("code") or "").strip()):
            return "set_lock_wheels cần code đúng 3 chữ số"
        if not any(_WHEEL.match(r.get("name") or "") for r in refs):
            return "chưa thấy bánh số: mở hộp khoá trước khi set_lock_wheels"
        return ""
    if t not in _REF_TYPES:
        return ""
    item, err = _resolve(act, refs)
    if item is None:
        return err
    if picked and _SHELF.search(item.get("region") or ""):
        return ("đã chọn xong ấn bản, mã tem đã có trong ghi chú cận cảnh: không bấm gì trên giá trưng bày nữa. "
                "Chưa có chữ số của ngăn thẻ thì mở ngăn thẻ đọc; đã đủ 3 chữ số thì mở hộp khoá rồi trả set_lock_wheels")
    if _WHEEL.match(item.get("name") or ""):
        return ("không bấm bánh số bằng tay; chỉ trả set_lock_wheels khi cả 3 chữ số đã đọc được trên bằng chứng, "
                "thiếu chữ số nào thì đi đọc nguồn của nó")
    value = str(act.get("value") or "").strip()
    if t in ("fill_ref", "select_ref") and not value:
        return f"{t} cần value"
    options = item.get("options") or []
    if t in ("fill_ref", "select_ref") and options and value not in options:
        return f"value {value!r} không có trong options {options}"
    return ""


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Luật của phòng (theo `context_id`) trước, rồi nhánh nhanh tất định, sau đó 1 lần `call_chat` + kiểm hành động,
    sai thì sửa 1 lần, vẫn sai thì `wait`. Hành động của luật qua cùng bộ kiểm `_problem` với câu trả lời của model.

    Trạng thái chỉ lấy từ `snapshot`, `route` và `ctx["compressed_prompt"]`. Tối đa 2 lần gọi chat / bước.
    Không bọc `call_chat` trong try: lỗi hạ tầng / hết ngân sách phải nổi lên runtime.

    Kiểm nhanh: python -m pytest -q tests/public -k AgentLoop
    """
    refs = snapshot.get("refs") or []
    prompt = str(ctx.get("compressed_prompt") or "")
    tools = _block(prompt, "route_and_tools")
    picked = _shelf_pick(prompt, tools)[1]
    rule = _RULES.get(str(route.get("context_id") or ""))
    try:
        act = rule(snapshot, route, ctx) if rule is not None else None
    except Exception:  # noqa: BLE001 — luật ném lỗi = chưa chắc, như trả None
        act = None
    if isinstance(act, Mapping) and not _problem(act, refs, tools, picked):
        return dict(act)

    fast = _fast_path(refs, prompt)
    if fast is not None:
        return fast

    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text, err = prompt, ""
    for _ in range(2):
        resp = llm_tools["call_chat"](
            system_prompt=sys_p,
            user_text=user_text,
            model=str(route.get("model") or ""),
            reasoning_effort=str(route.get("reasoning_effort") or "default"),
            max_output_tokens=route.get("max_output_tokens"),
            temperature=route.get("temperature"),
            send_image=bool(route.get("send_image") and not route.get("use_visual_decision")),
        )
        act = resp.get("parsed") if isinstance(resp, Mapping) else None
        err = _problem(act, refs, tools, picked)
        if not err:
            return dict(act)  # type: ignore[arg-type]
        user_text = f"{prompt}\n\nHành động vừa trả bị từ chối: {err}.\nHãy trả lại đúng 1 JSON hành động hợp lệ."
    return {"type": "wait", "reason": f"model trả hành động không hợp lệ 2 lần: {err}"}
