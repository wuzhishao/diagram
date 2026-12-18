#!/usr/bin/env python3
"""architecture 架构图渲染器(零坐标;L2 语义分层带 + L3 稀疏约束 + boundaries 包裹)。

组件类型学(继承 Archify 类型学):frontend/backend/database/cloud/security/messagebus/external;
- layers[] 声明=横向分层带(自上而下,层序=声明序);未声明 layers → BFS 拓扑分层兜底(receipt 提示)
- L3 约束(可选):{"type":"below","a":id,"b":id}(a 移到 b 下一层)/ {"type":"sameRow","a":id,"b":id}(同层相邻)
- boundaries[]:region/trust-zone 虚线圆角包裹框(按 wraps 组件 bbox 自动 sizing;禁嵌套)
- 层内定序:candidate_scorer 多候选选优(输入序 tie-break)
- 复杂度预算:≤20 组件、≤3 层边界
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
from lib.geometry import rounded_path  # noqa: E402
from lib.geometry_contract import GContainer, GEdge, GNode, GeometryModel, Shape, repair_all, svg_attr  # noqa: E402
from lib.label_placement import label_attrs, label_field  # noqa: E402
from lib.ortho_router import route_all  # noqa: E402
from lib.text_metrics import text_width, wrap_subtitle  # noqa: E402
from lib.theme import EDGE_SEM, NODE_SEM  # noqa: E402

CFG = {
    "W": 1360, "title_h": 60, "top": 110, "layer_h_off": 44,
    "layer_gap": 96, "node_gap": 60, "line_h": 24, "pad_v": 32, "pad_h": 28,
    "font_title": 26, "font_sub": 14, "font_body": 16, "font_label": 14,
}
FONT = "Microsoft YaHei, PingFang SC, sans-serif"
TYPE_SEM = {"frontend": "existing", "backend": "existing", "database": "storage",
            "cloud": "external", "security": "gateway", "messagebus": "queue", "external": "external"}
TYPE_SHAPE = {"database": "cylinder", "messagebus": "queue"}
TYPE_LABEL = {"frontend": "前端", "backend": "服务", "database": "存储", "cloud": "云/基础设施",
              "security": "安全", "messagebus": "消息", "external": "外部"}


class ArchRenderer:
    def __init__(self, d: dict):
        self.d = d
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.nodes: dict[str, dict] = {}
        self._sub_lines = wrap_subtitle(d.get("subtitle", ""), CFG["W"] - 48, CFG["font_sub"]) if d.get("subtitle") else []

    def validate(self):
        comps = self.d["components"]
        conns = self.d.get("connections", [])
        bounds = self.d.get("boundaries", [])
        if len(comps) > 20:
            self.errors.append(f"budget: 组件数 {len(comps)} 超过上限 20(拆总览+详情)")
        if len(bounds) > 3:
            self.errors.append(f"budget: 边界数 {len(bounds)} 超过上限 3")
        ids = [c["id"] for c in comps]
        if len(ids) != len(set(ids)):
            self.errors.append("duplicate: 组件 id 重复")
        idset = set(ids)
        for c in comps:
            if c.get("type") not in TYPE_SEM:
                self.errors.append(f"schema: 组件 {c['id']} 类型 {c.get('type')!r} 不在七类枚举")
        for cn in conns:
            for k in ("from", "to"):
                if cn[k] not in idset:
                    self.errors.append(f"dangling: 连接 {cn['from']}->{cn['to']} 引用不存在组件 {cn[k]}")
        layers = self.d.get("layers", [])
        layer_ids = {l["id"] for l in layers}
        if layers:
            for c in comps:
                lid = c.get("layer")
                if lid is not None and lid not in layer_ids:
                    self.errors.append(f"dangling: 组件 {c['id']} 引用不存在分层 {lid!r}")
        for c in self.d.get("constraints", []):
            if c.get("type") not in ("below", "sameRow"):
                self.errors.append(f"schema: L3 约束类型仅支持 below/sameRow,当前 {c.get('type')!r}")
            for k in ("a", "b"):
                if c.get(k) not in idset:
                    self.errors.append(f"dangling: 约束引用不存在组件 {c.get(k)!r}")
        wrap_all = []
        for b in bounds:
            if b.get("kind") not in ("region", "trust-zone"):
                self.errors.append(f"schema: 边界 {b.get('id')} kind 仅支持 region/trust-zone")
            for w in b.get("wraps", []):
                if w not in idset:
                    self.errors.append(f"dangling: 边界 {b['id']} 包裹不存在组件 {w!r}")
                wrap_all.append(w)
        # 嵌套禁止(同一组件被多边界包裹即视为嵌套企图)
        if len(wrap_all) != len(set(wrap_all)):
            self.errors.append("boundary: 组件被多个边界包裹(嵌套不支持;拆图或合并边界)")
        if not layers:
            self.warnings.append("layers: 未声明语义分层,已用拓扑分层兜底(建议声明 layers 提升语义)")

    def layout(self):
        comps, conns = self.d["components"], self.d.get("connections", [])
        for c in comps:
            c.setdefault("sem", TYPE_SEM.get(c.get("type"), "existing"))
            c["w"] = int(min(460, max(max(text_width(t, CFG["font_body"]) for t in c["label"]) + CFG["pad_h"], 150)))
            c["h"] = len(c["label"]) * CFG["line_h"] + CFG["pad_v"] + (14 if c.get("type") in TYPE_SHAPE else 0)
            self.nodes[c["id"]] = c

        layers = self.d.get("layers") or []
        layer_ids = [l["id"] for l in layers]
        # 层分配:声明优先;L3 below 约束;未声明组件 → 拓扑层(BFS 兜底与未声明组件合并处理)
        depth = {}
        if layers:
            for c in comps:
                if c.get("layer") in layer_ids:
                    depth[c["id"]] = layer_ids.index(c["layer"])
        for c in self.d.get("constraints", []):
            if c["type"] == "below" and c["b"] in depth:
                depth[c["a"]] = depth[c["b"]] + 1
        adj = {c["id"]: [] for c in comps}
        for cn in conns:
            adj[cn["from"]].append(cn["to"])
        roots = [c["id"] for c in comps if c["id"] not in depth]
        if roots or not layers:
            base = (max(depth.values()) + 1) if depth else 0
            if not layers:
                depth = {}
                base = 0
                roots = [comps[0]["id"]] if comps else []
            queue = list(roots)
            for r in roots:
                depth.setdefault(r, base)
            while queue:
                cur = queue.pop(0)
                for nxt in adj.get(cur, []):
                    if nxt not in depth:
                        depth[nxt] = depth[cur] + (0 if (layers and any(c["id"] == nxt and c.get("layer") for c in comps)) else 1)
                        if depth[nxt] == depth[cur]:
                            depth[nxt] += 1
                        queue.append(nxt)
        for c in comps:
            depth.setdefault(c["id"], max(depth.values()) if depth else 0)
        if layers:
            max_declared = len(layer_ids) - 1
            overflow = {k: v for k, v in depth.items() if v > max_declared}
            if overflow:
                self.warnings.append(f"layers: 组件 {sorted(overflow)} 深于最后声明层,已追加自由层")

        layer_lists: list[list[str]] = []
        for c in comps:
            li = depth[c["id"]]
            while len(layer_lists) <= li:
                layer_lists.append([])
            layer_lists[li].append(c["id"])
        # L3 sameRow:把 a 移到 b 同层相邻
        for cst in self.d.get("constraints", []):
            if cst["type"] == "sameRow":
                a, b = cst["a"], cst["b"]
                if a in depth and b in depth:
                    li = depth[b]
                    for ll in layer_lists:
                        if a in ll:
                            ll.remove(a)
                    while len(layer_lists) <= li:
                        layer_lists.append([])
                    idx = layer_lists[li].index(b) if b in layer_lists[li] else len(layer_lists[li])
                    layer_lists[li].insert(idx + 1, a)
                    depth[a] = li

        order = best_order(layer_lists, [(cn["from"], cn["to"]) for cn in conns])
        self.candidates_report = {"chosen": order["name"], "score": order["score"]}
        layer_lists = order["layers"]
        # 回边+跨层边参与者(源+目标)稳定排到层内最右(右缘通道右出右进)
        layer_of = {nid: li for li, layer in enumerate(layer_lists) for nid in layer}
        back_ids = set()
        for cn in conns:
            a, b = layer_of.get(cn["from"]), layer_of.get(cn["to"])
            if cn.get("kind") == "back" or (a is not None and b is not None and b < a) or (a is not None and b is not None and b > a + 1):
                back_ids.add(cn["from"])
                back_ids.add(cn["to"])
        layer_lists = [sorted(layer, key=lambda n: 1 if n in back_ids else 0) for layer in layer_lists]
        layer_of = {nid: li for li, layer in enumerate(layer_lists) for nid in layer}

        cy = CFG["top"] + len(self._sub_lines) * 19
        self.layer_bands = []
        for li, layer in enumerate(layer_lists):
            hs = [self.nodes[n]["h"] for n in layer]
            row_h = max(hs) if hs else 40
            gaps = [max(CFG["node_gap"], self._label_gap(layer[k], layer[k + 1])) for k in range(len(layer) - 1)]
            total_w = sum(self.nodes[n]["w"] for n in layer) + sum(gaps)
            x = (CFG["W"] - total_w) / 2
            for k, n in enumerate(layer):
                nd = self.nodes[n]
                nd["x"] = int(max(x, 16))
                nd["y"] = int(cy + (row_h - nd["h"]) / 2)
                x += nd["w"] + (gaps[k] if k < len(gaps) else 0)
            label = layer_ids[li] if li < len(layer_ids) else f"自由层{li - len(layer_ids) + 1}"
            disp = next((l["label"] for l in layers if l.get("id") == label), label)
            self.layer_bands.append({"y": cy, "h": row_h, "label": disp})
            cy += row_h + CFG["layer_gap"]
        self.H = int(cy - CFG["layer_gap"] + 60)

        self.routes = route_all(self.nodes, conns)
        self.repair_routes()  # 几何契约检查 + 自动修复;修不好的照常输出,由 finalize 拒绝交付
        for c in comps:
            for t in c["label"]:
                if text_width(t, CFG["font_body"]) > c["w"] - CFG["pad_h"] * 0.75:
                    self.errors.append(f"text-fit: 组件{c['id']} 文字超宽: {t}")

    def _label_gap(self, a: str, b: str) -> int:
        """同一层相邻的两个节点之间,带标签的连线需要的间距(标签宽度 + 12);没有这样的连线返回 0。"""
        widths = [text_width(cn["label"], CFG["font_label"]) + 12 for cn in self.d.get("connections", [])
                  if cn.get("label") and {cn["from"], cn["to"]} == {a, b}]
        return int(math.ceil(max(widths))) if widths else 0

    def _boundary_boxes(self) -> dict:
        """边界包裹框 {边界 id: (x, y, w, h)}:按 wraps 组件外框外扩 22 / 26(渲染与几何模型同源)。"""
        out = {}
        for b in self.d.get("boundaries", []):
            wraps = [self.nodes[w] for w in b.get("wraps", []) if w in self.nodes]
            if wraps:
                x1, y1 = min(w["x"] for w in wraps) - 22, min(w["y"] for w in wraps) - 26
                x2, y2 = max(w["x"] + w["w"] for w in wraps) + 22, max(w["y"] + w["h"] for w in wraps) + 26
                out[b["id"]] = (x1, y1, x2 - x1, y2 - y1)
        return out

    def geometry_model(self):
        """把布局与路由装进几何模型(契约检查与自动修复用)。连线 id = routes 的键(定义序号)。"""
        model = GeometryModel("architecture", canvas=(CFG["W"], self.H + 60))
        for c in self.d["components"]:
            if TYPE_SHAPE.get(c.get("type")) == "cylinder":
                shape = Shape.cylinder(c["x"], c["y"], c["w"], c["h"], 12)
            else:
                shape = Shape.rect(c["x"], c["y"], c["w"], c["h"])
            model.add_node(GNode(c["id"], shape))
        for cid, box in self._boundary_boxes().items():
            model.add_container(GContainer(cid, box))
        for i, cn in enumerate(self.d.get("connections", [])):
            if self.routes.get(str(i)):
                model.add_edge(GEdge(f"e{i}", cn["from"], cn["to"], list(self.routes[str(i)])))   # 连线 id 与 SVG 的 data-edge-id 一致
        return model

    def repair_routes(self):
        """几何契约检查 + 自动修复(每条连线最多 2 次,只动连线);修不好的照常输出,由 finalize 拒绝交付。"""
        model = self.geometry_model()
        self.repair_log = repair_all(model)
        for gedge in model.edges:
            self.routes[gedge.id[1:]] = gedge.pts   # 模型里的连线 id 是 e + 定义序号;routes 以定义序号为键

    def render(self) -> str:
        d = self.d
        W, H = CFG["W"], self.H + 60
        L: list[str] = []
        add = L.append
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        used_e = {c.get("sem", "sync") for c in d.get("connections", [])}
        used_t = {c.get("type") for c in d["components"]}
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
        # 分层带(背景)
        for band in self.layer_bands:
            add(f'<rect data-graph-role="decoration" x="12" y="{band["y"] - 22}" width="{W - 24}" height="{band["h"] + 44}" rx="10" fill="#FAFAFA" stroke="#ECEFF1" stroke-width="1"/>')
            add(f'<text data-graph-role="decoration" x="24" y="{band["y"] - 6}" font-size="15" font-weight="bold" fill="#78909C">{band["label"]}</text>')
        # 边界包裹(在节点下、分层带上;包裹框与几何模型同源)
        boxes = self._boundary_boxes()
        for b in d.get("boundaries", []):
            if b["id"] not in boxes:
                continue
            x1, y1, w1, h1 = boxes[b["id"]]
            x2, y2 = x1 + w1, y1 + h1
            dash = "6,4" if b.get("kind") == "trust-zone" else "10,5"
            stroke = "#8E24AA" if b.get("kind") == "trust-zone" else "#546E7A"
            add(f'<rect data-graph-role="container" data-container-id="{svg_attr(b["id"])}" x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" rx="14" fill="none" stroke="{stroke}" stroke-width="2" stroke-dasharray="{dash}"/>')
            # 边界标签:浅底深字——小字号的白字压在深底上,屏幕抗锯齿会让它发虚
            add(f'<rect x="{x1}" y="{y1}" width="{text_width(b["label"], 14) + 20}" height="26" rx="6" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.5"/>')
            add(f'<text x="{x1 + 10}" y="{y1 + 18}" font-size="14" font-weight="bold" fill="{stroke}">{b["label"]}</text>')
        # 连接(标签按"候选位置 + 净空核对"放置:不压节点、不压线、不压别的标签;放不下就报错)
        field = label_field(self.geometry_model())
        for i, cn in enumerate(d.get("connections", [])):
            pts = self.routes.get(str(i))
            if not pts:
                continue
            sem = EDGE_SEM.get(cn.get("sem", "sync"), EDGE_SEM["sync"])
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem.get("dash") else ""
            add(f'<path data-graph-role="edge" data-edge-id="e{i}" data-source="{svg_attr(cn["from"])}" data-target="{svg_attr(cn["to"])}" d="{rounded_path(pts)}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{cn.get("sem", "sync")})"/>')
            if cn.get("label"):
                placed = field.place(f"e{i}", pts, cn["label"], CFG["font_label"])
                if placed is not None:
                    add(f'<text{label_attrs(placed, f"e{i}")} x="{placed.x}" y="{placed.y}" font-size="{CFG["font_label"]}" text-anchor="{placed.anchor}" fill="#37474F">{cn["label"]}</text>')
        self.errors.extend(field.collision_errors())
        # 组件
        for c in d["components"]:
            st = NODE_SEM.get(c.get("sem", "existing"), NODE_SEM["existing"])
            cx = c["x"] + c["w"] / 2
            shape = TYPE_SHAPE.get(c.get("type"))
            if shape == "cylinder":
                el = 12
                add(f'<path data-graph-role="node" data-node-id="{svg_attr(c["id"])}" data-shape="cylinder" d="M {c["x"]} {c["y"] + el} A {c["w"] / 2} {el} 0 0 1 {c["x"] + c["w"]} {c["y"] + el} L {c["x"] + c["w"]} {c["y"] + c["h"] - el} A {c["w"] / 2} {el} 0 0 1 {c["x"]} {c["y"] + c["h"] - el} Z" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2"/>')
                add(f'<path d="M {c["x"]} {c["y"] + el} A {c["w"] / 2} {el} 0 0 0 {c["x"] + c["w"]} {c["y"] + el}" fill="none" stroke="{st["stroke"]}" stroke-width="2"/>')
            elif shape == "queue":
                add(f'<rect data-graph-role="node" data-node-id="{svg_attr(c["id"])}" data-shape="rect" x="{c["x"]}" y="{c["y"]}" width="{c["w"]}" height="{c["h"]}" rx="4" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2"/>')
                for k in range(3):
                    add(f'<path d="M {c["x"] + 16 + k * 14} {c["y"] + 6} q 6 {int(c["h"] / 4)} 0 {int(c["h"] / 2)}" fill="none" stroke="{st["stroke"]}" stroke-width="1.6"/>')
            else:
                add(f'<rect data-graph-role="node" data-node-id="{svg_attr(c["id"])}" data-shape="rect" x="{c["x"]}" y="{c["y"]}" width="{c["w"]}" height="{c["h"]}" rx="10" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="2"/>')
            ty0 = c["y"] + CFG["pad_v"] / 2 + (7 if shape else 0)
            for i, t in enumerate(c["label"]):
                add(f'<text x="{int(cx)}" y="{int(ty0 + (i + 0.75) * CFG["line_h"])}" font-size="{CFG["font_body"]}" text-anchor="middle"{" font-weight=\"bold\"" if st["bold"] else ""} fill="{st["text"]}">{t}</text>')
        # 图例
        ly = H - 20
        lx = 24
        add(f'<line data-graph-role="decoration" x1="16" y1="{ly - 14}" x2="{W - 16}" y2="{ly - 14}" stroke="#CFD8DC" stroke-width="1"/>')
        for t in sorted(used_t):
            txt = TYPE_LABEL.get(t, t)
            st = NODE_SEM.get(TYPE_SEM.get(t, "existing"), NODE_SEM["existing"])
            add(f'<rect x="{lx}" y="{ly - 10}" width="20" height="16" rx="4" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.5"/>')
            add(f'<text x="{lx + 28}" y="{ly + 3}" font-size="13" fill="#546E7A">{txt}</text>')
            lx += 28 + text_width(txt, 13) + 30
        add("</svg>")
        return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="architecture 架构图渲染器")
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
    r = ArchRenderer(d)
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
        dump = {c["id"]: {"x": c["x"], "y": c["y"], "w": c["w"], "h": c["h"]} for c in d["components"]}
        dump["_repair"] = r.repair_log  # 修复记录随布局导出传给 finalize(它不是布局坐标)
        Path(args.layout_dump).write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK {args.output}  canvas={CFG['W']}x{r.H}  components={len(d['components'])} connections={len(d.get('connections', []))}  order={r.candidates_report['chosen']}")
    for w in r.warnings:
        print(f" ! warn: {w}")


if __name__ == "__main__":
    main()
