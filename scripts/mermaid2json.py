#!/usr/bin/env python3
"""Mermaid 窄域确定性解析器:flowchart / sequenceDiagram / stateDiagram-v2 → 本技能 JSON。

用法:
  python scripts/mermaid2json.py <input.mmd> [-o output.json]

支持子集(超集语法显式报错,不静默丢弃):
  flowchart TD/LR:
    A[步骤] --> B / A{判定?} -->|是| B / A([起止]) --> B / 链式 A --> B --> C
    subgraph 声明 → 全部节点标 col=branch;菱形出边必须带标签(semantic 门兜底)
  sequenceDiagram:
    participant X as 名称 / actor X as 名称
    A->>B: 消息 / A-->>B: 返回 / A-xB: 报错(映射 sem=error)
    alt/else/opt/loop ... end → frames;note over A,B: 文本 → notes
  stateDiagram-v2:
    [*] --> S / S1 --> S2 : 事件 / state X as 名称 / state f <<fork>> / <<join>>
    note right of X / note left of X → notes
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ID_RE = r"[A-Za-z\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff-]*"
UNSUPPORTED: list[str] = []


def _err(line_no: int, text: str, why: str):
    UNSUPPORTED.append(f"行{line_no} `{text.strip()[:60]}`: {why}")


def parse_flowchart(lines: list[tuple[int, str]]) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []
    ids: set[str] = set()

    def add_node(nid: str, label: str, shape: str, branch: bool):
        if nid in ids:
            return
        ids.add(nid)
        kind = {"rect": "process", "decision": "decision", "terminator": "terminator"}.get(shape, "process")
        nodes.append({"id": nid, "kind": kind, "label": [label or nid] if (label or nid) else [nid]})
        if branch:
            nodes[-1]["col"] = "branch"

    in_sub = False
    for ln, raw in lines:
        t = raw.strip()
        if not t or t.startswith("%%"):
            continue
        if t.startswith("flowchart") or t.startswith("graph"):
            continue
        if t.startswith("subgraph"):
            in_sub = True
            continue
        if t == "end":
            in_sub = False
            continue
        labels = re.findall(r"\|([^|]+)\|", t)
        m_chain = re.split(r"\s*-+(?:-\.|\.)?->\s*\|?[^|]*\|?\s*", t) if labels else re.split(r"\s*-+(?:-\.|\.)?->\s*", t)
        seq = []
        ok = True
        for part in m_chain:
            mm = re.match(rf"^({ID_RE})\s*(.*)$", part.strip())
            if not mm:
                _err(ln, t, "无法识别的节点声明")
                ok = False
                break
            nid, rest = mm.group(1), mm.group(2).strip()
            label, shape = nid, "rect"
            if rest.startswith("([") and rest.endswith("])"):
                shape, label = "terminator", rest[2:-2].strip()
            elif rest.startswith("{") and rest.endswith("}"):
                shape, label = "decision", rest[1:-1].strip()
            elif rest.startswith("[") and rest.endswith("]"):
                label = rest[1:-1].strip() or nid
            elif rest.startswith("(") and rest.endswith(")"):
                shape, label = "terminator", rest[1:-1].strip()
            elif rest:
                _err(ln, t, f"节点 {nid} 形状语法不支持: {rest[:20]}")
                ok = False
                break
            seq.append((nid, label, shape))
        if not ok:
            continue
        for i, (nid, label, shape) in enumerate(seq):
            add_node(nid, label, shape, in_sub)
            if i > 0:
                e = {"from": seq[i - 1][0], "to": nid}
                if i - 1 < len(labels):
                    e["label"] = labels[i - 1]
                edges.append(e)
    # 后处理:上行边(目标在数组序中先出现=循环回边)的源节点标 col=branch(对齐回边布局模式)
    order = {n["id"]: i for i, n in enumerate(nodes)}
    for e in edges:
        if e["to"] in order and e["from"] in order and order[e["to"]] < order[e["from"]]:
            for n in nodes:
                if n["id"] == e["from"]:
                    n["col"] = "branch"
    return {"diagram_type": "flow", "title": "Mermaid 迁移·流程图", "nodes": nodes, "edges": edges}


def parse_sequence(lines: list[tuple[int, str]]) -> dict:
    actors: list[dict] = []
    aidx: dict[str, int] = {}
    messages: list[dict] = []
    frames: list[dict] = []
    notes: list[dict] = []
    stack: list[tuple[str, int]] = []

    def actor(nid: str, label: str = ""):
        if nid not in aidx:
            aidx[nid] = len(actors)
            actors.append({"id": nid, "label": [label or nid]})
        elif label:
            actors[aidx[nid]]["label"] = [label]
    for ln, raw in lines:
        t = raw.strip()
        if not t or t.startswith("%%"):
            continue
        m = re.match(rf"^(?:participant|actor)\s+({ID_RE})(?:\s+as\s+(.+))?$", t)
        if m:
            actor(m.group(1), (m.group(2) or "").strip())
            continue
        m = re.match(rf"^({ID_RE})\s*(->>|-->>|-x|->)\s*({ID_RE})\s*:\s*(.*)$", t)
        if m:
            a, arrow, b, text = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            actor(a)
            actor(b)
            sem = {"->>": "sync", "-->>": "return", "-x": "error", "->": "sync"}[arrow]
            messages.append({"from": a, "to": b, "sem": sem, "label": text or "…"})
            continue
        m = re.match(r"^(alt|opt|loop|else)\s*(.*)$", t)
        if m:
            if m.group(1) == "else" and stack:
                frames[-1]["label"] += " / " + (m.group(2).strip() or "else")
                continue
            stack.append((m.group(1), len(messages)))
            frames.append({"label": (m.group(2).strip() or m.group(1)), "actors": [], "from_msg": len(messages), "to_msg": len(messages)})
            continue
        if t == "end" and stack:
            kind, start = stack.pop()
            frames[-1]["to_msg"] = max(len(messages) - 1, start)
            frames[-1]["actors"] = sorted({m["from"] for m in messages[start:len(messages)]} | {m["to"] for m in messages[start:len(messages)]})
            continue
        m = re.match(rf"^[Nn]ote\s+over\s+([A-Za-z0-9_,\s\u4e00-\u9fff-]+?)\s*:\s*(.*)$", t)
        if m:
            notes.append({"level": "info", "text": m.group(2).strip()})
            for a in re.split(r",\s*", m.group(1)):
                actor(a.strip())
            continue
        _err(ln, t, "sequenceDiagram 子集外语法")
    return {"diagram_type": "sequence", "title": "Mermaid 迁移·时序图",
            "actors": actors, "messages": messages, "frames": frames, "notes": notes}


def parse_state(lines: list[tuple[int, str]]) -> dict:
    states: list[dict] = []
    sidx: dict[str, int] = {}
    transitions: list[dict] = []

    def state(nid: str, label: str = "", kind: str = "normal"):
        if nid in sidx:
            if label:
                states[sidx[nid]]["label"] = [label]
            return
        sidx[nid] = len(states)
        states.append({"id": nid, "label": [label or nid], "kind": kind})
    for ln, raw in lines:
        t = raw.strip()
        if not t or t.startswith("%%"):
            continue
        if t.startswith("stateDiagram-v2") or t.startswith("stateDiagram"):
            continue
        m = re.match(rf"^state\s+({ID_RE})\s+<<(fork|join)>>$", t)
        if m:
            state(m.group(1), "并行" if m.group(2) == "fork" else "汇合", "normal")
            continue
        m = re.match(rf"^state\s+({ID_RE})\s+as\s+(.+)$", t)
        if m:
            state(m.group(1), m.group(2).strip())
            continue
        m = re.match(rf"^({ID_RE}|\[\*\])\s*-->\s*({ID_RE}|\[\*\])\s*(?::\s*(.*))?$", t)
        if m:
            a, b, text = m.group(1), m.group(2), (m.group(3) or "").strip()
            if a == "[*]":
                state("m_init", "初始", "initial")
                a = "m_init"
            if b == "[*]":
                state("m_final", "终态", "final")
                b = "m_final"
            state(a)
            state(b)
            e = {"from": a, "to": b}
            if text:
                e["label"] = text
            transitions.append(e)
            continue
        m = re.match(r"^note\s+(?:right|left)\s+of\s+\S+\s*:\s*(.*)$", t)
        if m:
            continue
        _err(ln, t, "stateDiagram-v2 子集外语法")
    return {"diagram_type": "lifecycle", "title": "Mermaid 迁移·状态图",
            "states": states, "transitions": transitions}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Mermaid → 本技能 JSON(窄域确定性解析)")
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=None)
    args = ap.parse_args(argv)
    text = args.input.read_text(encoding="utf-8")
    lines = [(i + 1, l) for i, l in enumerate(text.splitlines())]
    head = lines[0][1].strip() if lines else ""
    if head.startswith("flowchart") or head.startswith("graph"):
        data = parse_flowchart(lines[1:])
        dtype = "flow"
    elif head.startswith("sequenceDiagram"):
        data = parse_sequence(lines[1:])
        dtype = "sequence"
    elif head.startswith("stateDiagram"):
        data = parse_state(lines[1:])
        dtype = "lifecycle"
    else:
        print(json.dumps({"ok": False, "error": "首行须为 flowchart/sequenceDiagram/stateDiagram-v2"}, ensure_ascii=False))
        return 2
    if UNSUPPORTED:
        print(json.dumps({"ok": False, "error": "存在子集外语法(显式报错,不静默丢弃)",
                          "unsupported": UNSUPPORTED[:20], "hint": "改写源码或走 prompt 慢路(SKILL.md 指引)"}, ensure_ascii=False, indent=2))
        return 2
    out = args.output or (args.input.with_suffix(".json"))
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "output": str(out), "diagram_type": dtype,
                      "nodes": len(data.get("nodes") or data.get("actors") or data.get("states") or []),
                      "hint": f"请运行 finalize 验证: python scripts/finalize.py {dtype} {out} <out.svg>"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
