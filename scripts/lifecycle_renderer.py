#!/usr/bin/env python3
"""lifecycle/状态图渲染器(零坐标;状态语义 + UML 语法;确定性)。

形状承 kind:initial=实心圆 / final=双圆圈 / wait=虚线圆角矩形 / retry=⟲徽章矩形 /
normal=圆角矩形;error 由 sem 承色。
布局:最长路径分层(回边不参与分层)→ 层内 candidate_scorer 多候选选优 → 正交路由。
复杂度预算:≤12 状态。
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.candidate_scorer import best as best_order  # noqa: E402
from lib.geometry import path_hits_rect, rounded_path  # noqa: E402
from lib.geometry_contract import GEdge, GNode, GeometryModel, Shape, repair_all, svg_attr  # noqa: E402
from lib.label_placement import label_attrs, label_field  # noqa: E402
from lib.ortho_router import route_all  # noqa: E402
from lib.text_metrics import text_width, wrap_subtitle  # noqa: E402
from lib.theme import EDGE_SEM, NODE_SEM  # noqa: E402

CFG = {
    "W": 1180, "title_h": 64, "sub_h": 30, "top": 96,
    "layer_gap": 84, "node_gap": 72, "line_h": 24, "pad_v": 32, "pad_h": 28,
    "font_title": 26, "font_sub": 14, "font_body": 16, "font_label": 14,
}
FONT = "Microsoft YaHei, PingFang SC, sans-serif"
KIND_SHAPE = {"initial", "final", "normal", "wait", "retry", "error"}
LEGEND = [("initial", "初始(实心圆)"), ("final", "终态(双圆)"), ("wait", "等待(虚线框)"),
          ("retry", "重试(⟲徽章)"), ("normal", "普通状态")]


class LifecycleRenderer:
    def __init__(self, d: dict):
        self.d = d
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.nodes: dict[str, dict] = {}
        self._sub_lines = wrap_subtitle(d.get("subtitle", ""), CFG["W"] - 48, CFG["font_sub"]) if d.get("subtitle") else []

    # ---------- 校验 ----------
    def validate(self):
        states = self.d["states"]
        trans = self.d.get("transitions", [])
        if len(states) > 12:
            self.errors.append(f"budget: 状态数 {len(states)} 超过上限 12(拆总览+详情两张图)")
        ids = [s["id"] for s in states]
        if len(ids) != len(set(ids)):
            self.errors.append("duplicate: 状态 id 重复")
        initials = [s for s in states if s.get("kind") == "initial"]
        if len(initials) == 0:
            self.errors.append("initial: 缺少 kind=initial 的初始状态")
        elif len(initials) > 1:
            self.errors.append("initial: 初始状态超过 1 个(合并或拆图)")
        finals = [s for s in states if s.get("kind") == "final"]
        if not finals:
            self.warnings.append("final: 无终态状态(确认业务是否确无终态)")
        idset = set(ids)
        for t in trans:
            for k in ("from", "to"):
                if t[k] not in idset:
                    self.errors.append(f"dangling: 转移 {t['from']}->{t['to']} 引用不存在的状态 {t[k]}")
            if t.get("kind") not in (None, "back"):
                self.errors.append(f"schema: 转移 kind 仅支持 back,当前 {t.get('kind')!r}")
        # 可达性(warn)
        if initials:
            reach, stack = set(), [initials[0]["id"]]
            fwd = {t["from"] for t in trans}
            while stack:
                cur = stack.pop()
                if cur in reach:
                    continue
                reach.add(cur)
                stack += [t["to"] for t in trans if t["from"] == cur]
            for s in states:
                if s["id"] not in reach:
                    self.warnings.append(f"unreachable: 状态 {s['id']} 从初始状态不可达")

    # ---------- 布局(零坐标) ----------
    def layout(self):
        states = self.d["states"]
        trans = self.d.get("transitions", [])
        for s in states:
            s.setdefault("kind", "normal")
            if "sem" not in s and s["kind"] == "error":
                s["sem"] = "error"
            else:
                s.setdefault("sem", "existing")
        # 尺寸
        for s in states:
            if s["kind"] in ("initial", "final"):
                s["w"], s["h"] = 40, 40
            else:
                s["w"] = int(min(480, max(max(text_width(t, CFG["font_body"]) for t in s["label"]) + CFG["pad_h"], 140)))
                s["h"] = len(s["label"]) * CFG["line_h"] + CFG["pad_v"]
            self.nodes[s["id"]] = s
        # 分层:从 initial BFS 深度(≤12 状态域稳定;回边=指向同层或上层的转移)
        depth = {}
        initials = [s for s in states if s["kind"] == "initial"]
        if initials:
            queue = [initials[0]["id"]]
            depth[initials[0]["id"]] = 0
            while queue:
                cur = queue.pop(0)
                for t in trans:
                    if t["from"] == cur and t["to"] not in depth:
                        depth[t["to"]] = depth[cur] + 1
                        queue.append(t["to"])
        # 悬空(不可达)放最深层
        for s in states:
            depth.setdefault(s["id"], 0)
        layers: list[list[str]] = []
        for s in states:
            li = depth[s["id"]]
            while len(layers) <= li:
                layers.append([])
            layers[li].append(s["id"])
        # 层内多候选选优(输入序 tie-break)
        order = best_order(layers, [(t["from"], t["to"]) for t in trans if t["from"] != t["to"]])
        self.candidates_report = {"chosen": order["name"], "score": order["score"]}
        layers = order["layers"]
        # 回边参与者(源+目标)稳定排到层内最右(右缘通道右出右进;确定性稳定排序)
        back_srcs = set()
        for t in trans:
            if t.get("kind") == "back":
                back_srcs.add(t["from"])
                back_srcs.add(t["to"])
        layers = [sorted(layer, key=lambda n: 1 if n in back_srcs else 0) for layer in layers]
        # 坐标
        cy = CFG["top"] + len(self._sub_lines) * 19
        for li, layer in enumerate(layers):
            hs = [self.nodes[n]["h"] for n in layer]
            row_h = max(hs)
            reserves = [max(CFG["node_gap"], self._self_loop_reserve(n),
                            self._label_gap(layer[k], layer[k + 1]) if k + 1 < len(layer) else 0)
                        for k, n in enumerate(layer)]
            total_w = sum(self.nodes[n]["w"] for n in layer) + sum(reserves[:-1])
            x = (CFG["W"] - total_w) / 2
            for k, n in enumerate(layer):
                nd = self.nodes[n]
                nd["x"] = int(x)
                nd["y"] = int(cy + (row_h - nd["h"]) / 2)
                x += nd["w"] + reserves[k]
            cy += row_h + CFG["layer_gap"]
        self.H = int(cy - CFG["layer_gap"] + 150)
        # 路由
        self.routes = route_all(self.nodes, trans)
        # 自环特殊路由
        for i, t in enumerate(trans):
            if t["from"] == t["to"]:
                s = self.nodes[t["from"]]
                cyv = int(s["y"] + s["h"] / 2)
                self.routes[str(i)] = [(int(s["x"] + s["w"]), cyv), (int(s["x"] + s["w"]) + 26, cyv),
                                       (int(s["x"] + s["w"]) + 26, int(s["y"]) - 16),
                                       (int(s["x"] + s["w"] / 2), int(s["y"]) - 16), (int(s["x"] + s["w"] / 2), int(s["y"]) - 1)]
        self._snap_circle_exit()   # 初始圆点的出边从圆的真实下缘起笔(盒底起笔会悬空 7px)
        self.repair_routes()       # 几何契约检查 + 自动修复;修不好的照常输出,由 finalize 拒绝交付
        # text-fit
        for s in states:
            if s["kind"] in ("initial", "final"):
                continue
            for t in s["label"]:
                if text_width(t, CFG["font_body"]) > s["w"] - CFG["pad_h"] * 0.75:
                    self.errors.append(f"text-fit: 状态{s['id']} 文字超宽: {t}")

    def _snap_circle_exit(self):
        """初始圆点的出边从圆的真实下缘起笔(留 1px):布局盒 40×40 比圆(r=13)大,从盒底起笔会悬空 7px。

        起点不得落进圆的外接矩形(fireworks 按外接矩形判碰撞):出边多于一条时锚点沿底边等分、x 偏离圆心,
        圆弧上的点会落在外接矩形内部——这时改从外接矩形的下缘起笔。
        """
        for i, t in enumerate(self.d.get("transitions", [])):
            s, pts = self.nodes[t["from"]], self.routes.get(str(i))
            if not pts or len(pts) < 2 or s["kind"] != "initial" or pts[0][0] != pts[1][0]:
                continue
            dx = pts[0][0] - (s["x"] + s["w"] / 2)
            cy = s["y"] + s["h"] / 2
            pts[0] = (pts[0][0], max(int(cy + math.sqrt(max(0.0, 169 - dx * dx)) + 1), int(cy + 13)))

    def _label_gap(self, a: str, b: str) -> int:
        """同一层相邻的两个状态之间,带标签的转移需要的间距(标签宽度 + 12);没有这样的转移返回 0。"""
        widths = [text_width(t["label"], CFG["font_label"]) + 12 for t in self.d.get("transitions", [])
                  if t.get("label") and {t["from"], t["to"]} == {a, b}]
        return int(math.ceil(max(widths))) if widths else 0

    def _self_loop_reserve(self, nid: str) -> int:
        """带标签的自环要在节点右侧占的地方:环 26px + 缝 6px + 标签宽度,再加 12px 余量;没有这样的自环返回 0。"""
        widths = [text_width(t["label"], CFG["font_label"]) + 44 for t in self.d.get("transitions", [])
                  if t.get("label") and t["from"] == t["to"] == nid]
        return int(math.ceil(max(widths))) if widths else 0

    def _label_prefer(self, pts, label, is_loop):
        """标签的首选位置 (x, y, anchor):两点竖直转移放在线的右侧、上下居中;自环放在环右侧竖段的右边;其余不设首选。"""
        size = CFG["font_label"]
        line = None
        if len(pts) == 2 and pts[0][0] == pts[1][0]:
            line = (pts[0], pts[1])
        elif is_loop and len(pts) >= 3:
            line = (pts[1], pts[2])
        if line is None or line[0][0] != line[1][0]:
            return None
        return (line[0][0] + 6 + text_width(label, size) / 2, (line[0][1] + line[1][1]) / 2 + (0.86 - 0.25) * size / 2, "middle")

    def geometry_model(self):
        """把布局与路由装进几何模型(契约检查与自动修复用)。连线 id = routes 的键(定义序号)。"""
        model = GeometryModel("lifecycle", canvas=(CFG["W"], self.H + 40))
        for s in self.d["states"]:
            if s["kind"] in ("initial", "final"):
                shape = Shape.circle(s["x"] + s["w"] / 2, s["y"] + s["h"] / 2, 13 if s["kind"] == "initial" else 18)
            else:
                shape = Shape.rect(s["x"], s["y"], s["w"], s["h"])
            model.add_node(GNode(s["id"], shape))
        for i, t in enumerate(self.d.get("transitions", [])):
            if self.routes.get(str(i)):
                model.add_edge(GEdge(f"e{i}", t["from"], t["to"], list(self.routes[str(i)])))   # 连线 id 与 SVG 的 data-edge-id 一致
        return model

    def repair_routes(self):
        """几何契约检查 + 自动修复(每条连线最多 2 次,只动连线);修不好的照常输出,由 finalize 拒绝交付。"""
        model = self.geometry_model()
        self.repair_log = repair_all(model)
        for gedge in model.edges:
            self.routes[gedge.id[1:]] = gedge.pts   # 模型里的连线 id 是 e + 定义序号;routes 以定义序号为键

    def d_raw(self, s):
        return s

    # ---------- 渲染 ----------
    def render(self) -> str:
        d = self.d
        W, H = CFG["W"], self.H + 40
        L: list[str] = []
        add = L.append
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        used_e = {t.get("sem", "sync") for t in d.get("transitions", [])}
        add("<defs>")
        for s in sorted(used_e):
            c = EDGE_SEM.get(s, EDGE_SEM["sync"])
            add(f'<marker id="m{s}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{c["stroke"]}"/></marker>')
        add("</defs>")
        add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="60" fill="#ECEFF1"/>')
        add(f'<text data-graph-role="decoration" x="24" y="38" font-size="{CFG["font_title"]}" font-weight="bold" fill="#263238">{d["title"]}</text>')
        sy = 84
        for ln in self._sub_lines:
            add(f'<text data-graph-role="decoration" x="24" y="{sy}" font-size="{CFG["font_sub"]}" fill="#607D8B">{ln}</text>')
            sy += 19
        # 转移(先线后盒);标签按"首选位置 + 净空核对"放置,不再压在源节点下面
        field = label_field(self.geometry_model())
        for i, t in enumerate(d.get("transitions", [])):
            pts = self.routes.get(str(i))
            if not pts:
                continue
            sem = EDGE_SEM.get(t.get("sem", "sync"), EDGE_SEM["sync"])
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem.get("dash") else ""
            add(f'<path data-graph-role="edge" data-edge-id="e{i}" data-source="{svg_attr(t["from"])}" data-target="{svg_attr(t["to"])}" d="{rounded_path(pts)}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{t.get("sem", "sync")})"/>')
            label = t.get("label")
            if label:
                placed = field.place(f"e{i}", pts, label, CFG["font_label"], self._label_prefer(pts, label, t["from"] == t["to"]))
                if placed is not None:
                    add(f'<text{label_attrs(placed, f"e{i}")} x="{placed.x}" y="{placed.y}" font-size="{CFG["font_label"]}" text-anchor="{placed.anchor}" fill="#37474F">{label}</text>')
        self.errors.extend(field.collision_errors())
        # 状态
        for s in d["states"]:
            st = NODE_SEM.get(s.get("sem", "existing"), NODE_SEM["existing"])
            cx, cyv = s["x"] + s["w"] / 2, s["y"] + s["h"] / 2
            if s["kind"] == "initial":
                add(f'<circle data-graph-role="node" data-node-id="{svg_attr(s["id"])}" data-shape="circle" cx="{int(cx)}" cy="{int(cyv)}" r="13" fill="#37474F"/>')
                continue
            if s["kind"] == "final":
                add(f'<circle data-graph-role="node" data-node-id="{svg_attr(s["id"])}" data-shape="circle" cx="{int(cx)}" cy="{int(cyv)}" r="18" fill="#FFFFFF" stroke="#37474F" stroke-width="2"/>')
                add(f'<circle cx="{int(cx)}" cy="{int(cyv)}" r="11" fill="#37474F"/>')
                continue
            dash = ' stroke-dasharray="6,4"' if s["kind"] == "wait" else ""
            add(f'<rect data-graph-role="node" data-node-id="{svg_attr(s["id"])}" data-shape="rect" x="{s["x"]}" y="{s["y"]}" width="{s["w"]}" height="{s["h"]}" rx="16" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2"{dash}/>')
            for i, t in enumerate(s["label"]):
                ty = s["y"] + CFG["pad_v"] / 2 + (i + 0.75) * CFG["line_h"]
                add(f'<text x="{int(cx)}" y="{int(ty)}" font-size="{CFG["font_body"]}" text-anchor="middle"{" font-weight=\"bold\"" if st["bold"] else ""} fill="{st["text"]}">{t}</text>')
            if s["kind"] == "retry":
                add(f'<circle cx="{s["x"] + s["w"] - 4}" cy="{s["y"] + 4}" r="11" fill="#FFF3E0" stroke="#E65100" stroke-width="1.5"/>')
                add(f'<text x="{s["x"] + s["w"] - 4}" y="{s["y"] + 9}" font-size="13" text-anchor="middle" fill="#BF360C">⟲</text>')
        # 图例(底部条带)
        ly = H - 26
        add(f'<line data-graph-role="decoration" x1="16" y1="{ly - 12}" x2="{W - 16}" y2="{ly - 12}" stroke="#CFD8DC" stroke-width="1"/>')
        lx = 24
        for kind, txt in LEGEND:
            if kind == "initial":
                add(f'<circle cx="{lx + 8}" cy="{ly}" r="7" fill="#37474F"/>')
            elif kind == "final":
                add(f'<circle cx="{lx + 9}" cy="{ly}" r="9" fill="#FFFFFF" stroke="#37474F" stroke-width="1.5"/><circle cx="{lx + 9}" cy="{ly}" r="5" fill="#37474F"/>')
            elif kind == "wait":
                add(f'<rect x="{lx}" y="{ly - 9}" width="20" height="18" rx="6" fill="none" stroke="#90A4AE" stroke-width="1.5" stroke-dasharray="4,3"/>')
            elif kind == "retry":
                add(f'<rect x="{lx}" y="{ly - 9}" width="20" height="18" rx="6" fill="#E3F2FD" stroke="#1E88E5" stroke-width="1.5"/><text x="{lx + 10}" y="{ly + 4}" font-size="11" text-anchor="middle" fill="#BF360C">⟲</text>')
            else:
                add(f'<rect x="{lx}" y="{ly - 9}" width="20" height="18" rx="6" fill="#E3F2FD" stroke="#1E88E5" stroke-width="1.5"/>')
            add(f'<text x="{lx + 28}" y="{ly + 5}" font-size="13" fill="#546E7A">{txt}</text>')
            lx += 28 + text_width(txt, 13) + 36
        add("</svg>")
        return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="lifecycle/状态图渲染器")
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
    r = LifecycleRenderer(d)
    r.validate()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        sys.exit(1)
    r.layout()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        for w in r.warnings:
            sys.stderr.write(f" ! {w}\n")
        sys.exit(1)
    svg = r.render()
    if r.errors:  # render 阶段(标签放置)追加的错误同样拦截
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n")
        sys.exit(1)
    Path(args.output).write_text(svg, encoding="utf-8")
    if args.layout_dump:
        dump = {s["id"]: {"x": s["x"], "y": s["y"], "w": s["w"], "h": s["h"]} for s in d["states"]}
        dump["_repair"] = r.repair_log  # 修复记录随布局导出传给 finalize(它不是布局坐标)
        Path(args.layout_dump).write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK {args.output}  canvas={CFG['W']}x{r.H}  states={len(d['states'])} transitions={len(d.get('transitions', []))}  order={r.candidates_report['chosen']}")
    for w in r.warnings:
        print(f" ! warn: {w}")


if __name__ == "__main__":
    main()
