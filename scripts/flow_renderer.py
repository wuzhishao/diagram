#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流程图渲染器 v1.0
输入: flow diagram.json → 输出: SVG(零坐标)
规则(蒸馏自 diagram-design/fireworks):自上而下主链+分支右挂;胶囊=起止/矩形=步骤/菱形=判定(≤3出口,全标签)
"""
import json, sys, io, argparse, math
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.geometry_contract import GEdge, GNode, GeometryModel, make_shape, repair_all, svg_attr  # noqa: E402
from lib.label_placement import label_attrs, label_field  # noqa: E402

NODE_SEM = {
    "changed":  {"fill": "#FFF3E0", "stroke": "#E65100", "text": "#BF360C", "bold": True},
    "decision": {"fill": "#FFF9C4", "stroke": "#F9A825", "text": "#263238", "bold": True},
    "error":    {"fill": "#FFEBEE", "stroke": "#C62828", "text": "#B71C1C", "bold": True},
    "success":  {"fill": "#E8F5E9", "stroke": "#2E7D32", "text": "#1B5E20", "bold": False},
    "existing": {"fill": "#E3F2FD", "stroke": "#1E88E5", "text": "#263238", "bold": False},
}
EDGE_SEM = {
    "sync":    {"stroke": "#37474F", "width": 2.0, "dash": None},
    "changed": {"stroke": "#E65100", "width": 2.2, "dash": None},
    "error":   {"stroke": "#C62828", "width": 2.0, "dash": None},
}

def rounded_path(pts, r=8):
    # round corners r=8 (good continuation)
    if len(pts) < 3:
        return "M " + " L ".join(f"{x} {y}" for x, y in pts)
    d = [f"M {pts[0][0]} {pts[0][1]}"]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
        dx2, dy2 = p2[0] - p1[0], p2[1] - p1[1]
        l1, l2 = abs(dx1) + abs(dy1), abs(dx2) + abs(dy2)
        if l1 == 0 or l2 == 0:
            continue
        rr = min(r, l1 / 2, l2 / 2)
        d.append(f"L {p1[0] - dx1 / l1 * rr:.1f} {p1[1] - dy1 / l1 * rr:.1f}")
        d.append(f"Q {p1[0]} {p1[1]} {p1[0] + dx2 / l2 * rr:.1f} {p1[1] + dy2 / l2 * rr:.1f}")
    d.append(f"L {pts[-1][0]} {pts[-1][1]}")
    return " ".join(d)

FONT = "Microsoft YaHei, PingFang SC, sans-serif"
CFG = {"main_cx": 370, "branch_cx": 890, "W": 1180, "y0": 100, "v_gap": 48,
       "line_h": 24, "pad_v": 36, "pad_h": 32, "font_body": 16, "font_label": 14,
       "back_cx": 1060, "fork_h": 12}

def text_width(s, size):
    """字符类别宽度估算(微软雅黑标定):CJK 1em / 大写·数字 0.68em / 小写 0.56em / 窄标点 0.34em——偏保守防截断"""
    w = 0.0
    for ch in s:
        o = ord(ch)
        if o > 0x2E80 or 0x2000 <= o <= 0x22FF or 0x2460 <= o <= 0x24FF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFF60:
            w += size
        elif ch.isupper() or ch.isdigit():
            w += size * 0.68
        elif ch in "iljfrt.,:;'!|()[]- ":
            w += size * 0.34
        else:
            w += size * 0.56
    return w


def wrap_subtitle(text, max_w, font_px):
    """副标题按语义段(·/；;)优先折行,段超宽再按字符折;返回行列表(布局最佳实践:超宽必折行防截断)。"""
    import re
    segs = [s for s in re.split(r"(?<=[·；;，：）)])", text) if s]
    lines, cur = [], ""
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

BREAK_AT = ("·", "(", ":", " ", ",")

def autowrap(text, max_w, size):
    """按标点智能断行(优先 · ( : 空格 逗号前断),断后仍超宽返回 None"""
    if text_width(text, size) <= max_w:
        return [text]
    lines, cur = [], ""
    for ch in text:
        if text_width(cur + ch, size) > max_w and cur:
            cut = max(cur.rfind(b, 0, len(cur) - 1) for b in BREAK_AT) if any(b in cur for b in BREAK_AT) else -1
            if cut <= 0:
                return None
            lines.append(cur[:cut].rstrip(" ·:"))
            cur = cur[cut:].lstrip(" ")
        cur += ch
    if cur:
        lines.append(cur)
    return lines if all(text_width(l, size) <= max_w for l in lines) else None

def label_span(pts):
    """标签落在连线的哪一段:单段连线就是它自己;多段连线取最长的一段(标签必须贴在自己的线上)。"""
    if len(pts) < 3:
        return pts[0], pts[-1]
    return max(zip(pts, pts[1:]), key=lambda seg: abs(seg[1][0] - seg[0][0]) + abs(seg[1][1] - seg[0][1]))

NODE_MAX_W = 520

class FlowRenderer:
    def __init__(self, d):
        self.d = d
        self.errors = []
        self.nodes = {}
        for nd in d["nodes"]:
            self.nodes[nd["id"]] = nd
            nd.setdefault("sem", "existing")
            nd.setdefault("kind", "process")

    def node_h(self, nd):
        if nd["kind"] in ("fork", "join"):
            return CFG["fork_h"]
        base = len(nd["label"]) * CFG["line_h"] + CFG["pad_v"]
        return base + 24 if nd["kind"] == "decision" else base

    def node_w(self, nd):
        base = max(280 if nd["kind"] == "decision" else 340, max(text_width(t, CFG["font_body"]) for t in nd["label"]) + CFG["pad_h"] + 40)
        if nd["kind"] == "decision":
            # 菱形中部宽上下窄:文字行在中心±行高/2 处,可用宽约 62%,菱形宽按行宽放大
            base = max(base, int(max(text_width(t, CFG["font_body"]) for t in nd["label"]) * 1.6) + 40)
        return min(NODE_MAX_W, base)

    def layout(self):
        # 节点宽上限 + 超限自动断行(标点智能断,断不动报错)
        for nd in self.d["nodes"]:
            if not isinstance(nd.get("label"), list) and len(nd["label"]) == 1:
                w_need = text_width(nd["label"][0], CFG["font_body"]) + CFG["pad_h"] + 40
                if w_need > NODE_MAX_W:
                    wrapped = autowrap(nd["label"][0], NODE_MAX_W - CFG["pad_h"] - 40, CFG["font_body"])
                    if wrapped:
                        nd["label"] = wrapped
        self._sub_lines = wrap_subtitle(self.d["subtitle"], CFG["W"] - 48, 13) if self.d.get("subtitle") else []
        self._sub_dy = max(0, len(self._sub_lines) - 1) * 20
        y = CFG["y0"] + self._sub_dy
        branch_last_bottom = {}
        for nd in self.d["nodes"]:
            nd["w"] = self.node_w(nd); nd["h"] = self.node_h(nd)
            if nd.get("col") == "branch":
                srcs = [e["from"] for e in self.d["edges"] if e["to"] == nd["id"]]
                src = self.nodes[srcs[0]] if srcs and srcs[0] in self.nodes else None
                if src and src.get("col") == "branch" and "y" in src:
                    nd["y"] = branch_last_bottom[src["id"]] + CFG["v_gap"]
                elif src and "y" in src:
                    nd["y"] = int(src["y"] + src["h"] / 2 - nd["h"] / 2)
                else:
                    nd["y"] = y
                nd["x"] = CFG["branch_cx"] - nd["w"] // 2
                branch_last_bottom[nd["id"]] = nd["y"] + nd["h"]
            else:
                nd["y"] = y; nd["x"] = CFG["main_cx"] - nd["w"] // 2
                y = nd["y"] + nd["h"] + CFG["v_gap"]
        self.H = max(nd["y"] + nd["h"] for nd in self.d["nodes"]) + 60
        # notes callout 高度预留(与 render 尾部渲染一致:tinted 卡片 15px 行高 22)
        self._notes_h = 0
        for n in self.d.get("notes", []):
            txt = n["text"] if isinstance(n, dict) else n
            nl = len(wrap_subtitle(txt, CFG["W"] - 180 - 76, 15))
            self._notes_h += max(30, nl * 22 + 14) + 10
        self.H += self._notes_h

    def validate(self):
        out_edges = {}
        for e in self.d["edges"]:
            for k in ("from", "to"):
                if e[k] not in self.nodes:
                    self.errors.append(f"dangling: 边引用不存在的节点 {e[k]}")
            out_edges.setdefault(e["from"], []).append(e)
        for nd in self.d["nodes"]:
            sem = NODE_SEM[nd["sem"]]
            for t in nd["label"]:
                if text_width(t, CFG["font_body"]) > nd["w"] - CFG["pad_h"]:
                    self.errors.append(f"text-fit: 节点{nd['id']} 文字超宽且无法自动断行,请手动拆多行: {t}")
            if nd["kind"] == "decision":
                outs = out_edges.get(nd["id"], [])
                if len(outs) > 3:
                    self.errors.append(f"decision-exits: 节点{nd['id']} 出口 {len(outs)} > 3(拆嵌套判定)")
                for e in outs:
                    if not e.get("label"):
                        self.errors.append(f"unlabeled-exit: 判定{nd['id']} 的出边缺标签(是/否/成功/超时…)")
        # F-GATE(结构规则,从 JSON 判断):fork 恰好 1 条入边、至少 2 条出边;join 至少 2 条入边、恰好 1 条出边。
        # 连线几何(正交、端点落轮廓、不穿节点、连线不互扰)由几何契约库负责,见 route_all()。
        in_edges = {}
        for e in self.d["edges"]:
            in_edges.setdefault(e["to"], []).append(e)
        for nd in self.d["nodes"]:
            if nd["kind"] not in ("fork", "join"):
                continue
            ins, outs = len(in_edges.get(nd["id"], [])), len(out_edges.get(nd["id"], []))
            if nd["kind"] == "fork" and (ins != 1 or outs < 2):
                self.errors.append(f"fork-gate: fork 节点{nd['id']} 应为 1 条入边、至少 2 条出边,当前 {ins} 入 {outs} 出(改用 process,或补齐分支)")
            if nd["kind"] == "join" and (ins < 2 or outs != 1):
                self.errors.append(f"join-gate: join 节点{nd['id']} 应为至少 2 条入边、恰好 1 条出边,当前 {ins} 入 {outs} 出(改用 process,或补齐汇聚分支)")

    def _route_bar(self, s, t):
        """fork/join 粗横条相关连线(一律正交)。

        同列(主链):源底中 → 目标顶中(竖直)。
        跨列:粗条右端水平出;分支节点按相对位置底出下行 / 左侧水平出 / 顶出上行,进粗条右端。
        """
        s_cx, t_cx = int(s["x"] + s["w"] / 2), int(t["x"] + t["w"] / 2)
        s_cy, t_cy = int(s["y"] + s["h"] / 2), int(t["y"] + t["h"] / 2)
        if s_cx == t_cx:
            return [(s_cx, int(s["y"] + s["h"])), (t_cx, int(t["y"]))]
        s_right, t_right = int(s["x"] + s["w"]), int(t["x"] + t["w"])
        if s["kind"] in ("fork", "join"):
            # 粗条 → 另一列节点:节点覆盖粗条中线 → 水平直连其左侧;否则经列间通道折一次进左侧中部
            if t["y"] <= s_cy <= t["y"] + t["h"]:
                return [(s_right, s_cy), (int(t["x"]), s_cy)]
            mid_x = int((s_right + t["x"]) / 2)
            return [(s_right, s_cy), (mid_x, s_cy), (mid_x, t_cy), (int(t["x"]), t_cy)]
        # 另一列节点 → 粗条
        if s["y"] + s["h"] <= t_cy:      # 节点整体在粗条中线上方:底出下行,左行进粗条右端
            return [(s_cx, int(s["y"] + s["h"])), (s_cx, t_cy), (t_right, t_cy)]
        if s["y"] <= t_cy:               # 粗条中线落在节点高度范围内:左侧水平出,直进粗条右端
            return [(int(s["x"]), t_cy), (t_right, t_cy)]
        return [(s_cx, int(s["y"])), (s_cx, t_cy), (t_right, t_cy)]  # 节点整体在中线下方:顶出上行

    def route(self, e):
        s, t = self.nodes[e["from"]], self.nodes[e["to"]]
        sy, ty = s["y"] + s["h"] / 2, t["y"] + t["h"] / 2

        # --- v2 fork/join:同列竖连(主链);跨列正交(粗条右端↔分支列);先于自动回边 ---
        if s["kind"] in ("fork", "join") or t["kind"] in ("fork", "join"):
            return self._route_bar(s, t)

        # --- v2 回边(kind=back 或自动识别上行边):源右出→右通道→上→目标右进 ---
        if e.get("kind") == "back" or t["y"] < s["y"]:
            ch_x = CFG["back_cx"]
            if abs(sy - ty) < 8:
                # 同高退化(branch 节点与目标对齐):改走上方的行间净空——源顶出(顶部正中)→上升到目标顶上方→左行→下到目标顶
                ty_top = int(t["y"]) - 26
                s_cx = int(s["x"] + s["w"] / 2)
                head = [(s_cx, int(s["y"])), (s_cx, ty_top)]
                if t["kind"] == "decision":
                    # 判定菱形:末段右移,箭头落在上方右斜边的上端,与中心入边的箭头分开、不再重叠。
                    # fireworks 按外接矩形查碰撞,所以落点保持在外接矩形的上边线上(离斜边约 4px);
                    # 偏移量按菱形宽高比换算,保证离中心入边的箭头至少 4px
                    slope = t["h"] / t["w"]
                    tx = int(t["x"] + t["w"] / 2) + int(round(4.0 * math.sqrt(1 + slope * slope) / slope))
                    return head + [(tx, ty_top), (tx, int(t["y"]))]
                # 其他节点:落在顶边 3/4 宽处,末段不与目标的中心入边、出边共线
                tx = int(t["x"] + t["w"] * 0.75)
                return head + [(tx, ty_top), (tx, int(t["y"]) - 1)]
            pts = [(int(s["x"] + s["w"]) + 1, int(sy)), (ch_x, int(sy)),
                   (ch_x, int(ty)), (int(t["x"] + t["w"]) + 1, int(ty))]
            return pts

        if s["kind"] == "decision" and t.get("col") == "branch":
            return [(int(s["x"] + s["w"]) + 6, int(sy)), (int(t["x"]), int(sy))]
        if abs(sy - ty) < 4:
            sx = int(s["x"] + s["w"])
            return [(sx, int(sy)), (int(t["x"]), int(sy))]
        if s["kind"] == "decision":
            return [(int(s["x"] + s["w"] / 2), int(s["y"] + s["h"])), (int(s["x"] + s["w"] / 2), int(t["y"]))]
        return [(int(s["x"] + s["w"] / 2), int(s["y"] + s["h"])), (int(s["x"] + s["w"] / 2), int(t["y"]))]

    def route_all(self):
        """算完全部路由 → 几何契约检查 + 自动修复(每条连线最多 2 次,只动连线、不动节点)。

        修不好的连线保持原样照常输出,由 finalize 的几何契约门拒绝交付并给出诊断(诊断只有一个来源)。
        """
        for e in self.d["edges"]:
            e["_pts"] = self.route(e)
        model = self.geometry_model()
        self.repair_log = repair_all(model)
        for e, gedge in zip(self.d["edges"], model.edges):
            e["_pts"] = gedge.pts

    def geometry_model(self):
        """把布局与路由装进几何模型(契约检查与自动修复用)。"""
        shapes = {"decision": "diamond", "fork": "bar", "join": "bar", "note": "note"}
        model = GeometryModel("flow", canvas=(CFG["W"], self.H))

        def bar_route(model, edge):  # 贴身走法:粗条与另一列节点之间沿用 _route_bar 的规则
            s, t = self.nodes[edge.source], self.nodes[edge.target]
            return self._route_bar(s, t) if s["kind"] in ("fork", "join") or t["kind"] in ("fork", "join") else None

        model.near_route = bar_route
        for nd in self.d["nodes"]:
            model.add_node(GNode(nd["id"], make_shape(shapes.get(nd["kind"], "rect"), (nd["x"], nd["y"], nd["w"], nd["h"])),
                                 note=nd["kind"] == "note"))
        for i, e in enumerate(self.d["edges"]):
            model.add_edge(GEdge(f"e{i}", e["from"], e["to"], list(e["_pts"])))
        return model

    def _label_hits_other_edges(self, e, bbox):
        x1, y1, w, h = bbox
        for oe in self.d["edges"]:
            if oe is e or "_pts" not in oe:
                continue
            for i in range(len(oe["_pts"]) - 1):
                (ax, ay), (bx, by) = oe["_pts"][i], oe["_pts"][i + 1]
                if ax == bx and x1 <= ax <= x1 + w and not (max(ay, by) < y1 or min(ay, by) > y1 + h):
                    return True
                if ay == by and y1 <= ay <= y1 + h and not (max(ax, bx) < x1 or min(ax, bx) > x1 + w):
                    return True
        return False

    def _place_hlabel(self, e, y, xa, xb, text):
        """水平段标签的首选 x:中点→1/4→3/4 候选位避让其他边线段;全撞返回 None(交给共享的标签放置兜底)。"""
        lw = text_width(text, CFG["font_label"])
        for frac in (0.5, 0.25, 0.75):
            cx = int(xa + (xb - xa) * frac)
            if not self._label_hits_other_edges(e, (cx - lw / 2 - 6, y - 16, lw + 12, 22)):
                return cx
        return None

    def render(self):
        L = []; add = L.append
        W, H = CFG["W"], self.H
        used_e = {e.get("sem", "sync") for e in self.d["edges"]}
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        add("<defs>")
        for s in sorted(used_e):
            add(f'<marker id="m{s}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{EDGE_SEM[s]["stroke"]}"/></marker>')
        add("</defs>")
        add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="64" fill="#ECEFF1"/>')
        add(f'<text x="{W//2}" y="32" font-size="22" text-anchor="middle" font-weight="bold" fill="#1A237E">{self.d["title"]}</text>')
        if self.d.get("subtitle"):
            for i, ln in enumerate(self._sub_lines):
                add(f'<text x="{W//2}" y="{54 + i * 20}" font-size="13" text-anchor="middle" fill="#546E7A">{ln}</text>')
        # 边(路由已由 route_all() 缓存到 _pts,含自动修复结果;先全缓存再渲染,供标签避让)
        field = label_field(self.geometry_model())    # 标签放置场:先按本渲染器的位置规则取首选,再核对净空
        for i, e in enumerate(self.d["edges"]):
            sem = EDGE_SEM[e.get("sem", "sync")]
            pts = e["_pts"]
            dstr = rounded_path(pts)
            # 连线不带 data-graph-role(带角色的连线,fireworks 会把交叉判为失败);只打自定义标记,供 finalize 的几何契约门解析
            add(f'<path data-edge-id="e{i}" data-source="{svg_attr(e["from"])}" data-target="{svg_attr(e["to"])}" d="{dstr}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}" marker-end="url(#m{e.get("sem", "sync")})"/>')
            if e.get("label"):
                p1, p2 = label_span(pts)
                prefer = None
                if p1[0] == p2[0]:
                    prefer = (p1[0] + 12, (p1[1] + p2[1]) // 2 + 5, "start")
                else:
                    mx = self._place_hlabel(e, p1[1] - 10, p1[0], p2[0], e["label"])
                    if mx is not None:
                        prefer = (mx, p1[1] - 10, "middle")
                placed = field.place(f"e{i}", pts, e["label"], CFG["font_label"], prefer)
                if placed is not None:
                    add(f'<text{label_attrs(placed, f"e{i}")} x="{placed.x}" y="{placed.y}" font-size="{CFG["font_label"]}" text-anchor="{placed.anchor}" font-weight="bold" fill="{sem["stroke"]}">{e["label"]}</text>')
        self.errors.extend(field.collision_errors())
        # 节点
        for nd in self.d["nodes"]:
            sem = NODE_SEM[nd["sem"]]
            cx, cy = nd["x"] + nd["w"] / 2, nd["y"] + nd["h"] / 2
            mark = f'data-node-id="{svg_attr(nd["id"])}"'  # 节点标记,供 finalize 的几何契约门解析
            if nd["kind"] == "note":  # 便签:长细节外挂,黄底虚边折角
                fold = 14
                pts = f'{nd["x"]},{nd["y"]} {nd["x"]+nd["w"]-fold},{nd["y"]} {nd["x"]+nd["w"]},{nd["y"]} {nd["x"]+nd["w"]},{nd["y"]+fold} {nd["x"]+nd["w"]},{nd["y"]+nd["h"]} {nd["x"]},{nd["y"]+nd["h"]}'
                add(f'<polygon data-graph-role="decoration" {mark} data-shape="note" points="{pts}" fill="#FFFDE7" stroke="#F9A825" stroke-width="1.6" stroke-dasharray="5,3"/>')
                add(f'<path d="M {nd["x"]+nd["w"]-fold} {nd["y"]} L {nd["x"]+nd["w"]-fold} {nd["y"]+fold} L {nd["x"]+nd["w"]} {nd["y"]+fold}" fill="none" stroke="#F9A825" stroke-width="1.2"/>')
                for li, t in enumerate(nd["label"]):
                    add(f'<text x="{cx}" y="{nd["y"] + 24 + li * CFG["line_h"]}" font-size="14" text-anchor="middle" fill="#5D4037">{t}</text>')
                continue
            if nd["kind"] in ("fork", "join"):  # v2 粗横条(同步条)
                add(f'<rect data-graph-role="node" {mark} data-shape="bar" x="{nd["x"]}" y="{nd["y"]}" width="{nd["w"]}" height="{nd["h"]}" rx="2" fill="#37474F"/>')
                if nd["label"] and nd["label"][0]:
                    add(f'<text x="{cx}" y="{nd["y"] - 6}" font-size="12" text-anchor="middle" fill="#78909C">{nd["label"][0]}</text>')
                continue
            if nd["kind"] == "decision":
                pts = f'{cx},{nd["y"]} {nd["x"]+nd["w"]},{cy} {cx},{nd["y"]+nd["h"]} {nd["x"]},{cy}'
                add(f'<polygon data-graph-role="node" {mark} data-shape="diamond" points="{pts}" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="2"/>')
            elif nd["kind"] == "terminator":
                add(f'<rect data-graph-role="node" {mark} data-shape="rect" x="{nd["x"]}" y="{nd["y"]}" width="{nd["w"]}" height="{nd["h"]}" rx="{nd["h"]//2}" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="2"/>')
            else:
                add(f'<rect data-graph-role="node" {mark} data-shape="rect" x="{nd["x"]}" y="{nd["y"]}" width="{nd["w"]}" height="{nd["h"]}" rx="10" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="2"/>')
            fw = ' font-weight="bold"' if sem["bold"] else ''
            if nd["kind"] == "decision":  # 菱形文字垂直居中于中心(菱形上下尖,顶部区域窄)
                n_lines = len(nd["label"])
                ty = int(cy - (n_lines - 1) * CFG["line_h"] / 2) + 7
                for li, t in enumerate(nd["label"]):
                    add(f'<text x="{cx}" y="{ty + li * CFG["line_h"]}" font-size="{CFG["font_body"]}" text-anchor="middle"{fw} fill="{sem["text"]}">{t}</text>')
            else:
                for li, t in enumerate(nd["label"]):
                    add(f'<text x="{cx}" y="{nd["y"] + 26 + li * CFG["line_h"]}" font-size="{CFG["font_body"]}" text-anchor="middle"{fw} fill="{sem["text"]}">{t}</text>')
            if nd.get("badge"):
                bx, by = int(nd["x"] + nd["w"] - 26), nd["y"] - 8
                add(f'<rect x="{bx}" y="{by}" width="24" height="18" rx="4" fill="#E65100"/>')
                add(f'<text x="{bx+12}" y="{by+14}" font-size="13" text-anchor="middle" font-weight="bold" fill="#fff">{nd["badge"]}</text>')
        # 底注 callout(设计系统规范:tinted底+左色条+图标+15px;danger>warn>info 排序;内容常驻不可忽略)
        NOTE_STYLE = {
            "danger": {"bg": "#FFEBEE", "bar": "#C62828", "text": "#B71C1C", "icon": "❗", "bold": True, "label": "危险"},
            "warn":   {"bg": "#FFF8E1", "bar": "#F9A825", "text": "#7B5800", "icon": "⚠", "bold": True, "label": "注意"},
            "info":   {"bg": "#E3F2FD", "bar": "#1565C0", "text": "#0D47A1", "icon": "ℹ", "bold": False, "label": "说明"},
        }
        def _norm_note(n):
            if isinstance(n, dict):
                lv = n.get("level") or ("warn" if n.get("sem") == "warn" else "info")
                return lv, n["text"]
            return "info", n
        notes = [_norm_note(n) for n in self.d.get("notes", [])]
        order = {"danger": 0, "warn": 1, "info": 2}
        notes.sort(key=lambda x: order.get(x[0], 2))
        card_x, card_w = 90, CFG["W"] - 180
        ny = self.H - self._notes_h - 50
        for lv, txt in notes:
            st = NOTE_STYLE.get(lv, NOTE_STYLE["info"])
            lines = wrap_subtitle(txt, card_w - 120, 15)
            card_h = max(30, len(lines) * 22 + 14)
            add(f'<rect x="{card_x}" y="{ny}" width="{card_w}" height="{card_h}" rx="6" fill="{st["bg"]}" stroke="{st["bar"]}" stroke-width="1.2"/>')
            add(f'<rect x="{card_x}" y="{ny}" width="4" height="{card_h}" rx="2" fill="{st["bar"]}"/>')
            add(f'<text x="{card_x + 16}" y="{ny + 21}" font-size="15" font-weight="bold" fill="{st["text"]}">{st["icon"]} {st["label"]}</text>')
            for i, ln in enumerate(lines):
                add(f'<text x="{card_x + 76}" y="{ny + 21 + i * 22}" font-size="15" font-weight="{"bold" if st["bold"] else "normal"}" fill="{st["text"]}">{ln}</text>')
            ny += card_h + 10
        add("</svg>")
        return "\n".join(L)

def main():
    ap = argparse.ArgumentParser(description="流程图渲染器")
    ap.add_argument("input"); ap.add_argument("output")
    ap.add_argument("--layout-dump", default=None)
    args = ap.parse_args()
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")
    try:
        d = json.load(open(args.input, encoding="utf-8"))
    except Exception as ex:
        sys.stderr.write(f"错误: {ex}\n修复: 检查 JSON 语法与路径\n"); sys.exit(2)
    r = FlowRenderer(d); r.layout(); r.route_all(); r.validate()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n"); sys.exit(1)
    svg = r.render()
    if r.errors:  # render 阶段(标签避让等)追加的错误同样拦截
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n"); sys.exit(1)
    open(args.output, "w", encoding="utf-8").write(svg)
    if getattr(args, "layout_dump", None):
        dump = {nd["id"]: {"x": nd["x"], "y": nd["y"], "w": nd["w"], "h": nd["h"]} for nd in d["nodes"]}
        dump["_repair"] = r.repair_log  # 修复记录随布局导出传给 finalize(它不是布局坐标)
        with open(args.layout_dump, "w", encoding="utf-8") as f:
            json.dump(dump, f, ensure_ascii=False, indent=1)
    print(f"OK {args.output}  canvas={CFG['W']}x{r.H}  nodes={len(d['nodes'])} edges={len(d['edges'])}")

if __name__ == "__main__":
    main()
