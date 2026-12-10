#!/usr/bin/env python3
"""文本度量(权威实现,新渲染器统一消费)。

与 v1.x 三渲染器标定完全一致(微软雅黑):
CJK/全角 1em · 大写·数字 0.68em · 小写 0.56em · 窄标点 0.34em · 全角区间 0x2000-22FF 等。
偏保守防截断;改动需全场景复核(2026-09-29 实证:全大写串出框)。
"""
from __future__ import annotations

import re

BREAK_AT = ("·", "(", ":", " ", ",", "/", ";")


def text_width(s: str, size: float) -> float:
    """字符类别宽度估算,偏保守(防浏览器实际渲染截断)。"""
    w = 0.0
    for ch in s:
        o = ord(ch)
        if (o > 0x2E80 or 0x2000 <= o <= 0x22FF or 0x2460 <= o <= 0x24FF
                or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFF60):
            w += size
        elif ch.isupper() or ch.isdigit():
            w += size * 0.68
        elif ch in "iljfrt.,:;'!|()[]- ":
            w += size * 0.34
        else:
            w += size * 0.56
    return w


def wrap_subtitle(text: str, max_w: float, font_px: float) -> list[str]:
    """副标题按语义段(·/；;等)优先折行,段超宽再按字符折。"""
    segs = [s for s in re.split(r"(?<=[·；;，：）)])", text) if s]
    lines: list[str] = []
    cur = ""
    for seg in segs:
        if cur and text_width(cur + seg, font_px) <= max_w:
            cur += seg
            continue
        if cur:
            lines.append(cur)
            cur = ""
        if text_width(seg, font_px) <= max_w:
            cur = seg
        else:
            for ch in seg:
                if cur and text_width(cur + ch, font_px) > max_w:
                    lines.append(cur)
                    cur = ""
                cur += ch
    if cur:
        lines.append(cur)
    return lines


def autowrap(text: str, max_w: float, size: float) -> list[str] | None:
    """节点文字断行(标点 · ( : 空格 逗号 斜杠 分号 前断);超宽且断不动返回 None。"""
    if text_width(text, size) <= max_w:
        return [text]
    lines: list[str] = []
    cur = ""
    for ch in text:
        if cur and text_width(cur + ch, size) > max_w:
            cut = max(cur.rfind(b, 0, len(cur)) for b in BREAK_AT)
            if cut > 0:
                lines.append(cur[:cut].rstrip(" ·:"))
                cur = cur[cut:].lstrip(" ")
            else:
                lines.append(cur)
                cur = ""
        cur += ch
    if cur:
        lines.append(cur)
    ok = all(text_width(l, size) <= max_w for l in lines)
    return lines if ok else None
