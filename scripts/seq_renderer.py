#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""时序图渲染器 v1.0
输入: sequence diagram.json → 输出: SVG
布局公式化:参与者等距横排 + 消息逐行下移(零坐标);自环 40px 合规设计
"""
import json, sys, io, argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.geometry_contract import svg_attr  # noqa: E402

NODE_SEM = {
    "changed":  {"fill": "#FFF3E0", "stroke": "#E65100", "text": "#BF360C", "bold": True,  "dash": None},
    "existing": {"fill": "#E3F2FD", "stroke": "#1E88E5", "text": "#263238", "bold": True,  "dash": None},
    "external": {"fill": "#FFFFFF", "stroke": "#90A4AE", "text": "#37474F", "bold": True,  "dash": "5,3"},
    "decision": {"fill": "#FFF9C4", "stroke": "#F9A825", "text": "#263238", "bold": True,  "dash": None},
}
EDGE_SEM = {
    "sync":   {"stroke": "#37474F", "width": 2.0, "dash": None,  "legend": "同步调用"},
    "return": {"stroke": "#37474F", "width": 2.0, "dash": "6,4", "legend": "返回"},
    "decision":  {"stroke": "#F9A825", "width": 2.0, "dash": None,  "legend": "判定"},
    "changed":   {"stroke": "#E65100", "width": 2.2, "dash": None,  "legend": "改动链路"},
    "changed_async": {"stroke": "#E65100", "width": 2.2, "dash": "6,4", "legend": "MQ异步(改)"},
    "error":  {"stroke": "#C62828", "width": 2.0, "dash": None,  "legend": "异常"},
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
FRAME_FILL, FRAME_FILL_OPACITY = "#FFF9C4", 0.3     # 分组框(alt/opt)的底色;落在框里的标签底板取它叠在白底上的颜色
MASK_FILL = "#FFFFFF"                               # 标签底板:不透明的白色——时序图图身是透明底,这里假定查看器背景是白色(深色主题下会显出白块)


def _over_white(hex_fill: str, opacity: float) -> str:
    """半透明色叠在白底上的实际颜色(底板必须不透明,所以直接取叠色结果)。"""
    r, g, b = (int(hex_fill[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % tuple(round(c * opacity + 255 * (1 - opacity)) for c in (r, g, b))


CFG = {"head_y": 80, "head_h": 48, "head_w": 240, "msg_y0": 196, "msg_step": 56,
       "self_w": 40, "self_h": 16, "margin": 160, "font_title": 22, "font_sub": 13,
       "font_actor": 15, "font_msg": 14, "line_style_h": 64,
       "frame_head": 64, "frame_tail": 40, "pentagon_h": 28,
       # 净空参数(单一真相源;字框=基线上 11/下 4,间距一律按字框倒推,禁常数行距)
       "clear_block": 16,      # 相邻消息标签块字框间
       "clear_label_line": 6,  # 标签字框 → 非自身消息线
       "clear_frame_head": 12,  # pentagon 字框底 → 首消息标签字框顶
       "clear_guard": 12}     # operand guard 字框底 → 该段首消息标签字框顶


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

BREAK_AT = ("·", "(", ":", " ")

def autowrap(text, max_w, size):
    """按标点智能断行(优先 · ( : 与空格前断),断后仍超宽返回 None"""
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

class SeqRenderer:
    def __init__(self, d):
        self.d = d
        self.errors = []
        self.head_w = {a["id"]: max(240, int(text_width(a["label"][0], CFG["font_actor"])) + 48) for a in d["actors"]}
        # 步进式布局:左 margin 固定;相邻间距=max(330, 头框半宽和+140, 跨该相邻对的最长消息标签+80净空);右侧按最右自环标签宽预留
        gap, left = 140, CFG["margin"]
        actors = d["actors"]
        ids = [a["id"] for a in actors]
        pair_label = {}
        for m in d["messages"]:
            if m["from"] != m["to"]:
                try:
                    i, j = sorted((ids.index(m["from"]), ids.index(m["to"])))
                except ValueError:
                    continue
                if j - i == 1:  # 相邻对消息:标签必须不压两条生命线
                    for ln in (m.get("label") if isinstance(m.get("label"), list) else [m.get("label", "")]):
                        if ln:
                            pair_label[(i, j)] = max(pair_label.get((i, j), 0), text_width(ln, CFG["font_msg"]))
        x = left + self.head_w[actors[0]["id"]] / 2
        self.ax = {actors[0]["id"]: int(x)}
        for i in range(1, len(actors)):
            hw_prev, hw_cur = self.head_w[actors[i-1]["id"]], self.head_w[actors[i]["id"]]
            step = max(330, int(hw_prev / 2 + gap + hw_cur / 2), int(pair_label.get((i - 1, i), 0)) + 80)
            x += step
            self.ax[actors[i]["id"]] = int(x)
        lw_self_max = 0
        for m in d["messages"]:
            if m["from"] == m["to"]:
                for ln in (m.get("label") if isinstance(m.get("label"), list) else [m.get("label", "")]):
                    if ln:
                        lw_self_max = max(lw_self_max, text_width(ln, CFG["font_msg"]))
        right_pad = max(160, int(62 + lw_self_max + 40))
        self.W = max(1200, int(x + self.head_w[actors[-1]["id"]] / 2 + right_pad))

    def _place_actors(self):
        pass  # 布局在 __init__ 步进完成

    @staticmethod
    def _lines(m):
        lb = m.get("label", "")
        return lb if isinstance(lb, list) else ([lb] if lb else [])

    def _msg_label_ys(self, y, m, ls):
        """消息标签各行基线(自环右挂跟随;水平消息底锚:末行基线=线上方10px,整块向上)。"""
        if m["from"] == m["to"]:
            ly0 = y + 13 - (len(ls) - 1) * 9
        else:
            ly0 = y - 10 - (len(ls) - 1) * 18
        return [ly0 + k * 18 for k in range(len(ls))]

    def _gap(self, prev_m, cur_m, extra=0):
        """净空驱动行距:本块字框顶 - 上块字框底 ≥ clear_block(块间隙),禁常数行距。"""
        step = self._label_top_above(cur_m) + self._label_bot_below(prev_m) + CFG["clear_block"] + extra
        return max(CFG["msg_step"], step)

    def _label_top_above(self, m):
        """标签字框顶高出消息线的像素(负=字框整体在线下,如单行自环)。"""
        k = len(self._lines(m))
        if m["from"] == m["to"]:
            return 9 * (k - 1) - 2
        return 21 + 18 * (k - 1)

    def _label_bot_below(self, m):
        """标签字框底探出消息线下的像素(负=字框底在线上,如水平消息)。"""
        k = len(self._lines(m))
        if m["from"] == m["to"]:
            return 17 + 9 * (k - 1)
        return -6

    def _frame_head(self, f):
        """frame 头让位高度(独立于 msg_y,供 pad 与 _frame_geom 同源):pentagon/guard 字框→首标签顶净空闭式。"""
        m_first = self.d["messages"][f["from_msg"]]
        top_above = max(0, self._label_top_above(m_first))
        ops = f.get("operands") or []
        return max(CFG["frame_head"], top_above + 32 + CFG["clear_frame_head"] + (15 + CFG["clear_guard"] if ops else 0))

    def _frame_geom(self, f):
        """frame 几何(pentagon/guard/边界;渲染与几何门同源防漂移)。"""
        msgs = self.d["messages"]
        xs = [self.ax[a] for a in f["actors"]]
        x1, x2 = min(xs) - 70, max(xs) + 70
        ops = f.get("operands") or []
        head = self._frame_head(f)
        y1 = self.msg_y[f["from_msg"]] - head
        for j in range(f["from_msg"], f["to_msg"] + 1):
            m = msgs[j]
            lines = self._lines(m)
            if m["from"] == m["to"]:
                for ln in lines:
                    x2 = max(x2, self.ax[m["from"]] + 8 + CFG["self_w"] + 14 + text_width(ln, CFG["font_msg"]) + 28)
            elif lines:
                lw = max(text_width(ln, CFG["font_msg"]) for ln in lines)
                mid = (self.ax[m["from"]] + self.ax[m["to"]]) // 2
                x1 = min(x1, int(mid - lw / 2) - 28)
                x2 = max(x2, int(mid + lw / 2) + 28)
        m_to = msgs[f["to_msg"]]
        extra = (len(self._lines(m_to)) - 1) * 18 if m_to["from"] == m_to["to"] else 0
        y2 = self.msg_y[f["to_msg"]] + CFG["frame_tail"] + extra
        plw = int(text_width(f["label"], 14)) + 28
        op_geoms = []
        for oi, op in enumerate(ops):
            if oi:
                # 闭式:guard 字框底(g_y+4)+clear_guard = 段首标签字框顶
                top_next = self._label_top_above(msgs[op["from_msg"]])
                g_y = self.msg_y[op["from_msg"]] - top_next - CFG["clear_guard"] - 4
                sep_y = g_y - 15
            else:
                sep_y = y1 + 28
                g_y = sep_y + 15
            g_text = f'[{op["guard"]}]'
            op_geoms.append({"sep_y": sep_y, "g_y": g_y, "g_text": g_text,
                             "g_w": text_width(g_text, 13)})
        for og in op_geoms:
            x2 = max(x2, x1 + 14 + int(og["g_w"]) + 28)
        return {"x1": x1, "x2": x2, "y1": y1, "y2": y2, "plw": plw, "ops": op_geoms}

    def _crosses_inner_lifeline(self, box, m) -> bool:
        """标签字框是否压着中间参与者(既不是发方也不是收方)的生命线。"""
        return any(a["id"] not in (m["from"], m["to"]) and box[0] < self.ax[a["id"]] < box[2]
                   for a in self.d["actors"])

    def _mask_fill(self, box) -> str:
        """底板颜色:白色(假定查看器背景为白);落在分组框里时取分组框叠色后的颜色,免得露出一块白斑。"""
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for f in self.d.get("frames", []):
            fg = self._frame_geom(f)
            if fg["x1"] <= cx <= fg["x2"] and fg["y1"] <= cy <= fg["y2"]:
                return _over_white(FRAME_FILL, FRAME_FILL_OPACITY)
        return MASK_FILL

    def _emit_label(self, add, i, m, box, x, ly, ln, anchor, bold, color):
        """写一行标签文字;字框压到中间生命线时,先垫一块不透明底板(生命线在文字处断开)。"""
        if self._crosses_inner_lifeline(box, m):
            add(f'<rect data-graph-role="decoration" data-mask-of="m{i}" x="{box[0]:.1f}" y="{box[1]:.1f}" '
                f'width="{box[2] - box[0]:.1f}" height="{box[3] - box[1]:.1f}" fill="{self._mask_fill(box)}"/>')
        add(f'<text data-graph-role="label" data-graph-bounds="{box[0]:.1f} {box[1]:.1f} {box[2]:.1f} {box[3]:.1f}" '
            f'x="{x}" y="{ly}" font-size="{CFG["font_msg"]}" text-anchor="{anchor}" font-weight="{bold}" fill="{color}">{ln}</text>')

    def _check_label_geometry(self):
        """几何门:消息标签字框 ∩ 消息线 = ∅(净空≥4px),穿线即 FAIL;标签不得压自己两端参与者的生命线(净空≥4px)。"""
        msgs = self.d["messages"]
        head_bottom = CFG["head_y"] + self._sub_dy + CFG["head_h"]
        lifeline_end = self.msg_y[-1] + 50
        segs = []
        all_boxes = []
        for j, om in enumerate(msgs):
            yj = self.msg_y[j]
            if om["from"] == om["to"]:
                x = self.ax[om["from"]]
                segs.append((yj, x + 8, x + 8 + CFG["self_w"], j, "自环上沿"))
                segs.append((yj + CFG["self_h"], x + 12, x + 8 + CFG["self_w"], j, "自环下沿"))
            else:
                x1, x2 = self.ax[om["from"]], self.ax[om["to"]]
                segs.append((yj, min(x1, x2) + 6, max(x1, x2) - 6, j, "消息线"))
        for i, m in enumerate(msgs):
            ls = self._lines(m)
            if not ls:
                continue
            ys = self._msg_label_ys(self.msg_y[i], m, ls)
            if m["from"] == m["to"]:
                lx0 = self.ax[m["from"]] + 8 + CFG["self_w"] + 14
                boxes = [(lx0, ly - 11, lx0 + text_width(ln, CFG["font_msg"]), ly + 4)
                         for ly, ln in zip(ys, ls)]
            else:
                mid = (self.ax[m["from"]] + self.ax[m["to"]]) // 2
                boxes = [(mid - text_width(ln, CFG["font_msg"]) / 2, ly - 11,
                          mid + text_width(ln, CFG["font_msg"]) / 2, ly + 4)
                         for ly, ln in zip(ys, ls)]
            all_boxes.append((i, m, ls, boxes))
            for (bx1, by1, bx2, by2), ln in zip(boxes, ls):
                for (jy, jx1, jx2, j, kind) in segs:
                    if jy + 4 >= by1 and jy - 4 <= by2 and jx1 - 4 <= bx2 and jx2 + 4 >= bx1:
                        self.errors.append(f"label-line: 消息{i+1} 标签『{ln}』与消息{j+1}{kind}相交(净空<4px)")
                # 只查这条消息自己的两个参与者(中间参与者的生命线由渲染时的标签底板遮住);一个标签只报一条
                own = [a["id"] for a in self.d["actors"] if a["id"] in (m["from"], m["to"])
                       and bx1 + 4 < self.ax[a["id"]] < bx2 - 4]
                if own and by2 > head_bottom and by1 < lifeline_end:
                    span = abs(self.ax[m["from"]] - self.ax[m["to"]])
                    self.errors.append(f"label-lifeline: 消息{i+1} 标签『{ln}』宽 {bx2 - bx1:.0f}px,超过两端参与者的间距 {span}px,"
                                       f"压住了自己参与者的生命线({'、'.join(own)});请缩短标签或拆成多行")
        # label-label:相邻消息标签块字框 x 重叠时垂直净空 ≥ clear_block
        cb = CFG["clear_block"]
        for a_idx in range(len(all_boxes)):
            i, _, _, boxes_i = all_boxes[a_idx]
            for b_idx in range(a_idx + 1, len(all_boxes)):
                j, _, _, boxes_j = all_boxes[b_idx]
                for (ax1, ay1, ax2, ay2) in boxes_i:
                    for (bx1, by1, bx2, by2) in boxes_j:
                        if ax1 < bx2 and bx1 < ax2:  # x 重叠才约束垂直净空
                            gap = max(ay1 - by2, by1 - ay2)
                            if gap < cb:
                                self.errors.append(f"label-label: 消息{i+1} 与消息{j+1} 标签字框净空 {max(0, gap)}px < {cb}px")
        # label-frame:标签字框 ∩ pentagon/guard 字框 = ∅(净空 < clear_frame_head/clear_guard 报)
        for f in self.d.get("frames", []):
            fg = self._frame_geom(f)
            px1, py1, px2 = fg["x1"], fg["y1"], fg["x1"] + fg["plw"]
            pbox = (px1, py1, px2, py1 + 28 + 4)  # pentagon 块+descent
            cfh = CFG["clear_frame_head"]
            cg = CFG["clear_guard"]
            for i, m, ls, boxes in all_boxes:
                for (bx1, by1, bx2, by2), ln in zip(boxes, ls):
                    if bx1 < pbox[2] + cfh and pbox[0] - cfh < bx2 and by1 < pbox[3] + cfh and pbox[1] - cfh < by2:
                        self.errors.append(f"label-frame: 消息{i+1} 标签『{ln}』压 pentagon 『{f['label']}』(净空<{cfh}px)")
                    for og in fg["ops"]:
                        gb = (fg["x1"] + 14, og["g_y"] - 11, fg["x1"] + 14 + og["g_w"], og["g_y"] + 4)
                        if bx1 < gb[2] + cg and gb[0] - cg < bx2 and by1 < gb[3] + cg and gb[1] - cg < by2:
                            self.errors.append(f"label-frame: 消息{i+1} 标签『{ln}』压 operand guard 『{og['g_text']}』(净空<{cg}px)")

    def layout(self):
        msgs = self.d["messages"]
        # frame 布局让位:首消息前置(40 基础 + 上一条多行自环标签高度感知)+ 末消息后置 80
        pad = [0] * (len(msgs) + 1)
        for f in self.d.get("frames", []):
            if 0 <= f["from_msg"] < len(msgs):
                # pentagon 顶 = msg_y - head;前置让位闭式:顶距上一块字框底 ≥ clear_block
                fh = self._frame_head(f)
                pad[f["from_msg"]] = max(pad[f["from_msg"]], fh - max(0, self._label_top_above(msgs[f["from_msg"]])))
            if 0 <= f["to_msg"] + 1 <= len(msgs):
                pad[f["to_msg"] + 1] = max(pad[f["to_msg"] + 1], 80)
        self.msg_y = []
        self._sub_lines = wrap_subtitle(self.d["subtitle"], self.W - 48, CFG["font_sub"]) if self.d.get("subtitle") else []
        self._sub_dy = max(0, len(self._sub_lines) - 1) * 19
        ops_start = {op["from_msg"] for f in self.d.get("frames", [])
                     for op in (f.get("operands") or [])[1:]}
        y = CFG["msg_y0"] + self._sub_dy
        for i in range(len(msgs)):
            y += pad[i]
            self.msg_y.append(y)
            if i + 1 < len(msgs):
                y += self._gap(msgs[i], msgs[i + 1], 28 if (i + 1) in ops_start else 0)
        notes_h = 0
        for n in self.d.get("notes", []):
            txt = n["text"] if isinstance(n, dict) else n
            nl = len(wrap_subtitle(txt, self.W - 300, 15))
            notes_h += max(30, nl * 22 + 14) + 10
        self.H = self.msg_y[-1] + 90 + notes_h if msgs else CFG["msg_y0"] + 200
        for i, m in enumerate(msgs):
            m.setdefault("sem", "sync")
            if m["from"] not in self.ax or m["to"] not in self.ax:
                self.errors.append(f"dangling: 消息{i+1} 引用不存在的参与者 {m['from']}->{m['to']}")
            # 自动断行(标点智能断);断不动才报错
            if not isinstance(m.get("label"), list) and m.get("label"):
                limit = 480 if m["from"] == m["to"] else self.W - 80
                wrapped = autowrap(m["label"], limit, CFG["font_msg"])
                if wrapped:
                    m["label"] = wrapped
            for ln in self._lines(m):
                lw = text_width(ln, CFG["font_msg"])
                if m["from"] == m["to"]:
                    if lw > 480:
                        self.errors.append(f"text-fit: 消息{i+1} 自环行宽 {int(lw)}px 超 480且无法自动断行,请手动拆多行: {ln}")
                    if self.ax[m["from"]] + 8 + CFG["self_w"] + 14 + lw > self.W - 20:
                        self.errors.append(f"text-fit: 消息{i+1} 自环标签行溢出画布: {ln}")
                elif lw > self.W - 40:
                    self.errors.append(f"text-fit: 消息{i+1} 标签超画布: {ln}")
        for f in self.d.get("frames", []):
            if f["to_msg"] >= len(msgs) or f["from_msg"] >= len(msgs):
                self.errors.append(f"frame 范围越界: {f['label']}")
                continue
            ops = f.get("operands") or []
            prev_to = -1
            for op in ops:
                if not (0 <= op["from_msg"] <= op["to_msg"] < len(msgs)) or op["from_msg"] <= prev_to:
                    self.errors.append(f"operand 范围越界或重叠: {op['guard']}")
                prev_to = op["to_msg"]
                if not op.get("guard", "").strip():
                    self.errors.append("operand guard 为空")
                if not (f["from_msg"] <= op["from_msg"] and op["to_msg"] <= f["to_msg"]):
                    self.errors.append(f"operand 超出 frame 范围: {op['guard']}")
        self._check_label_geometry()

    def render(self):
        W, H = self.W, self.H
        L = []; add = L.append
        add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
        used = {m.get("sem", "sync") for m in self.d["messages"]}
        used |= {a.get("sem", "existing") for a in self.d["actors"]}
        add("<defs>")
        for s in sorted(used):
            c = EDGE_SEM.get(s, NODE_SEM.get(s, {})).get("stroke", "#37474F")
            add(f'<marker id="m{s}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{c}"/></marker>')
        add("</defs>")
        add(f'<rect data-graph-role="background" x="0" y="0" width="{W}" height="60" fill="#ECEFF1"/>')
        add(f'<text x="{W//2}" y="30" font-size="{CFG["font_title"]}" text-anchor="middle" font-weight="bold" fill="#1A237E">{self.d["title"]}</text>')
        if self.d.get("subtitle"):
            for i, ln in enumerate(self._sub_lines):
                add(f'<text x="{W//2}" y="{52 + i * 19}" font-size="{CFG["font_sub"]}" text-anchor="middle" fill="#546E7A">{ln}</text>')
        # 参与者头框 + 生命线
        lifeline_end = self.msg_y[-1] + 50 if self.d["messages"] else CFG["msg_y0"]
        for a in self.d["actors"]:
            x = self.ax[a["id"]]
            hw = self.head_w[a["id"]]
            sem = NODE_SEM[a.get("sem", "existing")]
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem.get("dash") else ""
            # 参与者标成节点(形状取生命线),生命线标成装饰并带归属:供 finalize 的几何契约门解析
            add(f'<rect data-graph-role="node" data-node-id="{svg_attr(a["id"])}" data-shape="lifeline" x="{x - hw//2}" y="{CFG["head_y"] + self._sub_dy}" width="{hw}" height="{CFG["head_h"]}" rx="8" fill="{sem["fill"]}" stroke="{sem["stroke"]}" stroke-width="2"{dash}/>')
            add(f'<text x="{x}" y="{CFG["head_y"] + self._sub_dy + 30}" font-size="{CFG["font_actor"]}" text-anchor="middle" font-weight="bold" fill="{sem["text"]}">{a["label"][0]}</text>')
            add(f'<line data-graph-role="decoration" data-lifeline-of="{svg_attr(a["id"])}" x1="{x}" y1="{CFG["head_y"] + self._sub_dy + CFG["head_h"]}" x2="{x}" y2="{lifeline_end}" stroke="#90A4AE" stroke-width="1.5" stroke-dasharray="4,4"/>')
        # frames(alt/opt):pentagon 操作符标签块(独立头部,不与首消息重叠);边界=框内全部元素 bbox(含标签)
        for f in self.d.get("frames", []):
            fg = self._frame_geom(f)
            x1, x2, y1, y2, plw = fg["x1"], fg["x2"], fg["y1"], fg["y2"], fg["plw"]
            add(f'<rect data-graph-role="decoration" x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" rx="6" fill="{FRAME_FILL}" fill-opacity="{FRAME_FILL_OPACITY}" stroke="#F9A825" stroke-width="1.6" stroke-dasharray="6,4"/>')
            ph = CFG["pentagon_h"]
            add(f'<polygon points="{x1},{y1} {x1+plw-12},{y1} {x1+plw},{y1+14} {x1+plw},{y1+ph} {x1},{y1+ph}" fill="#F9A825" fill-opacity="0.85" stroke="#F9A825" stroke-width="1"/>')
            add(f'<text x="{x1+14}" y="{y1+19}" font-size="14" font-weight="bold" fill="#4E342E">{f["label"]}</text>')
            # operands(UML 交互操作数):guard 左上 [条件],段间横贯虚线分隔
            for oi, og in enumerate(fg["ops"]):
                if oi:
                    add(f'<line x1="{x1}" y1="{og["sep_y"]:.0f}" x2="{x2}" y2="{og["sep_y"]:.0f}" stroke="#F9A825" stroke-width="1.2" stroke-dasharray="6,4"/>')
                add(f'<text x="{x1+14}" y="{og["g_y"]:.0f}" font-size="13" font-weight="bold" fill="#4E342E">{og["g_text"]}</text>')
        # 消息
        for i, m in enumerate(self.d["messages"]):
            y = self.msg_y[i]
            sem = EDGE_SEM[m["sem"]]
            dash = f' stroke-dasharray="{sem["dash"]}"' if sem["dash"] else ""
            if m["from"] == m["to"]:  # 自环(标签多行右侧跟随动作,不挪位)
                x = self.ax[m["from"]]
                loop_pts = [(x + 8, y), (x + 8 + CFG["self_w"], y), (x + 8 + CFG["self_w"], y + CFG["self_h"]), (x + 12, y + CFG["self_h"])]
                add(f'<path data-graph-role="edge" data-edge-id="m{i}" data-source="{svg_attr(m["from"])}" data-target="{svg_attr(m["to"])}" d="{rounded_path(loop_pts)}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{m["sem"]})"/>')
                lines = self._lines(m)
                if lines:
                    bold = "bold" if m["sem"].startswith("changed") or m["sem"] == "decision" else "normal"
                    lx0 = x + 8 + CFG["self_w"] + 14
                    for ly, ln in zip(self._msg_label_ys(y, m, lines), lines):
                        bw = text_width(ln, CFG["font_msg"])
                        self._emit_label(add, i, m, (lx0, ly - 11, lx0 + bw, ly + 4), lx0, ly, ln, "start", bold, sem["stroke"])
            else:
                x1, x2 = self.ax[m["from"]], self.ax[m["to"]]
                sx, ex = (x1 + 6, x2 - 6) if x2 > x1 else (x1 - 6, x2 + 6)
                add(f'<path data-graph-role="edge" data-edge-id="m{i}" data-source="{svg_attr(m["from"])}" data-target="{svg_attr(m["to"])}" d="M {sx} {y} L {ex} {y}" fill="none" stroke="{sem["stroke"]}" stroke-width="{sem["width"]}"{dash} marker-end="url(#m{m["sem"]})"/>')
                if m.get("label"):
                    mid = (sx + ex) // 2
                    anchor = "middle"
                    lines = self._lines(m)
                    bold = "bold" if m["sem"].startswith("changed") else "normal"
                    for ly, ln in zip(self._msg_label_ys(y, m, lines), lines):
                        bw = text_width(ln, CFG["font_msg"])
                        self._emit_label(add, i, m, (mid - bw / 2, ly - 11, mid + bw / 2, ly + 4), mid, ly, ln, anchor, bold, sem["stroke"])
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
        card_x, card_w = 90, W - 180
        ny = lifeline_end + 26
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
    ap = argparse.ArgumentParser(description="时序图渲染器")
    ap.add_argument("input"); ap.add_argument("output")
    ap.add_argument("--layout-dump", default=None)
    args = ap.parse_args()
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")
    try:
        d = json.load(open(args.input, encoding="utf-8"))
    except Exception as ex:
        sys.stderr.write(f"错误: {ex}\n修复: 检查 JSON 语法与路径\n"); sys.exit(2)
    r = SeqRenderer(d); r.layout()
    if r.errors:
        sys.stderr.write("VALIDATION FAILED:\n" + "\n".join(f" - {e}" for e in r.errors) + "\n"); sys.exit(1)
    open(args.output, "w", encoding="utf-8").write(r.render())
    if getattr(args, "layout_dump", None):
        dump = {"actors": {a["id"]: {"x": r.ax[a["id"]] - r.head_w[a["id"]] / 2, "w": r.head_w[a["id"]]} for a in d["actors"]},
                "msg_y": list(r.msg_y)}
        with open(args.layout_dump, "w", encoding="utf-8") as f:
            json.dump(dump, f, ensure_ascii=False, indent=1)
    print(f"OK {args.output}  canvas={r.W}x{r.H}  actors={len(d['actors'])} messages={len(d['messages'])}")

if __name__ == "__main__":
    main()
