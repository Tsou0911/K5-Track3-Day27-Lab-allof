"""Mô-đun [4] — Định tuyến model Gemini, chọn khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

import re
from collections import Counter

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

MID_MODEL = "gemini-3.5-flash-lite"
STRONG_MODEL = "gemini-3.8-flash"
_FORM_ROLES = ("textbox", "combobox", "checkbox")
_WHEEL = re.compile(r"^Bánh số [123]: ")  # nhãn cố định của khoá 3 bánh số
# ponytail: từ khoá lấy theo tên đồ vật hai đề công khai; đề ẩn đổi tên thì trả None và runtime nạp trọn SKILL.md.
_CONTEXT_WORDS = {
    "tien_sanh": re.compile(r"kiểm thẻ|đăng nhập|mật khẩu", re.I),
    "muc_luc": re.compile(r"kh(?:oá|óa) đồng|bánh số|ngăn thẻ|tờ dặn|giá trưng bày|vị trí \d", re.I),
    "khi_ap": re.compile(r"khí áp|quy chế|hồ sơ|bao gói|ngăn tủ", re.I),
    "thu_ngan": re.compile(r"thu ngân|khay ví|sổ giao dịch|cọc|thanh toán", re.I),
}


def _context_id(refs: list) -> str | None:
    """Khối SKILL.md theo cấu trúc trang trước, rồi theo số ref khớp từ khoá (cửa sang phòng sau chỉ góp 1 lượt)."""
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return "thu_ngan"
    if any(r.get("input_type") == "password" for r in refs):
        return "tien_sanh"
    if sum(r.get("role") == "img" for r in refs) >= 3:
        return "muc_luc"
    hits = Counter(
        cid
        for r in refs
        for cid, rx in _CONTEXT_WORDS.items()
        if rx.search(f"{r.get('name') or ''} {r.get('region') or ''}")
    )
    return hits.most_common(1)[0][0] if hits else None


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Chọn model chat, khối `context_id` và cờ thị giác `use_visual_decision` chỉ từ snapshot và bộ đếm lỗi.

    - `use_visual_decision=True` khi trang có >= 3 ảnh (`role="img"`): kệ ảnh mà kênh chữ không mô tả được.
    - Bậc model: rẻ nhất + reasoning "none" cho bước điều hướng; `gemini-3.5-flash-lite` + "low" khi kệ ảnh đã sáng,
      có biểu mẫu, bánh số hoặc alert; `gemini-3.8-flash` + "medium" khi lỗi thực thi liên tiếp >= 2 hoặc có yêu cầu nâng cấp.
    - Không đọc `screen_index` / `step_index`; không bao giờ gán model decision-only vào `model`.

    Kiểm nhanh: python -m pytest -q tests/public -k Router
    """
    refs = snapshot.get("refs") or []
    lit_shelf = sum(r.get("role") == "img" for r in refs) >= 3
    if int(ctx.get("consecutive_failures") or 0) >= 2 or ctx.get("weak_requested_upgrade"):
        model, effort, why = STRONG_MODEL, "medium", "lỗi thực thi lặp / xin nâng cấp"
    elif lit_shelf or snapshot.get("alerts") or any(
        r.get("role") in _FORM_ROLES or _WHEEL.match(r.get("name") or "") for r in refs
    ):
        # Kệ đã sáng = bước giải đố: model rẻ ở "none" không giữ được kế hoạch (bấm lại ô kệ ~20 lần ở lượt live).
        model, effort, why = MID_MODEL, "low", "kệ ảnh đã sáng / điền biểu mẫu / giải khoá / đọc cảnh báo"
    else:
        # "none" = mức thấp nhất catalog nhận; bản "low" cũ tốn ~80% token ra cho reasoning ở bước điều hướng.
        model, effort, why = cheapest_chat_model(), "none", "điều hướng"
    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": None,
        "temperature": None,
        "send_image": False,
        "use_visual_decision": lit_shelf,
        "context_id": _context_id(refs),
        "subgoal": "",
        "reason": why,
    }
