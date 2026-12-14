"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

# Mốc nguyên văn trong `LiveLLMPlanner._build_user_prompt` (harness/runtime/runner.py).
_HISTORY = "Lịch sử hành động gần nhất trong phòng:\n"
_HISTORY_END = "\n</room_context>"
_REFS = "\ninteractive_refs:\n"
_REFS_END = "\n</current_snapshot>"
KEEP_HISTORY_LINES = 6


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Nén không mất dữ kiện: minify JSON `interactive_refs` và chỉ giữ 6 dòng lịch sử cuối trong phòng.

    Giữ nguyên `<delegation>`, 3 khối bộ nhớ, `<route_and_tools>`, ghi chú cận cảnh, `alerts`, `visible_text`.
    Không nhận ra cấu trúc prompt -> trả nguyên `default_prompt`.

    Kiểm nhanh: python -m pytest -q tests/public -k CompressContext
    """
    p = default_prompt
    i = p.rfind(_REFS)
    j = p.find(_REFS_END, i) if i >= 0 else -1
    h = p.find(_HISTORY)
    k = p.find(_HISTORY_END, h) if h >= 0 else -1
    if not (0 <= h < k < i < j):
        return default_prompt
    try:
        refs = json.loads(p[i + len(_REFS):j])
    except ValueError:
        return default_prompt
    history = p[h + len(_HISTORY):k].split("\n")[-KEEP_HISTORY_LINES:]
    return (
        p[:h + len(_HISTORY)]
        + "\n".join(history)
        + p[k:i + len(_REFS)]
        + json.dumps(refs, ensure_ascii=False, separators=(",", ":"))
        + p[j:]
    )
