#!/usr/bin/env python3
"""语义色体系 + 主题预设(CSS 变量化输出;新渲染器消费,旧渲染器不动)。

语义优先级:改动 > 判定 > 异常 > 完成 > 既有 > 外部 > 存储(单节点单色,冗余用徽章/形状)。
"""
from __future__ import annotations

NODE_SEM = {
    "changed":  {"fill": "#FFF3E0", "stroke": "#E65100", "text": "#BF360C", "bold": True,  "legend": "本次改动"},
    "decision": {"fill": "#FFF9C4", "stroke": "#F9A825", "text": "#263238", "bold": True,  "legend": "判定"},
    "error":    {"fill": "#FFEBEE", "stroke": "#C62828", "text": "#B71C1C", "bold": True,  "legend": "异常/失败"},
    "success":  {"fill": "#E8F5E9", "stroke": "#2E7D32", "text": "#1B5E20", "bold": False, "legend": "完成终态"},
    "existing": {"fill": "#E3F2FD", "stroke": "#1E88E5", "text": "#263238", "bold": False, "legend": "既有逻辑"},
    "external": {"fill": "#FFFFFF", "stroke": "#90A4AE", "text": "#37474F", "bold": False, "legend": "外部系统", "dash": "5,3"},
    "storage":  {"fill": "#ECEFF1", "stroke": "#607D8B", "text": "#263238", "bold": False, "legend": "存储/DB"},
    # 新图型扩展(架构/数据流)
    "gateway":  {"fill": "#EDE7F6", "stroke": "#5E35B1", "text": "#311B92", "bold": False, "legend": "网关/接入"},
    "queue":    {"fill": "#ECEFF1", "stroke": "#6B7280", "text": "#37474F", "bold": False, "legend": "消息队列"},
}

EDGE_SEM = {
    "changed":       {"stroke": "#E65100", "width": 2.4, "dash": None,  "legend": "改动链路"},
    "sync":          {"stroke": "#37474F", "width": 2.0, "dash": None,  "legend": "同步调用"},
    "async":         {"stroke": "#6B7280", "width": 2.0, "dash": "6,4", "legend": "异步/MQ"},
    "error":         {"stroke": "#C62828", "width": 2.0, "dash": None,  "legend": "异常路径"},
    "changed_async": {"stroke": "#E65100", "width": 2.0, "dash": "6,4", "legend": "改动·异步"},
}

# Delta 对比专用(diff 语言,与语义色隔离;git 惯例 + 冗余徽章)
DIFF_SEM = {
    "added":    {"fill": "#E8F5E9", "stroke": "#2E7D32", "text": "#1B5E20", "legend": "新增",  "badge": "新增"},
    "removed":  {"fill": "#F5F5F5", "stroke": "#B0BEC5", "text": "#78909C", "legend": "删除",  "badge": "删除", "dash": "6,4"},
    "changed":  {"fill": "#FFF3E0", "stroke": "#EF6C00", "text": "#BF360C", "legend": "变更",  "badge": "变更"},
    "moved":    {"fill": "#F3E5F5", "stroke": "#8E24AA", "text": "#4A148C", "legend": "移动",  "badge": "移动"},
    "same":     {"fill": "#FAFAFA", "stroke": "#CFD8DC", "text": "#90A4AE", "legend": "未变更", "badge": None},
}

PRESETS = {
    # default:与 v1.x 视觉一致(白底文档场景)
    "default": {"bg": "#FFFFFF", "page_head": "#ECEFF1", "text": "#263238", "muted": "#607D8B"},
    # review:评审稿(印刷对比更强)
    "review": {"bg": "#FFFFFF", "page_head": "#CFD8DC", "text": "#1A2327", "muted": "#455A64"},
}


def css_vars(preset: str = "default") -> str:
    p = PRESETS.get(preset, PRESETS["default"])
    parts = [f"--{k}:{v};" for k, v in sorted(p.items())]
    for name, sem in sorted(NODE_SEM.items()):
        parts.append(f"--node-{name}-fill:{sem['fill']};--node-{name}-stroke:{sem['stroke']};")
    return "".join(parts)
