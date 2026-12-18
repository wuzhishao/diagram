#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""泳道图渲染器 v1.1
输入: diagram.json → 输出: SVG
原则: 布局宽松优先于紧凑(可滚动), 内容不被遮挡, 间距/字号全局参数化
"""
import json, sys, io, argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.geometry_contract import GContainer, GEdge, GNode, GeometryModel, make_shape, repair_all, svg_attr  # noqa: E402
from lib.label_placement import label_attrs, label_field  # noqa: E402

# ---------- 布局配置(呼吸感参数,改这里全局生效) ----------
CFG = {
    "canvas_w": 2160,            # 画布宽(可超屏,Edge 横向滚动)
    "margin": 48,
    "lane_w": 400, "lane_gap": 16,
    "header_h": 84,              # 头部
    "lane_head_h": 48, "lane_head_gap": 12,
    "body_y": 152, "body_pad": 20,
    "phase_bar_h": 36, "phase_gap": 24,
    "row_gap": 56,               # 行间距(核心呼吸感)
    "line_h": 24, "pad_v": 36, "pad_h": 32,   # 节点内距
    "font_title": 26, "font_sub": 14, "font_lane": 17, "font_phase": 17,
    "font_body": 16, "font_label": 14, "font_badge": 13,
    "corridor_off": 24, "node_gap_min": 60,
}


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

# ---------- 语义体系(定稿版,改动需全场景复核) ----------
NODE_SEM = {
    "changed":   {"fill": "#FFF3E0", "stroke": "#E65100", "text": "#BF360C", "bold": True,  "legend": "本次改动"},
    "decision":  {"fill": "#FFF9C4", "stroke": "#F9A825", "text": "#263238", "bold": True,  "legend": "灰度/判定"},
    "error":     {"fill": "#FFEBEE", "stroke": "#C62828", "text": "#B71C1C", "bold": True,  "legend": "异常/失败"},
    "success":   {"fill": "#E8F5E9", "stroke": "#2E7D32", "text": "#1B5E20", "bold": False, "legend": "完成终态"},
    "existing":  {"fill": "#E3F2FD", "stroke": "#1E88E5", "text": "#263238", "bold": False, "legend": "既有逻辑"},
    "external":  {"fill": "#FFFFFF", "stroke": "#90A4AE", "text": "#37474F", "bold": False, "legend": "外部系统", "dash": "5,3"},
    "storage":   {"fill": "#ECEFF1", "stroke": "#607D8B", "text": "#263238", "bold": False, "legend": "存储/DB"},
}
EDGE_SEM = {
    "changed":  {"stroke": "#E65100", "width": 2.4, "dash": None,  "legend": "改动链路"},
    "sync":     {"stroke": "#37474F", "width": 2.0, "dash": None,  "legend": "同步调用"},
    "async":    {"stroke": "#6B7280", "width": 2.0, "dash": "6,4", "legend": "异步/MQ"},
    "error":    {"stroke": "#C62828", "width": 2.0, "dash": None,  "legend": "异常路径"},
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

BREAK_AT = ("·", "(", ":", " ", ",", "/", ";")

def autowrap(text, max_w, size):
    """按标点智能断行(优先 · ( : 空格 逗号 斜杠前断),断后仍超宽返回 None"""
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

def seg_hits_rect(p1, p2, r):
    x1, y1 = p1; x2, y2 = p2; rx, ry, rw, rh = r
    if x1 == x2:
        return rx <= x1 <= rx + rw and not (max(y1, y2) < ry or min(y1, y2) > ry + rh)
    if y1 == y2:
        return ry <= y1 <= ry + rh and not (max(x1, x2) < rx or min(x1, x2) > rx + rw)
    return False

def path_hits_rect(pts, r):
    return any(seg_hits_rect(pts[i], pts[i + 1], r) for i in range(len(pts) - 1))

class Renderer:
    def __init__(self, data):
        self.d = data
        self.errors = []
        self.nodes = {}
        self.W = data.get("canvas", {}).get("width", CFG["canvas_w"])

    def layout(self):
        d = self.d
        self._corr_used = {}  # 走廊分配状态(validate/render 经 _pts 缓存共享)
        self._rx_used = {}  # entry_side 右进通道分配(同目标多条递增)
        lanes = d["lanes"]; n = len(lanes)
        self.lane_x = [CFG["margin"] + i * (CFG["lane_w"] + CFG["lane_gap"]) for i in range(n)]
        self.lane_w = CFG["lane_w"]
        self.lane_head_y = CFG["header_h"] + 8
        self._sub_lines = wrap_subtitle(self.d["subtitle"], self.W - 2 * CFG["margin"], CFG["font_sub"]) if self.d.get("subtitle") else []
        self._sub_dy = max(0, len(self._sub_lines) - 1) * 21
        self.lane_head_y = self.lane_head_y + self._sub_dy
        self.body_y = self.lane_head_y + CFG["lane_head_h"] + CFG["lane_head_gap"]

        # 节点标签自动断行:单行超泳道内宽(lane_w-16-内距)按标点断,断不动报错
        cap = CFG["lane_w"] - 16 - CFG["pad_h"]
        for nd in d["nodes"]:
            if not nd.get("note") and isinstance(nd.get("label"), list):
                new_label = []
                for ln in nd["label"]:
                    if text_width(ln, CFG["font_body"]) > cap:
                        wrapped = autowrap(ln, cap, CFG["font_body"])
                        if wrapped:
                            new_label.extend(wrapped)
                        else:
                            new_label.append(ln)  # 留给 text-fit 校验报错
                    else:
                        new_label.append(ln)
                nd["label"] = new_label

        y = self.body_y + CFG["body_pad"]
        self.phase_info, self.row_info = [], []
        for pi, ph in enumerate(d["phases"]):
            bar_y = y if ph.get("label") else None
            if ph.get("label"):
                y += CFG["phase_bar_h"] + CFG["phase_gap"]
            for ri in range(len(ph["rows"])):
                row_nodes = [nd for nd in d["nodes"] if nd["phase"] == pi and nd["row"] == ri]
                if not row_nodes:
                    continue
                h = max(self.node_height(nd) for nd in row_nodes)
                self.row_info.append({"y": y, "h": h, "phase": pi, "row": ri, "nodes": row_nodes})
                y += h + CFG["row_gap"]
            self.phase_info.append({"bar_y": bar_y})
        self.body_h = y - CFG["row_gap"] + CFG["body_pad"] - self.body_y
        self.H = self.body_y + self.body_h + CFG["margin"]

        for nd in d["nodes"]:
            nd.setdefault("sem", "existing")
            if nd.get("note"):
                nd["x"] = self.lane_x[nd["lane"]]
                nd["w"] = self.lane_x[nd["lane2"]] + self.lane_w - nd["x"]
            else:
                nd["w"] = self.node_width(nd)
                cx = self.lane_x[nd["lane"]] + self.lane_w / 2
                nd["x"] = int(round((cx - nd["w"] / 2) / 4) * 4)
            nd["h"] = self.node_height(nd)
            row = [r for r in self.row_info if r["phase"] == nd["phase"] and r["row"] == nd["row"]][0]
            nd["y"] = int(row["y"] + (row["h"] - nd["h"]) / 2)
            self.nodes[nd["id"]] = nd

    def node_height(self, nd):
        return len(nd["label"]) * CFG["line_h"] + CFG["pad_v"]

    def node_width(self, nd):
        # 泳道内宽上限(lane_w-16,防跨道溢出重叠);自动断行在 layout 预处理
        return min(CFG["lane_w"] - 16, max(max(text_width(t, CFG["font_body"]) for t in nd["label"]) + CFG["pad_h"], 168))

    # ---------- 路由 ----------
    # ---------- 混合路由引擎:模式优先 + 复杂场景兜底(2026-09-29 v1.2) ----------

    def route_all(self):
        """统一入口:先按模式路由(直连/顶进/走廊/entry_side),再做锚点分布与绕行兜底"""
        self._anchors = {}
        for e in self.d["edges"]:
            if "_pts" not in e:
                self.route(e)
        self._anchor_spread()
        self._detour_fallback()

    def _anchor_spread(self):
        """同节点同侧入边锚点分布(R4 等分 1/(N+1),≥18px;单条不动)"""
        groups = {}
        for e in self.d["edges"]:
            pts = e.get("_pts")
            if not pts or len(pts) < 2:
                continue
            t = self.nodes[e["to"]]
            last = (pts[-2], pts[-1])
            if last[0][1] == last[1][1]:  # 水平进 left/right
                side = "right" if last[1][0] < last[0][0] else "left"
            else:  # 垂直进 top/bottom
                side = "bottom" if last[1][1] < last[0][1] else "top"
            groups.setdefault((e["to"], side), []).append(e)
        for (nid, side), es in groups.items():
            if len(es) < 2:
                continue
            t = self.nodes[nid]
            for k, e in enumerate(sorted(es, key=lambda x: x["_pts"][-1][0 if side in ("top", "bottom") else 1])):
                pts = e["_pts"]
                frac = (k + 1) / (len(es) + 1)
                if side in ("top", "bottom"):
                    nx = int(t["x"] + t["w"] * frac)
                    pts[-1] = (nx, pts[-1][1])
                    pts[-2] = (nx, pts[-2][1])
                else:
                    ny = int(t["y"] + t["h"] * frac)
                    pts[-1] = (pts[-1][0], ny)
                    pts[-2] = (pts[-2][0], ny)

    def _pts_blocked(self, e):
        pts = e["_pts"]
        s, t = self.nodes[e["from"]], self.nodes[e["to"]]
        for o in self.d["nodes"]:
            if o["id"] in (s["id"], t["id"]) or o.get("note"):
                continue
            r = (o["x"], o["y"], o["w"], o["h"])
            for i in range(len(pts) - 1):
                (x1, y1), (x2, y2) = pts[i], pts[i + 1]
                if x1 == x2 and r[0] <= x1 <= r[0] + r[2] and not (max(y1, y2) < r[1] or min(y1, y2) > r[1] + r[3]):
                    return o
                if y1 == y2 and r[1] <= y1 <= r[1] + r[3] and not (max(x1, x2) < r[0] or min(x1, x2) > r[0] + r[2]):
                    return o
        return None

    def _count_crossings(self, pts, e):
        """候选路径与其他边的正交交叉数(PCB Greedy Assign 思想:交叉计入代价)"""
        n = 0
        for oe in self.d["edges"]:
            if oe is e or "_pts" not in oe:
                continue
            opts = oe["_pts"]
            for i in range(len(pts) - 1):
                for j in range(len(opts) - 1):
                    a1, a2 = pts[i], pts[i + 1]
                    b1, b2 = opts[j], opts[j + 1]
                    if a1[0] == a2[0] and b1[1] == b2[1]:  # 竖×横
                        if min(b1[0], b2[0]) < a1[0] < max(b1[0], b2[0]) and min(a1[1], a2[1]) < b1[1] < max(a1[1], a2[1]):
                            n += 1
                    elif a1[1] == a2[1] and b1[0] == b2[0]:  # 横×竖
                        if min(a1[0], a2[0]) < b1[0] < max(a1[0], a2[0]) and min(b1[1], b2[1]) < a1[1] < max(b1[1], b2[1]):
                            n += 1
        return n

    def _detour_fallback(self):
        """绕行兜底:模式路径穿第三方节点时,枚举竖通道构造绕行 Z,代价=长度+折点×60+交叉数×200(PCB Greedy)"""
        for e in self.d["edges"]:
            hit = self._pts_blocked(e)
            if not hit:
                continue
            s, t = self.nodes[e["from"]], self.nodes[e["to"]]
            cands = [int(t["x"] + t["w"] / 2)]
            for o in self.d["nodes"]:
                if o.get("note") or o["id"] in (s["id"], t["id"]):
                    continue
                cands += [int(o["x"] - 14), int(o["x"] + o["w"] + 14)]
            best, best_cost = None, None
            for cx in sorted(set(cands)):
                if t["y"] < s["y"]:
                    continue
                sx = int(s["x"] + s["w"] / 2)
                corr_base = int(s["y"] + s["h"]) + 24
                variant = [(sx, s["y"] + s["h"]), (sx, corr_base), (cx, corr_base), (cx, t["y"])] if cx != sx else [(sx, s["y"] + s["h"]), (sx, t["y"])]
                e["_pts"], old = variant, e["_pts"]
                if not self._pts_blocked(e):
                    length = sum(abs(variant[i+1][0]-variant[i][0]) + abs(variant[i+1][1]-variant[i][1]) for i in range(len(variant)-1))
                    cost = length + (len(variant) - 2) * 60 + self._count_crossings(variant, e) * 200
                    if best is None or cost < best_cost:
                        best, best_cost = variant, cost
                e["_pts"] = old
            if best:
                e["_pts"] = best

    # ---------- 原模式路由(优先) ----------

    def route(self, e):
        if "_pts" in e:
            return e["_pts"]
        s, t = self.nodes[e["from"]], self.nodes[e["to"]]
        kind = e.get("kind", "auto")
        yo = e.get("y_offset", 0)
        same_row = any(s in r["nodes"] and t in r["nodes"] for r in self.row_info)

        def finish(pts):
            e["_pts"] = pts
            return pts

        # --- 显式锚点覆盖(entry_side,优先于自动路由;可豁免默认折点预算,drawio-headless 原则) ---
        if e.get("entry_side") == "right":
            tx1 = int(t["x"] + t["w"]) + 1
            tcy = int(t["y"] + t["h"] / 2)
            if abs((s["y"] + s["h"] / 2) - tcy) < 4:
                # 同高:右出 → 绕右 → 左进(3 折)
                sx_exit = int(s["x"] + s["w"]) + 1
                rx = int(t["x"] + t["w"]) + 17 + self._rx_used.get(t["id"], 0) * 20
                self._rx_used[t["id"]] = self._rx_used.get(t["id"], 0) + 1
                pts = [(sx_exit, int(s["y"] + s["h"] / 2)), (rx, int(s["y"] + s["h"] / 2)),
                       (rx, tcy), (tx1, tcy)]
            else:
                # 跨行:先试 L 型(1 折最优,底中出→竖到目标中线→左进);被挡回退轨道 4 段
                sx = int(s["x"] + s["w"] / 2)
                lpts = [(sx, s["y"] + s["h"]), (sx, tcy), (tx1, tcy)]
                blocked = any(path_hits_rect(lpts, (o["x"], o["y"], o["w"], o["h"]))
                              for o in self.d["nodes"] if o["id"] not in (s["id"], t["id"]) and not o.get("note"))
                if not blocked:
                    return finish(lpts)
                corr = self._track(s)
                rx = int(t["x"] + t["w"]) + 17 + self._rx_used.get(t["id"], 0) * 20
                self._rx_used[t["id"]] = self._rx_used.get(t["id"], 0) + 1
                pts = [(sx, s["y"] + s["h"]), (sx, corr), (rx, corr), (rx, tcy), (tx1, tcy)]
            return finish(pts)

        # --- 同行:直连优先,被挡走下方走廊(同间隙多走廊递增错开) ---
        if same_row:
            y = int(s["y"] + s["h"] / 2 + yo)
            p1 = (s["x"] + s["w"], y) if t["x"] > s["x"] else (s["x"], y)
            p2 = (t["x"], y) if t["x"] > s["x"] else (t["x"] + t["w"], y)
            blocked = any(path_hits_rect([p1, p2], (o["x"], o["y"], o["w"], o["h"]))
                          for o in self.d["nodes"] if o["id"] not in (s["id"], t["id"]) and not o.get("note"))
            if not blocked or kind == "direct":
                return finish([p1, p2])
            return finish(self._corridor(s, t, below_s=True))

        # --- 跨行下行:直下或顶进(向下箭头进目标顶部,符合阅读动线) ---
        if s["y"] < t["y"]:
            sx = int(s["x"] + s["w"] / 2)
            if t["x"] <= sx <= t["x"] + t["w"]:
                return finish([(sx, s["y"] + s["h"]), (sx, t["y"])])
            tx = int(t["x"] + t["w"] / 2)
            corr = self._track(s)
            return finish([(sx, s["y"] + s["h"]), (sx, corr), (tx, corr), (tx, t["y"])])

        # --- 跨行上行(少见):走目标下方走廊回进底边 ---
        return finish(self._corridor(s, t, below_s=False))

    def _row_bottom(self, node):
        for r in self.row_info:
            if node in r["nodes"]:
                return int(r["y"] + r["h"])
        return int(node["y"] + node["h"])

    def _track(self, s):
        """间隙轨道分配:同源行的所有绕行走廊(同行被挡/顶进)统一递增错开,不共线"""
        key = self._row_bottom(s)
        n = self._corr_used.get(key, 0)
        corr = key + CFG["corridor_off"] + n * 20
        self._corr_used[key] = n + 1
        return corr

    def _corridor(self, s, t, below_s):
        if below_s:
            corr = self._track(s)
            sx, tx = int(s["x"] + s["w"] / 2), int(t["x"] + t["w"] / 2)
            return [(sx, s["y"] + s["h"]), (sx, corr), (tx, corr), (tx, t["y"] + t["h"])]
        n = self._corr_used.get(int(t["y"] + t["h"]), 0)
        corr = int(t["y"] + t["h"]) + CFG["corridor_off"] + n * 20
        self._corr_used[int(t["y"] + t["h"])] = n + 1
        sx, tx = int(s["x"] + s["w"] / 2), int(t["x"] + t["w"] / 2)
        return [(sx, s["y"]), (sx, corr), (tx, corr), (tx, t["y"] + t["h"])]

    def geometry_model(self):
        """把布局与路由装进几何模型(契约检查与自动修复用)。"""
        model = GeometryModel("swimlane", canvas=(self.W, self.H + 46))
        for i in range(len(self.d["lanes"])):
            model.add_container(GContainer(f"lane{i}", (self.lane_x[i], self.body_y, self.lane_w, self.body_h)))
        for nd in self.d["nodes"]:
            model.add_node(GNode(nd["id"], make_shape("note" if nd.get("note") else "rect", (nd["x"], nd["y"], nd["w"], nd["h"])),
                                 note=bool(nd.get("note"))))
        for i, e in enumerate(self.d["edges"]):
            gedge = GEdge(f"e{i}", e["from"], e["to"], list(e["_pts"]))
            gedge.locked = e.get("entry_side") == "right"  # 显式声明了进入面的连线不参与自动修复
            model.add_edge(gedge)
        return model

    def repair(self):
        """几何契约检查 + 自动修复(每条连线最多 2 次,只动连线、不动节点)。

        修不好的连线保持原样照常输出,由 finalize 的几何契约门拒绝交付并给出诊断(诊断只有一个来源)。
        """
        model = self.geometry_model()
        self.repair_log = repair_all(model)
        for e, gedge in zip(self.d["edges"], model.edges):
            e["_pts"] = gedge.pts

    # ---------- 校验 ----------
    def validate(self):
        for nd in self.d["nodes"]:
            for t in nd["label"]:
                if text_width(t, CFG["font_body"]) > nd["w"] - CFG["pad_h"] * 0.75:
                    self.errors.append(f"text-fit: 节点{nd['id']} 文字超宽: {t}")
        for e in self.d["edges"]:
            for k in ("from", "to"):
                if e[k] not in self.nodes:
                    self.errors.append(f"dangling: 边引用不存在的节点 {e[k]}")

    # ---------- 渲染 ----------
    def render(self):
        W, H = self.W, self.H + 46  # +46 = 底部图例条带预留
        L = []; add = L.append
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        used_sems = {e.get("sem", "sync") for e in self.d["edges"]}
        add("<defs>")
        for k in sorted(used_sems):
            c = EDGE_SEM[k]["stroke"]
            add(f'<marker id="m{k}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{c}"/></marker>')
        add("</defs>")
        # 头部
        add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="{CFG["header_h"] + self._sub_dy}" fill="#ECEFF1"/>')
        add(f'<text x="{W//2}" y="38" font-size="{CFG["font_title"]}" text-anchor="middle" font-weight="bold" fill="#1A237E">{self.d["title"]}</text>')
        if self.d.get("subtitle"):
            for i, ln in enumerate(self._sub_lines):
                add(f'<text x="{W//2}" y="{66 + i * 21}" font-size="{CFG["font_sub"]}" text-anchor="middle" fill="#546E7A">{ln}</text>')
        self.render_legend(add)
        # 泳道
        for i, name in enumerate(self.d["lanes"]):
            fill = "#FFFFFF" if i % 2 == 0 else "#F7F9FA"
            x = self.lane_x[i]
            add(f'<rect data-graph-role="container" data-container-id="lane{i}" x="{x}" y="{self.body_y}" width="{self.lane_w}" height="{self.body_h}" fill="{fill}" stroke="#CFD8DC" stroke-width="1.2"/>')
            hy = self.lane_head_y
            add(f'<rect x="{x}" y="{hy}" width="{self.lane_w}" height="{CFG["lane_head_h"]}" rx="8" fill="#E3F2FD" stroke="#1E88E5" stroke-width="2"/>')
            add(f'<text x="{x + self.lane_w//2}" y="{hy + 30}" font-size="{CFG["font_lane"]}" text-anchor="middle" font-weight="bold" fill="#263238">{name}</text>')
        # 阶段条
        for ph, info in zip(self.d["phases"], self.phase_info):
            if info["bar_y"] is not None:
                y = info["bar_y"]
                add(f'<rect data-graph-role="decoration" x="{CFG["margin"]}" y="{y}" width="{W - CFG["margin"]*2}" height="{CFG["phase_bar_h"]}" rx="8" fill="#CFD8DC" stroke="#90A4AE" stroke-width="1.6"/>')
                add(f'<text x="{W//2}" y="{y + 24}" font-size="{CFG["font_phase"]}" text-anchor="middle" font-weight="bold" fill="#37474F">{ph["label"]}</text>')
        # 连线(不带 data-graph-role,只打自定义标记:同流程图,避免 fireworks 把交叉判为失败)
        field = label_field(self.geometry_model(), borders=[])   # 泳道边线不当障碍:标签骑在泳道线上是既有画法
        for i, e in enumerate(self.d["edges"]):
            sem = EDGE_SEM[e.get("sem", "sync")]
            pts = e.get("_pts") or self.route(e)
            dstr = rounded_path(pts)
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem["dash"] else ""
            side = ' data-entry-side="right"' if e.get("entry_side") == "right" else ""  # 几何契约门据此说明"这条线未参与自动修复"
            add(f'<path data-edge-id="e{i}" data-source="{svg_attr(e["from"])}" data-target="{svg_attr(e["to"])}"{side} d="{dstr}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{e.get("sem", "sync")})"/>')
            if e.get("label"):
                self.render_edge_label(add, e, pts, f"e{i}", field)
        self.errors.extend(field.collision_errors())
        # 节点
        for nd in self.d["nodes"]:
            sem = NODE_SEM[nd.get("sem", "existing")]
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem.get("dash") else ""
            # 节点标记,供 finalize 的几何契约门解析;便签是跨泳道的说明条:标成装饰但带节点标识(照常当障碍物,豁免泳道归属)
            role, shape = ("decoration", "note") if nd.get("note") else ("node", "rect")
            add(f'<rect data-graph-role="{role}" data-node-id="{svg_attr(nd["id"])}" data-shape="{shape}" x="{nd["x"]}" y="{nd["y"]}" width="{nd["w"]}" height="{nd["h"]}" rx="10" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="2"{dash}/>')
            fw = ' font-weight="bold"' if sem["bold"] else ""
            cx = nd["x"] + nd["w"] / 2
            for li, t in enumerate(nd["label"]):
                add(f'<text x="{cx}" y="{nd["y"] + 26 + li * CFG["line_h"]}" font-size="{CFG["font_body"]}" text-anchor="middle"{fw} fill="{sem["text"]}">{t}</text>')
            if nd.get("badge"):
                bx, by = nd["x"] + nd["w"] - 26, nd["y"] - 8
                add(f'<rect data-graph-role="decoration" x="{bx}" y="{by}" width="24" height="18" rx="4" fill="#E65100"/>')
                add(f'<text x="{bx+12}" y="{by+14}" font-size="{CFG["font_badge"]}" text-anchor="middle" font-weight="bold" fill="#fff">{nd["badge"]}</text>')
        add("</svg>")
        return "\n".join(L)

    def _label_hits_other_edges(self, e, bbox):
        """标签 bbox 是否与『其他边』的线段相交(标签放置避让)"""
        x1, y1, w, h = bbox
        for oe in self.d["edges"]:
            if oe is e or "_pts" not in oe:
                continue
            opts = oe["_pts"]
            for i in range(len(opts) - 1):
                (ax, ay), (bx, by) = opts[i], opts[i + 1]
                if ax == bx:  # 竖段
                    if x1 <= ax <= x1 + w and not (max(ay, by) < y1 or min(ay, by) > y1 + h):
                        return True
                elif ay == by:  # 横段
                    if y1 <= ay <= y1 + h and not (max(ax, bx) < x1 or min(ax, bx) > x1 + w):
                        return True
        return False

    def _place_hlabel(self, e, y, xa, xb, text):
        """水平段标签的首选 x:中点→1/4→3/4 候选位避让其他边线段;全撞返回 None(交给共享的标签放置兜底)"""
        lw = text_width(text, CFG["font_label"])
        for frac in (0.5, 0.25, 0.75):
            cx = int(xa + (xb - xa) * frac)
            if not self._label_hits_other_edges(e, (cx - lw / 2 - 6, y - 16, lw + 12, 22)):
                return cx
        return None

    def render_edge_label(self, add, e, pts, edge_id, field):
        """连线标签:按本渲染器原有的位置规则取首选,交给共享放置核对净空(不压节点、不压线、不压别的标签)。"""
        t = e["label"]
        color = EDGE_SEM[e.get("sem", "sync")]["stroke"]
        prefer = None
        if e.get("entry_side") == "right" and len(pts) >= 3:
            # 显式右进:标签放竖段右侧中点(空旷区,不被节点遮挡)
            if len(pts) == 3:  # L 型:唯一竖段
                vx, vy = pts[0][0], (pts[0][1] + pts[1][1]) / 2
            else:
                vx = pts[-2][0]
                vy = (pts[-2][1] + pts[-3][1]) / 2
            prefer = (vx + 12, int(vy) + 5, "start")
        else:
            p1, p2 = pts[0], pts[1]
            if len(pts) >= 3 and p1[0] == p2[0]:
                # 多段线(顶进/走廊):标签放第二段(水平走廊)上方,中点→1/4→3/4 候选位避让其他边
                mx = self._place_hlabel(e, pts[1][1] - 12, pts[1][0], pts[2][0], t)
                if mx is not None:
                    prefer = (mx, pts[1][1] - 12, "middle")
            elif p1[1] == p2[1]:
                mx = (p1[0] + p2[0]) / 2 if len(pts) == 2 else self._place_hlabel(e, p1[1] - 10, p1[0] + 14, pts[1][0], t)
                if mx is not None:
                    prefer = (mx, p1[1] - 10, "middle")
            else:
                prefer = (p1[0] + 12, (p1[1] + pts[-1][1]) / 2 + 5, "start")
        placed = field.place(edge_id, pts, t, CFG["font_label"], prefer)
        if placed is not None:
            add(f'<text{label_attrs(placed, edge_id)} x="{placed.x}" y="{placed.y}" font-size="{CFG["font_label"]}" text-anchor="{placed.anchor}" font-weight="bold" fill="{color}">{t}</text>')

    def render_legend(self, add):
        items, seen = [], set()
        for nd in self.d["nodes"]:
            s = nd.get("sem", "existing")
            if s not in seen:
                seen.add(s); items.append(("node", s))
        for e in self.d["edges"]:
            s = e.get("sem", "sync")
            if s not in seen:
                seen.add(s); items.append(("edge", s))
        # 底部横向条带(diagram-design 泳道规范):不与标题/副题挤,窄画布安全
        y = self.H + 10
        add(f'<line x1="{CFG["margin"]}" y1="{y - 18}" x2="{self.W - CFG["margin"]}" y2="{y - 18}" stroke="#CFD8DC" stroke-width="1"/>')
        x = CFG["margin"]
        for kind, s in items:
            if kind == "node":
                sem = NODE_SEM[s]
                add(f'<rect x="{x}" y="{y}" width="28" height="18" rx="3" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="1.6"/>')
            else:
                sem = EDGE_SEM[s]
                dash = f' stroke-dasharray="{sem["dash"]}"' if sem["dash"] else ""
                add(f'<line x1="{x}" y1="{y+9}" x2="{x+28}" y2="{y+9}" stroke="{sem["stroke"]}" stroke-width="2"{dash}/>')
            label = NODE_SEM[s]["legend"] if kind == "node" else EDGE_SEM[s]["legend"]
            add(f'<text x="{x+36}" y="{y+14}" font-size="{CFG["font_label"]}" font-weight="bold" fill="#455A64">{label}</text>')
            x += 44 + text_width(label, CFG["font_label"]) + 28

def main():
    ap = argparse.ArgumentParser(description="泳道图渲染器: diagram.json -> SVG")
    ap.add_argument("input", help="输入 JSON 文件路径")
    ap.add_argument("output", help="输出 SVG 文件路径")
    ap.add_argument("--layout-dump", default=None, help="可选:导出节点坐标(finalize --pin 消费;不影响 SVG 输出)")
    args = ap.parse_args()
    src, dst = args.input, args.output
    try:
        with open(src, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        sys.stderr.write(f"错误: 输入文件不存在: {src}\n")
        sys.exit(2)
    except json.JSONDecodeError as ex:
        sys.stderr.write(f"错误: JSON 语法错误(第{ex.lineno}行): {ex.msg}\n修复: 检查引号/逗号后重试\n")
        sys.exit(2)
    r = Renderer(data)
    r.layout(); r.route_all(); r.repair(); r.validate()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED(修复建议: 按下列条目改 diagram.json 后重跑):\n")
        for e in r.errors:
            sys.stderr.write(f" - {e}\n")
        sys.exit(1)
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    svg = r.render()
    if r.errors:  # render 阶段(标签避让等)追加的错误同样拦截
        sys.stderr.write("VALIDATION FAILED(修复建议: 按下列条目改 diagram.json 后重跑):\n")
        for e in r.errors:
            sys.stderr.write(f" - {e}\n")
        sys.exit(1)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(svg)
    if getattr(args, "layout_dump", None):
        dump = {nd["id"]: {"x": nd["x"], "y": nd["y"], "w": nd["w"], "h": nd["h"]} for nd in data["nodes"]}
        dump["_repair"] = r.repair_log  # 修复记录随布局导出传给 finalize(它不是布局坐标)
        with open(args.layout_dump, "w", encoding="utf-8") as f:
            json.dump(dump, f, ensure_ascii=False, indent=1)
    print(f"OK {dst}  canvas={r.W}x{r.H}  nodes={len(data['nodes'])} edges={len(data['edges'])}")

if __name__ == "__main__":
    main()
