"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

# Mốc nguyên văn trong `LiveLLMPlanner._build_user_prompt` (harness/runtime/runner.py) và `render_memory_blocks`.
_LOG = "<progress_log>\n"
_LOG_END = "\n</progress_log>"
_HISTORY = "Lịch sử hành động gần nhất trong phòng:\n"
_HISTORY_END = "\n</room_context>"
_REFS = "\ninteractive_refs:\n"
_REFS_END = "\n</current_snapshot>"
# ponytail: 6 dòng lịch sử phòng + 6 mục tried_actions_log cuối; agent cần nhớ xa hơn thì đọc verified_facts / ghi chú cận cảnh.
KEEP_LAST = 6


def _compact(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Nén prompt mặc định của runner:

    - `<progress_log>`: bỏ thụt lề JSON, `tried_actions_log` chỉ giữ 6 mục cuối (khối lớn nhất, tăng theo bước).
    - Lịch sử hành động trong phòng: giữ 6 dòng cuối.
    - `interactive_refs`: minify JSON, không bỏ phần tử nào.

    Giữ nguyên `<delegation>`, `<verified_facts>`, `<unverified_hypotheses>`, `<route_and_tools>`,
    ghi chú cận cảnh, `alerts`, `visible_text`. Không nhận ra cấu trúc prompt -> trả nguyên `default_prompt`.

    Kiểm nhanh: python -m pytest -q tests/public -k CompressContext
    """
    p = default_prompt
    a = p.find(_LOG)
    b = p.find(_LOG_END, a) if a >= 0 else -1
    h = p.find(_HISTORY, b) if b >= 0 else -1
    k = p.find(_HISTORY_END, h) if h >= 0 else -1
    i = p.rfind(_REFS)
    j = p.find(_REFS_END, i) if i >= 0 else -1
    if not (0 <= a < b < h < k < i < j):
        return default_prompt
    try:
        log = json.loads(p[a + len(_LOG):b])
        refs = json.loads(p[i + len(_REFS):j])
    except ValueError:
        return default_prompt
    if isinstance(log, dict) and isinstance(log.get("tried_actions_log"), list):
        log["tried_actions_log"] = log["tried_actions_log"][-KEEP_LAST:]
    history = p[h + len(_HISTORY):k].split("\n")[-KEEP_LAST:]
    return (
        p[:a + len(_LOG)]
        + _compact(log)
        + p[b:h + len(_HISTORY)]
        + "\n".join(history)
        + p[k:i + len(_REFS)]
        + _compact(refs)
        + p[j:]
    )
