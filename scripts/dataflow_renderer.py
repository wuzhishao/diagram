#!/usr/bin/env python3
"""dataflow 数据流图渲染器(零坐标;阶段=纵向带,源→转换→存储→消费单调左→右)。

- stages[] 声明=纵向阶段带(左→右,序=声明序;带标签置顶)
- 节点带内竖排居中;带内定序按输入序(血缘图顺序=声明叙事)
- 边:水平优先——右出→列间隙走廊→左进;目标整行在源上方时改走 L 形、从目标底部进;同源多出边沿右边等分出(按目标 y 序),
  同目标多入边沿左边等分进(按源 y 序),防共 stem/扇出交叉
- 连线标签按共享的候选顺序放置(不压节点、不压线、不压别的标签);相邻阶段带为跨阶段标签让位
- 复杂度预算:≤6 阶段、≤18 节点
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.geometry import path_hits_rect, rounded_path  # noqa: E402
from lib.geometry_contract import GContainer, GEdge, GNode, GeometryModel, Shape, repair_all, svg_attr  # noqa: E402
from lib.label_placement import label_attrs, label_field  # noqa: E402
from lib.text_metrics import text_width, wrap_subtitle  # noqa: E402
from lib.theme import EDGE_SEM, NODE_SEM  # noqa: E402

CFG = {
    "W_max": 1680, "title_h": 60, "top": 128,
    "stage_gap": 64, "node_gap": 48, "line_h": 24, "pad_v": 32, "pad_h": 28,
    "font_title": 26, "font_sub": 14, "font_body": 16, "font_label": 14,
}
FONT = "Microsoft YaHei, PingFang SC, sans-serif"


class DataflowRenderer:
    def __init__(self, d: dict):
        self.d = d
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.nodes: dict[str, dict] = {}
        self._sub_lines = wrap_subtitle(d.get("subtitle", ""), 1600, CFG["font_sub"]) if d.get("subtitle") else []

    def validate(self):
        nodes = self.d["nodes"]
        edges = self.d.get("edges", [])
        stages = self.d["stages"]
        if len(stages) > 6:
            self.errors.append(f"budget: 阶段数 {len(stages)} 超过上限 6")
        if len(nodes) > 18:
            self.errors.append(f"budget: 节点数 {len(nodes)} 超过上限 18(拆总览+详情)")
        ids = [n["id"] for n in nodes]
        if len(ids) != len(set(ids)):
            self.errors.append("duplicate: 节点 id 重复")
        idset = set(ids)
        stage_ids = {s["id"] for s in stages}
        for n in nodes:
            if n.get("stage") not in stage_ids:
                self.errors.append(f"dangling: 节点 {n['id']} 引用不存在阶段 {n.get('stage')!r}")
        for e in edges:
            for k in ("from", "to"):
                if e[k] not in idset:
                    self.errors.append(f"dangling: 边 {e['from']}->{e['to']} 引用不存在节点 {e[k]}")
        # 逆向边检查(数据流向应单调右行;同阶段边告警)
        pos = {}
        for n in nodes:
            pos[n["id"]] = [i for i, s in enumerate(stages) if s["id"] == n.get("stage")][0]
        for e in edges:
            if e["from"] in pos and e["to"] in pos and pos[e["to"]] < pos[e["from"]]:
                self.errors.append(f"semantic: 边 {e['from']}->{e['to']} 逆向(数据流必须单调左→右;回流语义请重构阶段或改用 lifecycle)")

    def layout(self):
        nodes, edges, stages = self.d["nodes"], self.d.get("edges", []), self.d["stages"]
        for n in nodes:
            n.setdefault("sem", "existing")
            n["w"] = int(min(420, max(max(text_width(t, CFG["font_body"]) for t in n["label"]) + CFG["pad_h"], 150)))
            n["h"] = len(n["label"]) * CFG["line_h"] + CFG["pad_v"]
            self.nodes[n["id"]] = n
        # 阶段带宽
        col_w = []
        for s in stages:
            col_nodes = [n for n in nodes if n.get("stage") == s["id"]]
            col_w.append(max([n["w"] for n in col_nodes] + [180]) + 48)
        gap_w = [max(CFG["stage_gap"], self._label_gap(si)) for si in range(len(stages) - 1)]   # 为跨阶段标签让位
        total_w = sum(col_w) + sum(gap_w)
        W = max(1200, min(CFG["W_max"], total_w + 48))
        scale = (W - 48) / total_w if total_w > W - 48 else 1.0
        x = 24
        self.stage_bands = []
        for si, s in enumerate(stages):
            cw = int(col_w[si] * scale)
            col_nodes = [n for n in nodes if n.get("stage") == s["id"]]
            ys = CFG["top"] + len(self._sub_lines) * 19
            for n in col_nodes:
                n["x"] = int(x + (cw - n["w"]) / 2)
                n["y"] = int(ys)
                ys += n["h"] + CFG["node_gap"]
            self.stage_bands.append({"id": s["id"], "x": x, "w": cw, "label": s["label"], "bottom": ys - CFG["node_gap"] if col_nodes else CFG["top"] + 60})
            x += cw + (int(gap_w[si] * scale) if si < len(gap_w) else 0)   # 最后一个阶段之后没有间隙
        self.W = W
        self.H = int(max(b["bottom"] for b in self.stage_bands) + 130)

        # 边:右出→列间隙走廊→左进;锚点按目标/源 y 序分布
        gap_x = {}
        for si in range(len(stages) - 1):
            gx = self.stage_bands[si]["x"] + self.stage_bands[si]["w"] + int(gap_w[si] * scale) / 2
            gap_x[si] = int(gx)
        gap_n: dict = {}
        src_groups: dict = defaultdict(list)
        tgt_groups: dict = defaultdict(list)
        for i, e in enumerate(edges):
            src_groups[e["from"]].append((i, self.nodes[e["to"]]["y"] + self.nodes[e["to"]]["h"] / 2))
            tgt_groups[e["to"]].append((i, self.nodes[e["from"]]["y"] + self.nodes[e["from"]]["h"] / 2))
        src_frac, tgt_frac = {}, {}
        for nid, lst in src_groups.items():
            for rank, (i, _) in enumerate(sorted(lst, key=lambda t: (t[1], t[0]))):
                src_frac[i] = (rank + 1) / (len(lst) + 1)
        for nid, lst in tgt_groups.items():
            for rank, (i, _) in enumerate(sorted(lst, key=lambda t: (t[1], t[0]))):
                tgt_frac[i] = (rank + 1) / (len(lst) + 1)
        # 间隙偏移按 sy 升序分配(上行边靠左通道、下行边靠右,消除相邻间隙 X 交叉)
        gap_edges: dict = defaultdict(list)
        for i, e in enumerate(edges):
            s, t = self.nodes[e["from"]], self.nodes[e["to"]]
            sstage = next((k for k, s2 in enumerate(stages) if s2["id"] == s.get("stage")), -1)
            if sstage >= 0 and sstage < len(stages) - 1:
                sy = int(s["y"] + s["h"] * src_frac.get(i, 0.5))
                gap_edges[sstage].append((sy, i))
        gap_off: dict = {}
        for sstage, lst in gap_edges.items():
            for off, (_, i) in enumerate(sorted(lst)):
                gap_off[i] = off
        self.routes = {}
        for i, e in enumerate(edges):
            s, t = self.nodes[e["from"]], self.nodes[e["to"]]
            sy = int(s["y"] + s["h"] * src_frac.get(i, 0.5))
            ty = int(t["y"] + t["h"] * tgt_frac.get(i, 0.5))
            si = next(k for k, s2 in enumerate(stages) if s2["id"] == s.get("stage"))
            ti = next(k for k, s2 in enumerate(stages) if s2["id"] == t.get("stage"))
            if si == ti:
                # 同阶段:列内垂直直连(下向顶进/上向底进)
                scx = int(s["x"] + s["w"] / 2)
                tcx = int(t["x"] + t["w"] / 2)
                if t["y"] > s["y"]:
                    self.routes[str(i)] = [(scx, s["y"] + s["h"] + 1), (tcx, t["y"] - 1)]
                else:
                    self.routes[str(i)] = [(scx, s["y"] - 1), (tcx, t["y"] + t["h"] + 1)]
            elif abs(sy - ty) < 6 and t["x"] > s["x"]:
                self.routes[str(i)] = [(int(s["x"] + s["w"]) + 1, sy), (int(t["x"]) - 1, ty)]
            else:
                gx = gap_x.get(si, int((s["x"] + s["w"] + t["x"]) / 2)) + gap_off.get(i, 0) * 22
                self.routes[str(i)] = self._enter_from_bottom(s, t, sy) or [
                    (int(s["x"] + s["w"]) + 1, sy), (gx, sy), (gx, ty), (int(t["x"]) - 1, ty)]
        self.repair_routes()  # 几何契约检查 + 自动修复;修不好的照常输出,由 finalize 拒绝交付
        for n in nodes:
            for t in n["label"]:
                if text_width(t, CFG["font_body"]) > n["w"] - CFG["pad_h"] * 0.75:
                    self.errors.append(f"text-fit: 节点{n['id']} 文字超宽: {t}")

    def _stage_of(self, nid: str) -> int:
        return next(k for k, s in enumerate(self.d["stages"]) if s["id"] == self.nodes[nid].get("stage"))

    def _label_gap(self, si: int) -> int:
        """第 si 个阶段与下一个阶段之间,带标签的跨阶段连线需要的间隙(标签宽度 + 12);没有返回 0。"""
        widths = [text_width(e["label"], CFG["font_label"]) + 12 for e in self.d.get("edges", [])
                  if e.get("label") and self._stage_of(e["from"]) == si and self._stage_of(e["to"]) == si + 1]
        return int(math.ceil(max(widths))) if widths else 0

    def _enter_from_bottom(self, s, t, sy):
        """目标整行在源上方的跨阶段连线:源右侧出 → 沿源中线右行到目标正下方 → 向上从目标底边进入。

        L 形穿过任何其他节点时返回 None(退回列间隙走廊走法)。
        """
        if t["y"] + t["h"] > s["y"] or t["x"] <= s["x"] + s["w"]:
            return None
        tcx = int(t["x"] + t["w"] / 2)
        pts = [(int(s["x"] + s["w"]) + 1, sy), (tcx, sy), (tcx, int(t["y"] + t["h"]) + 1)]
        for o in self.nodes.values():
            if o["id"] not in (s["id"], t["id"]) and path_hits_rect(pts, (o["x"] - 1, o["y"] - 1, o["w"] + 2, o["h"] + 2)):
                return None
        return pts

    def geometry_model(self):
        """把布局与路由装进几何模型(契约检查与自动修复用)。连线 id = routes 的键(定义序号)。"""
        model = GeometryModel("dataflow", canvas=(self.W, self.H))
        for n in self.d["nodes"]:
            model.add_node(GNode(n["id"], Shape.rect(n["x"], n["y"], n["w"], n["h"])))
        for band in self.stage_bands:  # 阶段带 = 容器(与渲染同公式)
            model.add_container(GContainer(band["id"], (band["x"], CFG["top"] + len(self._sub_lines) * 19 - 40,
                                                        band["w"], band["bottom"] - CFG["top"] + 76)))
        for i, e in enumerate(self.d.get("edges", [])):
            if self.routes.get(str(i)):
                model.add_edge(GEdge(f"e{i}", e["from"], e["to"], list(self.routes[str(i)])))   # 连线 id 与 SVG 的 data-edge-id 一致
        return model

    def repair_routes(self):
        """几何契约检查 + 自动修复(每条连线最多 2 次,只动连线);修不好的照常输出,由 finalize 拒绝交付。"""
        model = self.geometry_model()
        self.repair_log = repair_all(model)
        for gedge in model.edges:
            self.routes[gedge.id[1:]] = gedge.pts   # 模型里的连线 id 是 e + 定义序号;routes 以定义序号为键

    def render(self) -> str:
        d = self.d
        W, H = self.W, self.H
        L: list[str] = []
        add = L.append
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        used_e = {e.get("sem", "sync") for e in d.get("edges", [])}
        add("<defs>")
        for s in sorted(used_e):
            c = EDGE_SEM.get(s, EDGE_SEM["sync"])
            add(f'<marker id="m{s}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{c["stroke"]}"/></marker>')
        add("</defs>")
        add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="56" fill="#ECEFF1"/>')
        add(f'<text data-graph-role="decoration" x="24" y="36" font-size="{CFG["font_title"]}" font-weight="bold" fill="#263238">{d["title"]}</text>')
        sy = 82
        for ln in self._sub_lines:
            add(f'<text data-graph-role="decoration" x="24" y="{sy}" font-size="{CFG["font_sub"]}" fill="#607D8B">{ln}</text>')
            sy += 19
        for band in self.stage_bands:
            add(f'<rect data-graph-role="container" data-container-id="{svg_attr(band["id"])}" x="{band["x"]}" y="{CFG["top"] + len(self._sub_lines) * 19 - 40}" width="{band["w"]}" height="{band["bottom"] - CFG["top"] + 76}" rx="10" fill="#FAFAFA" stroke="#ECEFF1"/>')
            add(f'<text data-graph-role="decoration" x="{int(band["x"] + band["w"] / 2)}" y="{CFG["top"] + len(self._sub_lines) * 19 - 16}" font-size="15" font-weight="bold" fill="#78909C" text-anchor="middle">{band["label"]}</text>')
        field = label_field(self.geometry_model())    # 标签放置场;阶段带是容器,它们的边线要躲
        for i, e in enumerate(d.get("edges", [])):
            pts = self.routes.get(str(i))
            if not pts:
                continue
            sem = EDGE_SEM.get(e.get("sem", "sync"), EDGE_SEM["sync"])
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem.get("dash") else ""
            add(f'<path data-graph-role="edge" data-edge-id="e{i}" data-source="{svg_attr(e["from"])}" data-target="{svg_attr(e["to"])}" d="{rounded_path(pts)}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{e.get("sem", "sync")})"/>')
            if e.get("label"):
                placed = field.place(f"e{i}", pts, e["label"], CFG["font_label"])
                if placed is not None:
                    add(f'<text{label_attrs(placed, f"e{i}")} x="{placed.x}" y="{placed.y}" font-size="{CFG["font_label"]}" text-anchor="{placed.anchor}" fill="#37474F">{e["label"]}</text>')
        self.errors.extend(field.collision_errors())
        for n in d["nodes"]:
            st = NODE_SEM.get(n.get("sem", "existing"), NODE_SEM["existing"])
            cx = n["x"] + n["w"] / 2
            add(f'<rect data-graph-role="node" data-node-id="{svg_attr(n["id"])}" data-shape="rect" x="{n["x"]}" y="{n["y"]}" width="{n["w"]}" height="{n["h"]}" rx="10" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2"/>')
            for i, t in enumerate(n["label"]):
                add(f'<text x="{int(cx)}" y="{int(n["y"] + CFG["pad_v"] / 2 + (i + 0.75) * CFG["line_h"])}" font-size="{CFG["font_body"]}" text-anchor="middle"{" font-weight=\"bold\"" if st["bold"] else ""} fill="{st["text"]}">{t}</text>')
        add("</svg>")
        return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="dataflow 数据流图渲染器")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--layout-dump", default=None)
    args = ap.parse_args()
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")
    try:
        d = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except Exception as ex:
        sys.stderr.write(f"错误: {ex}\n修复: 检查 JSON 语法/路径\n")
        sys.exit(2)
    r = DataflowRenderer(d)
    r.validate()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        sys.exit(1)
    r.layout()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        sys.exit(1)
    svg = r.render()
    if r.errors:  # render 阶段(标签放置)追加的错误同样拦截
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        sys.exit(1)
    Path(args.output).write_text(svg, encoding="utf-8")
    if args.layout_dump:
        dump = {n["id"]: {"x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"]} for n in d["nodes"]}
        dump["_repair"] = r.repair_log  # 修复记录随布局导出传给 finalize(它不是布局坐标)
        Path(args.layout_dump).write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK {args.output}  canvas={r.W}x{r.H}  stages={len(d['stages'])} nodes={len(d['nodes'])} edges={len(d.get('edges', []))}")
    for w in r.warnings:
        print(f" ! warn: {w}")


if __name__ == "__main__":
    main()
