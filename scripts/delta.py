#!/usr/bin/env python3
"""delta:两版 diagram.json 对比 → 五类变更 + 统一画布对比 SVG + 机器回执。

用法:
  python scripts/delta.py <v1.json> <v2.json> <out.svg> [--json]

分类学(继承 Archify 五类,零坐标语义化):
  added    v2 新增节点
  removed  v1 独有节点(统一画布底部幽灵带呈现,git 红灰虚线)
  changed  同 id 内容变化(label/sem/type 等)
  moved    同 id 同内容但位置语义变化(泳道 lane/phase/row、flow col、lifecycle 层、
           architecture layer、dataflow stage、sequence actor 序)
  rerouted 边级:新增边/删除边/边内容变化(合计报告)

呈现(方案甲,git 惯例 + 汉字徽章冗余编码 + 未变灰化):
  v2 布局为基(v2 渲染器 --layout-dump);removed 节点入底部「旧版已删除」幽灵带。
回执:<out>.delta-receipt.json(五类计数 + 逐项明细 + 两版语义 hash)。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import receipt as rlib  # noqa: E402
from text_metrics import text_width  # noqa: E402
from theme import DIFF_SEM  # noqa: E402

RENDERERS = {
    "swimlane": "renderer.py",
    "sequence": "seq_renderer.py",
    "flow": "flow_renderer.py",
    "lifecycle": "lifecycle_renderer.py",
    "architecture": "architecture_renderer.py",
    "dataflow": "dataflow_renderer.py",
}
NODE_KEYS = {"swimlane": "nodes", "sequence": "actors", "flow": "nodes",
             "lifecycle": "states", "architecture": "components", "dataflow": "nodes"}
EDGE_KEYS = {"swimlane": ("edges", "from", "to"), "sequence": ("messages", "from", "to"),
             "flow": ("edges", "from", "to"), "lifecycle": ("transitions", "from", "to"),
             "architecture": ("connections", "from", "to"), "dataflow": ("edges", "from", "to")}
POS_FIELDS = {
    "swimlane": ("lane", "phase", "row"),
    "sequence": ("__order__",),
    "flow": ("col", "__order__"),
    "lifecycle": ("__order__",),
    "architecture": ("layer",),
    "dataflow": ("stage", "__order__"),
}
FONT = "Microsoft YaHei, PingFang SC, sans-serif"


def node_sem(data: dict, dtype: str) -> dict:
    key = NODE_KEYS[dtype]
    return {n["id"]: n for n in data.get(key, [])}


def pos_sig(n: dict, idx: int, dtype: str) -> tuple:
    sig = [idx] if "__order__" in POS_FIELDS[dtype] else []
    for f in POS_FIELDS[dtype]:
        if f != "__order__":
            sig.append(n.get(f))
    return tuple(sig)


def content_sig(n: dict) -> str:
    return rlib.obj_hash({k: v for k, v in n.items() if k not in ("x", "y", "w", "h")})


def diff(v1: dict, v2: dict, dtype: str) -> dict:
    n1, n2 = node_sem(v1, dtype), node_sem(v2, dtype)
    idx1 = {nid: i for i, nid in enumerate(n1)}
    idx2 = {nid: i for i, nid in enumerate(n2)}
    added = sorted(set(n2) - set(n1))
    removed = sorted(set(n1) - set(n2))
    changed, moved = [], []
    for nid in sorted(set(n1) & set(n2)):
        if content_sig(n1[nid]) != content_sig(n2[nid]):
            changed.append(nid)
        elif pos_sig(n1[nid], idx1[nid], dtype) != pos_sig(n2[nid], idx2[nid], dtype):
            moved.append(nid)
    ek, fk, tk = EDGE_KEYS[dtype]

    def esig(data):
        out = {}
        for e in data.get(ek, []):
            out[(e[fk], e[tk])] = rlib.obj_hash(e)
        return out
    e1, e2 = esig(v1), esig(v2)
    edges_added = sorted(f"{a}->{b}" for (a, b) in set(e2) - set(e1))
    edges_removed = sorted(f"{a}->{b}" for (a, b) in set(e1) - set(e2))
    edges_changed = sorted(f"{a}->{b}" for k in set(e1) & set(e2) if e1[k] != e2[k])
    return {"added": added, "removed": removed, "changed": changed, "moved": moved,
            "edges_added": edges_added, "edges_removed": edges_removed, "edges_changed": edges_changed}


def render_v2_layout(v2: dict, dtype: str):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "v2.json"
        svg = Path(td) / "v2.svg"
        dump = Path(td) / "layout.json"
        src.write_text(json.dumps(v2, ensure_ascii=False), encoding="utf-8")
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / RENDERERS[dtype]),
                            str(src), str(svg), "--layout-dump", str(dump)],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            return None, (p.stdout or "") + (p.stderr or "")
        layout = json.loads(dump.read_text(encoding="utf-8"))
        if dtype == "sequence":
            layout = layout.get("actors", {})
        return layout, ""


def draw(v1: dict, v2: dict, dtype: str, d: dict, layout: dict) -> str:
    n2 = node_sem(v2, dtype)
    n1 = node_sem(v1, dtype)
    boxes = {nid: box for nid, box in layout.items() if isinstance(box, dict) and "x" in box}
    if not boxes:
        W, H = 1200, 400
    else:
        W = int(max(b["x"] + b["w"] for b in boxes.values())) + 60
        H = int(max(b["y"] + b["h"] for b in boxes.values())) + 60
    ghost = [nid for nid in d["removed"]]
    ghost_h = 0
    if ghost:
        ghost_h = 120
    legend_h = 60
    H += ghost_h + legend_h + 80
    W = max(W, 1200)
    L: list[str] = []
    add = L.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
    add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="56" fill="#ECEFF1"/>')
    add(f'<text data-graph-role="decoration" x="24" y="36" font-size="24" font-weight="bold" fill="#263238">对比:{v2.get("title", "")}(v1 → v2,v2 布局为基)</text>')
    cls = {}
    for nid in d["added"]:
        cls[nid] = "added"
    for nid in d["changed"]:
        cls[nid] = "changed"
    for nid in d["moved"]:
        cls[nid] = "moved"
    for nid, b in sorted(boxes.items()):
        k = cls.get(nid, "same")
        st = DIFF_SEM[k]
        label = n2[nid].get("label", [nid])
        if isinstance(label, str):
            label = [label]
        dash = f' stroke-dasharray="{st["dash"]}"' if st.get("dash") else ""
        sw = 2.5 if k == "changed" else 2
        add(f'<rect data-graph-role="node" x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="10" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="{sw}"{dash}/>')
        if k == "changed":
            add(f'<rect x="{b["x"] - 4}" y="{b["y"] - 4}" width="{b["w"] + 8}" height="{b["h"] + 8}" rx="13" fill="none" stroke="{st["stroke"]}" stroke-width="1.6"/>')
        ty = b["y"] + 14
        for t in label[:3]:
            add(f'<text x="{int(b["x"] + b["w"] / 2)}" y="{int(ty + 10)}" font-size="15" text-anchor="middle" fill="{st["text"]}">{t}</text>')
            ty += 22
        if st["badge"]:
            bw = text_width(st["badge"], 13) + 14
            add(f'<rect x="{b["x"]}" y="{b["y"] - 14}" width="{int(bw)}" height="20" rx="6" fill="{st["stroke"]}"/>')
            add(f'<text x="{int(b["x"] + bw / 2)}" y="{b["y"]}" font-size="13" font-weight="bold" text-anchor="middle" fill="#FFFFFF">{st["badge"]}</text>')
    if ghost:
        gy = H - ghost_h - legend_h - 20
        add(f'<text data-graph-role="decoration" x="24" y="{gy - 10}" font-size="16" font-weight="bold" fill="#78909C">旧版已删除(幽灵带)</text>')
        gx = 24
        for nid in ghost:
            label = n1[nid].get("label", [nid])
            if isinstance(label, str):
                label = [label]
            w = int(max(text_width(t, 15) for t in label) + 28)
            h = len(label) * 22 + 24
            st = DIFF_SEM["removed"]
            add(f'<rect data-graph-role="node" x="{gx}" y="{gy}" width="{w}" height="{h}" rx="10" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2" stroke-dasharray="6,4"/>')
            for i, t in enumerate(label):
                add(f'<text x="{int(gx + w / 2)}" y="{gy + 20 + i * 22}" font-size="15" text-anchor="middle" fill="{st["text"]}">{t}</text>')
            bw = text_width("删除", 13) + 14
            add(f'<rect x="{gx}" y="{gy - 14}" width="{int(bw)}" height="20" rx="6" fill="{st["stroke"]}"/>')
            add(f'<text x="{int(gx + bw / 2)}" y="{gy}" font-size="13" font-weight="bold" text-anchor="middle" fill="#FFFFFF">删除</text>')
            gx += w + 28
    ly = H - 28
    add(f'<line data-graph-role="decoration" x1="16" y1="{ly - 18}" x2="{W - 16}" y2="{ly - 18}" stroke="#CFD8DC" stroke-width="1"/>')
    lx = 24
    for k in ("added", "changed", "moved", "removed", "same"):
        st = DIFF_SEM[k]
        dash = f' stroke-dasharray="{st["dash"]}"' if st.get("dash") else ""
        add(f'<rect x="{lx}" y="{ly - 12}" width="20" height="16" rx="4" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.5"{dash}/>')
        add(f'<text x="{lx + 28}" y="{ly}" font-size="13" fill="#546E7A">{st["legend"]}</text>')
        lx += 28 + text_width(st["legend"], 13) + 34
    add("</svg>")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="两版图对比(五类变更+统一画布)")
    ap.add_argument("v1", type=Path)
    ap.add_argument("v2", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        v1 = json.loads(args.v1.read_text(encoding="utf-8"))
        v2 = json.loads(args.v2.read_text(encoding="utf-8"))
    except Exception as ex:
        print(json.dumps({"ok": False, "error": f"JSON 解析失败: {ex}"}, ensure_ascii=False))
        return 2
    t1, t2 = v1.get("diagram_type"), v2.get("diagram_type")
    if t1 != t2 or t1 not in RENDERERS:
        print(json.dumps({"ok": False, "error": f"图型不符或未知: v1={t1!r} v2={t2!r}"}, ensure_ascii=False))
        return 2
    d = diff(v1, v2, t1)
    layout, err = render_v2_layout(v2, t1)
    if layout is None:
        print(json.dumps({"ok": False, "error": f"v2 渲染失败(对比需 v2 可渲染): {err[-300:]}"}, ensure_ascii=False))
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(draw(v1, v2, t1, d, layout), encoding="utf-8")
    rec = {
        "ok": True,
        "diagram_type": t1,
        "v1_sem_hash": rlib.sem_hash(v1),
        "v2_sem_hash": rlib.sem_hash(v2),
        "summary": {k: len(v) for k, v in d.items()},
        "detail": d,
        "artifact": str(args.output),
        "artifact_hash": rlib.file_hash(args.output),
    }
    rp = args.output.with_suffix(".delta-receipt.json")
    rp.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        s = rec["summary"]
        print(f"delta v1→v2: 新增 {s['added']} / 删除 {s['removed']} / 变更 {s['changed']} / 移动 {s['moved']} / 边增 {s['edges_added']} / 边删 {s['edges_removed']} / 边变 {s['edges_changed']}")
        print(f"SVG: {args.output}  回执: {rp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
