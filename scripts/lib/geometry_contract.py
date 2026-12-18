#!/usr/bin/env python3
"""几何契约库(渲染器与 finalize 共用):最终几何的硬规则、软指标与修复阶梯。

它是 finalize 里独立的一道门:渲染器走线后先自查自修(每条连线最多 2 次,只动连线),
finalize 再从最终 SVG 复核一遍(只查不修,不信任渲染器的自述)。

公开接口:
  Shape / GNode / GEdge / GContainer / GeometryModel   模型
  check(model) -> Report                               全图检查:硬规则诊断 + 软指标
  gate(svg_text, diagram_type, expect, want_labels=None) -> (是否通过, 诊断, 软指标)  几何契约门入口(finalize / regression 共用);want_labels 是输入里带标签的连线数,给了就先核对标签标记齐全
  declared_counts(diagram_type, data) -> (节点数, 连线数) 输入 JSON 声明的规模,供 gate 核对标记齐全
  declared_labels(diagram_type, data) -> int         输入 JSON 里带标签的连线数,供 gate 核对标签标记齐全
  check_edge(model, edge, pts=None) -> list[dict]      单条连线的边级硬规则(含与所有其他连线的互扰)
  repair_edge(model, edge, attempt) -> list[Pt] | None 第 attempt 种走法的候选(1 贴身 / 2 外围);自环没有走法,恒为 None
  repair_all(model) -> dict                            渲染器侧修复循环,就地更新 edge.pts(edge.locked 的连线不参与)
  fireworks_compatible(model, pts) -> bool             折线是否与 fireworks 的碰撞检查兼容(不进入任何节点的外接矩形)
  from_svg(svg_text, diagram_type) -> GeometryModel    从最终 SVG 解析(只认标记,不做猜测)
  make_shape(kind, box) / parse_path_vertices(d) / svg_attr(value)

确定性:无随机;连线、节点一律按定义顺序遍历。
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

Pt = tuple[float, float]
Box = tuple[float, float, float, float]  # (x, y, w, h)

# ---------- 容差(依据既有留白约定;不许为通过某张图而放宽) ----------
ORTH_TOL = 0.5          # G-ORTH:线段判为水平 / 竖直的容差
ANCHOR_TOL = 6.5        # G-ANCHOR:端点离轮廓的上限(判定菱形出边离右顶点 6px、时序消息离生命线 6px)
SELF_MSG_TOL = 12.5     # S-LIFELINE:时序图自消息(起点离生命线 8px、终点 12px)
CLEAR_STEP = 4.0        # G-CLEAR:沿线取样步长
END_SKIP = 8.0          # G-CLEAR:离自身端点这段距离内不判穿节点
OVERLAP_TOL = 1.0       # G-NOOVERLAP:外框重叠超过这个像素数才算重叠
EDGE_MIN_OVERLAP = 2.0  # G-EDGE:共线重叠达到这个长度才算违规
EDGE_TOL = 3.0          # G-EDGE:箭头堆叠 / 搭接在别的连线上的距离
EDGE_TEE_MARGIN = 6.0   # G-EDGE:搭接点离对方线段端点至少这么远,才算落在"线段内部"
CONTAINER_TOL = 2.0     # A-BOUND:骑界容差
LABEL_CLEARANCE = 2.0   # L-*:标签字框与节点、连线、别的标签至少相距这么多(与 fireworks 的构图检查同口径;渲染器按 3px 放)
SHRINK = {"rect": 2.0, "bar": 2.0, "note": 2.0, "diamond": 12.0, "circle": 2.0, "cylinder": 2.0}
EDGE_RULES = ("G-ORTH", "G-ANCHOR", "G-CLEAR", "G-EDGE")  # 边级规则:能靠换走法修复

HINT_RENDERER = "这是渲染器的走线缺陷,改图无效,请上报"
HINT_SEQUENCE = "时序图没有走线自由度,这是渲染器的缺陷,改图无效,请上报"
HINT_JSON = "自动修复只动连线、不动节点;请缩短标签、减少节点,或调整泳道 / 阶段 / 分层声明"
HINT_CLEAR_OTHER = "连线避不开这个节点:若它的位置可以调整(便签可以换个地方放),先改图再重跑;调整不了或仍不过,属于渲染器的走线缺陷,请上报"
HINT_EXPLICIT = "这条连线按输入里显式声明的 entry_side 走线,自动修复不改动显式声明的进入面;" \
                "渲染器对这条走法有缺陷——请去掉 entry_side 声明,或调整这两个节点的位置"
HINT_LABEL = "渲染器放这个标签时与这道门的判断不一致,或渲染器、时序图自身有缺陷;请如实报告并上报(改 JSON 解决不了)"
HINT_LMARK = "渲染器没有给连线标签打标记,请上报(缺标记的标签这道门查不到,所以不让它空转通过)"

_NUM = r"-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"
_NUM_RE = re.compile(_NUM)
_TOK_RE = re.compile(r"[A-Za-z]|" + _NUM)
_ARITY = {"M": 2, "L": 2, "Q": 4, "A": 7}  # 每个路径命令后面跟几个数


def svg_attr(value) -> str:
    """data-* 属性值转义(节点 id 来自输入 JSON,不得破坏 SVG 结构)。"""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _seg_dist(p: Pt, a: Pt, b: Pt) -> float:
    """点到线段 ab 的距离。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _enters_box(a: Pt, b: Pt, left: float, top: float, right: float, bottom: float, epsilon: float = 1e-5) -> bool:
    """线段 ab 是否有一段进入矩形内部。

    逐行照搬 fireworks 校验器的 segment_hits_bounds(连 epsilon 也一样):贴在边线上、只在端点碰一下都不算。
    "与 fireworks 同口径"就得连这 1e-5 都相同——放宽成 0.5px 时,离圆弧最高点不到 0.5px 的端点这里放行、那里判碰撞。
    """
    left, right, top, bottom = left + epsilon, right - epsilon, top + epsilon, bottom - epsilon
    if left >= right or top >= bottom:
        return False
    dx, dy = b[0] - a[0], b[1] - a[1]
    low, high = 0.0, 1.0
    for p, q in ((-dx, a[0] - left), (dx, right - a[0]), (-dy, a[1] - top), (dy, bottom - a[1])):
        if abs(p) < epsilon:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            low = max(low, r)
        else:
            high = min(high, r)
        if low > high:
            return False
    return high - low > epsilon and high > epsilon and low < 1 - epsilon


def _simplify(pts: list[Pt]) -> list[Pt]:
    """去掉零长度段与共线的中间点,只留真正的拐点(渲染器折线与 SVG 解析结果归一)。"""
    out: list[Pt] = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-9:
            out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
        if abs(cross) <= 1e-9 and dot > 0:
            del out[i]
        else:
            i += 1
    return out


def _axis(a: Pt, b: Pt) -> str:
    """线段方向:"v" 竖直 / "h" 水平 / "" 其他(斜线或零长度)。"""
    if abs(a[0] - b[0]) <= ORTH_TOL and abs(a[1] - b[1]) > ORTH_TOL:
        return "v"
    if abs(a[1] - b[1]) <= ORTH_TOL and abs(a[0] - b[0]) > ORTH_TOL:
        return "h"
    return ""


def parse_path_vertices(d: str) -> list[Pt]:
    """SVG path(绝对坐标的 M / L / Q / A / Z)→ 折线顶点;圆角 Q 的控制点就是原拐点。

    只认本技能渲染器会输出的写法。遇到别的命令(小写相对坐标、H / V / C 等)、残缺的参数或无法识别的字符,
    抛 ValueError——宁可报"解析不了",也不静默忽略一段路径。
    """
    toks = _TOK_RE.findall(d)
    if "".join(toks) != re.sub(r"[\s,]", "", d):
        raise ValueError("路径 d 里有无法识别的字符")
    verts: list[Pt] = []
    op, i = "", 0
    while i < len(toks):
        if toks[i].isalpha():
            op = "Z" if toks[i] in "Zz" else toks[i]
            if op != "Z" and op not in _ARITY:
                raise ValueError(f"路径命令 {toks[i]!r} 不在契约库的支持范围(只认绝对坐标的 M / L / Q / A / Z)")
            i += 1
            if op == "Z":
                continue
        elif op in ("", "Z"):
            raise ValueError("路径 d 的坐标出现在命令之前")
        n = _ARITY[op]
        if i + n > len(toks) or any(t.isalpha() for t in toks[i:i + n]):
            raise ValueError(f"路径命令 {op} 的参数不足或不是数字")
        nums = [float(t) for t in toks[i:i + n]]
        i += n
        if op in ("M", "L"):
            verts.append((nums[0], nums[1]))
            op = "L"  # 省略命令的后续坐标对,按 SVG 规范算 L
        elif op == "Q":
            verts += [(nums[0], nums[1]), (nums[2], nums[3])]
        else:
            verts.append((nums[5], nums[6]))  # A:半径、旋转、两个标志之后才是终点
    return verts


class Shape:
    """节点轮廓。kind 取 rect / bar / note / diamond / circle / cylinder / lifeline。

    每种形状提供:outline_dist(p) 点到轮廓的距离;inside(p, shrink) 点是否进入内缩后的内部;
    port(side, c) 轮廓上指定坐标处的附着点(top/bottom 按 x, left/right 按 y),超出跨度返回 None。
    """

    def __init__(self, kind: str, box: Box, center: Pt | None = None, radius: float = 0.0,
                 bulge: float = 0.0, span: tuple[float, float] = (0.0, 0.0)):
        self.kind, self.box = kind, tuple(float(v) for v in box)
        self.center, self.radius, self.bulge, self.span = center, radius, bulge, span
        self.edges: list[tuple[Pt, Pt]] = []
        x, y, w, h = self.box
        if kind == "diamond":
            cx, cy = x + w / 2, y + h / 2
            pts = [(cx, y), (x + w, cy), (cx, y + h), (x, cy)]
            self.edges = list(zip(pts, pts[1:] + pts[:1]))
        elif kind in ("rect", "bar", "note"):
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            self.edges = list(zip(pts, pts[1:] + pts[:1]))

    @classmethod
    def rect(cls, x, y, w, h, kind: str = "rect") -> "Shape":
        return cls(kind, (x, y, w, h))

    @classmethod
    def diamond(cls, x, y, w, h) -> "Shape":
        return cls("diamond", (x, y, w, h))

    @classmethod
    def circle(cls, cx, cy, r) -> "Shape":
        return cls("circle", (cx - r, cy - r, 2 * r, 2 * r), center=(float(cx), float(cy)), radius=float(r))

    @classmethod
    def cylinder(cls, x, y, w, h, bulge) -> "Shape":
        """圆柱:外框的上下各有一个椭圆半径 bulge 的圆鼓(数据库)。"""
        return cls("cylinder", (x, y, w, h), bulge=float(bulge))

    @classmethod
    def lifeline(cls, x, y1, y2) -> "Shape":
        """时序图生命线:一条竖直线段;只供端点附着,不作为障碍物。"""
        return cls("lifeline", (x, y1, 0.0, y2 - y1), center=(float(x), float(y1)), span=(float(y1), float(y2)))

    @property
    def cx(self) -> float:
        return self.box[0] + self.box[2] / 2

    @property
    def cy(self) -> float:
        return self.box[1] + self.box[3] / 2

    def _outline(self) -> list[tuple[Pt, Pt]]:
        """圆柱轮廓折线:上下两个半椭圆各 16 段,加左右两条竖边。"""
        x, y, w, h = self.box
        el, cx = self.bulge, x + w / 2
        top = [(cx - w / 2 * math.cos(k * math.pi / 16), y + el - el * math.sin(k * math.pi / 16)) for k in range(17)]
        bot = [(cx + w / 2 * math.cos(k * math.pi / 16), y + h - el + el * math.sin(k * math.pi / 16)) for k in range(17)]
        poly = top + bot
        return list(zip(poly, poly[1:])) + [((x, y + h - el), (x, y + el))]

    def outline_dist(self, p: Pt) -> float:
        if self.kind == "lifeline":
            return _seg_dist(p, (self.center[0], self.span[0]), (self.center[0], self.span[1]))
        if self.kind == "circle":
            return abs(math.hypot(p[0] - self.center[0], p[1] - self.center[1]) - self.radius)
        if self.kind == "cylinder":
            return min(_seg_dist(p, a, b) for a, b in self._outline())
        return min(_seg_dist(p, a, b) for a, b in self.edges)

    def inside(self, p: Pt, shrink: float) -> bool:
        x, y, w, h = self.box
        px, py = p
        if self.kind == "lifeline":
            return False
        if self.kind == "circle":
            return math.hypot(px - self.center[0], py - self.center[1]) < self.radius - shrink
        if self.kind == "diamond":  # 内部判定按半宽高;内缩后没有内部(宽或高不超过两倍内缩量)就不算进入
            rx, ry = w / 2 - shrink, h / 2 - shrink
            return rx > 0 and ry > 0 and abs(px - self.cx) / rx + abs(py - self.cy) / ry < 1
        if self.kind == "cylinder":
            el = self.bulge
            rx, ry = w / 2 - shrink, el - shrink
            if rx <= 0 or ry <= 0:
                return False
            if py < y + el:  # 顶部圆鼓
                return ((px - self.cx) / rx) ** 2 + ((py - (y + el)) / ry) ** 2 < 1
            if py > y + h - el:  # 底部圆鼓
                return ((px - self.cx) / rx) ** 2 + ((py - (y + h - el)) / ry) ** 2 < 1
            return x + shrink < px < x + w - shrink
        return x + shrink < px < x + w - shrink and y + shrink < py < y + h - shrink

    def port(self, side: str, c: float) -> Pt | None:
        x, y, w, h = self.box
        if self.kind == "lifeline":
            return None
        if self.kind == "circle":
            cx, cy, r = self.center[0], self.center[1], self.radius
            d = c - (cx if side in ("top", "bottom") else cy)
            if abs(d) >= r:
                return None
            off = math.sqrt(r * r - d * d)
            if side == "top":
                return (c, cy - off)
            if side == "bottom":
                return (c, cy + off)
            return (cx - off if side == "left" else cx + off, c)
        if self.kind == "diamond":
            vertical = side in ("top", "bottom")
            half, d = (w, abs(c - self.cx)) if vertical else (h, abs(c - self.cy))
            if d >= half / 2:
                return None
            sign = 1 if side in ("bottom", "right") else -1
            return (c, self.cy + sign * h / 2 * (1 - d / (w / 2))) if vertical else (self.cx + sign * w / 2 * (1 - d / (h / 2)), c)
        if self.kind == "cylinder":
            el = self.bulge
            if side in ("top", "bottom"):
                d = c - self.cx
                if abs(d) >= w / 2:
                    return None
                off = el * math.sqrt(1 - (d / (w / 2)) ** 2)
                return (c, y + el - off) if side == "top" else (c, y + h - el + off)
            if not y + el <= c <= y + h - el:  # 左右只认中间的直边段
                return None
            return (x, c) if side == "left" else (x + w, c)
        if side in ("top", "bottom"):
            if not x <= c <= x + w:
                return None
            return (c, y if side == "top" else y + h)
        if not y <= c <= y + h:
            return None
        return (x, c) if side == "left" else (x + w, c)


def make_shape(kind: str, box: Box) -> Shape:
    """按形状种类从外框造轮廓(圆、圆柱、生命线用各自的工厂方法)。"""
    if kind == "diamond":
        return Shape.diamond(*box)
    return Shape.rect(*box, kind=kind if kind in ("rect", "bar", "note") else "rect")


class GNode:
    def __init__(self, nid: str, shape: Shape, note: bool = False):
        self.id, self.shape, self.note = nid, shape, note


class GEdge:
    def __init__(self, eid: str, source: str, target: str, pts: list[Pt]):
        self.id, self.source, self.target, self.pts = eid, source, target, pts
        self.index = -1  # 在 model.edges 里的定义序,由 GeometryModel.add_edge 赋值
        self.locked = False  # 输入里显式声明了进入面的连线:不参与自动修复,违规由几何契约门连同声明一起报出

    @property
    def name(self) -> str:
        return f"{self.source}->{self.target}"


class GContainer:
    def __init__(self, cid: str, box: Box):
        self.id, self.box = cid, tuple(float(v) for v in box)


class GLabel:
    def __init__(self, text: str, frame: Box, edge: str | None):
        self.text, self.frame, self.edge = text, frame, edge  # frame: (左, 上, 右, 下);edge: 所属连线 id(时序图没有)


class Report:
    def __init__(self):
        self.diagnostics: list[dict] = []
        self.soft = {"crossings": 0, "bends": 0, "max_bends_per_edge": 0, "labels_on_border": 0}


class GeometryModel:
    def __init__(self, diagram_type: str, canvas: tuple[float, float] | None = None):
        self.diagram_type = diagram_type
        self.nodes: dict[str, GNode] = {}
        self.edges: list[GEdge] = []
        self.containers: list[GContainer] = []
        self.canvas = canvas    # (宽, 高);给了就要求修复候选不出画布
        self.near_route = None  # 渲染器登记的贴身走法:f(model, edge) -> list[Pt] | None
        self.outer_used = 0     # 已被接受的外围走法条数(通道按序递增)
        self.labels: list[GLabel] = []  # 连线标签:只有从 SVG 解析的模型里才有(渲染器侧的模型不装)

    def add_node(self, node: GNode) -> GNode:
        self.nodes[node.id] = node
        return node

    def add_edge(self, edge: GEdge) -> GEdge:
        edge.index = len(self.edges)
        self.edges.append(edge)
        return edge

    def add_container(self, container: GContainer) -> GContainer:
        self.containers.append(container)
        return container


# ---------- 诊断 ----------

def _diag(rule: str, element: dict, location, message: str, hint: str, fixable: str) -> dict:
    return {"rule": rule, "severity": "hard", "element": element,
            "location": [round(float(location[0]), 1), round(float(location[1]), 1)] if location else None,
            "message": message, "hint": hint, "fixable": fixable}


def _edge_elem(edge: GEdge, other: GEdge | None = None) -> dict:
    el = {"edge": edge.name, "source": edge.source, "target": edge.target}
    if other is not None:
        el["other"] = other.name
    return el


# ---------- 边级规则 ----------

def _orth(edge: GEdge, pts: list[Pt]) -> list[dict]:
    return [_diag("G-ORTH", _edge_elem(edge), a,
                  f"连线 {edge.name} 是斜线 ({a[0]:.0f},{a[1]:.0f})→({b[0]:.0f},{b[1]:.0f})", HINT_RENDERER, "renderer")
            for a, b in zip(pts, pts[1:]) if abs(a[0] - b[0]) > ORTH_TOL and abs(a[1] - b[1]) > ORTH_TOL]


def _anchor(model: GeometryModel, edge: GEdge, pts: list[Pt]) -> list[dict]:
    out = []
    for p, nid, what, whose in ((pts[0], edge.source, "起点", "源"), (pts[-1], edge.target, "终点", "目标")):
        node = model.nodes.get(nid)
        if node is None:
            out.append(_diag("G-ANCHOR", _edge_elem(edge), p,
                             f"连线 {edge.name} 的{what}找不到{whose}节点 {nid}(SVG 标记不一致)", HINT_RENDERER, "renderer"))
            continue
        if node.shape.kind == "lifeline":
            continue  # 时序图的端点规则由 S-LIFELINE 承担
        gap = node.shape.outline_dist(p)
        if gap > ANCHOR_TOL:
            out.append(_diag("G-ANCHOR", _edge_elem(edge), p,
                             f"连线 {edge.name} 的{what} ({p[0]:.0f},{p[1]:.0f}) 离{whose}节点 {nid} 的轮廓 {gap:.0f} 像素(上限 {ANCHOR_TOL})",
                             HINT_RENDERER, "renderer"))
    return out


def _enters(shape: Shape, a: Pt, b: Pt, shrink: float) -> bool:
    """线段 ab 是否进入轮廓内缩 shrink 后的内部。矩形类(含 12px 粗条)用区间相交判定,细条不漏检;其余沿线取样。"""
    x, y, w, h = shape.box
    if shape.kind in ("rect", "bar", "note") and (abs(a[0] - b[0]) <= 1e-9 or abs(a[1] - b[1]) <= 1e-9):
        if abs(a[0] - b[0]) <= 1e-9:  # 竖直段
            return (x + shrink < a[0] < x + w - shrink
                    and max(min(a[1], b[1]), y + shrink) < min(max(a[1], b[1]), y + h - shrink))
        return (y + shrink < a[1] < y + h - shrink
                and max(min(a[0], b[0]), x + shrink) < min(max(a[0], b[0]), x + w - shrink))
    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / CLEAR_STEP))
    return any(shape.inside((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n), shrink)
               for k in range(n + 1))


def _lerp(a: Pt, b: Pt, t: float) -> Pt:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _clear(model: GeometryModel, edge: GEdge, pts: list[Pt]) -> list[dict]:
    """连线不得进入任何节点的内部,包括它自己的起点、终点节点;离自身端点 8px 内豁免。"""
    out: list[dict] = []
    total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    walked, hit = 0.0, set()
    for a, b in zip(pts, pts[1:]):
        seg, base = math.dist(a, b), walked
        lo, hi = max(base, END_SKIP), min(base + seg, total - END_SKIP)
        walked = base + seg
        if hi <= lo:
            continue
        c, d = _lerp(a, b, (lo - base) / seg), _lerp(a, b, (hi - base) / seg)
        for nid, node in model.nodes.items():
            if nid in hit or node.shape.kind == "lifeline":
                continue
            if _enters(node.shape, c, d, SHRINK.get(node.shape.kind, 2.0)):
                hit.add(nid)
                if nid in (edge.source, edge.target):
                    rel, hint, fixable = f"它的{'起点' if nid == edge.source else '终点'}节点", HINT_RENDERER, "renderer"
                else:  # 挡路的是别的节点:挪开它(例如便签换个位置)可能就解决了,不能一口咬定"改图无效"
                    rel, hint, fixable = "节点", HINT_CLEAR_OTHER, "json"
                out.append(_diag("G-CLEAR", dict(_edge_elem(edge), node=nid), c, f"连线 {edge.name} 穿过{rel} {nid}", hint, fixable))
    return out


def _conflicts(model: GeometryModel, edge: GEdge, pts: list[Pt]) -> list[tuple]:
    """本连线与所有其他连线的互扰(对称):[(对方, 最大共线重叠, 箭头间距或 None, 是否搭接, 代表点)]。"""
    out = []
    for other in model.edges:
        if other is edge:
            continue
        opts = _simplify(other.pts)
        if len(opts) < 2:
            continue  # 对方解析不出坐标或是零长度:它自己会被报,不让它把别的连线也带崩
        overlap, where = 0.0, None
        for p, q in zip(pts, pts[1:]):
            for r, s in zip(opts, opts[1:]):
                ap, ao = _axis(p, q), _axis(r, s)
                if ap == "v" and ao == "v" and abs(p[0] - r[0]) <= ORTH_TOL:
                    lo, hi = max(min(p[1], q[1]), min(r[1], s[1])), min(max(p[1], q[1]), max(r[1], s[1]))
                    if hi - lo > overlap:
                        overlap, where = hi - lo, (p[0], (lo + hi) / 2)
                elif ap == "h" and ao == "h" and abs(p[1] - r[1]) <= ORTH_TOL:
                    lo, hi = max(min(p[0], q[0]), min(r[0], s[0])), min(max(p[0], q[0]), max(r[0], s[0]))
                    if hi - lo > overlap:
                        overlap, where = hi - lo, ((lo + hi) / 2, p[1])
        gap = math.dist(pts[-1], opts[-1])
        tee = (any(_seg_dist(pts[-1], r, s) <= EDGE_TOL and math.dist(pts[-1], r) > EDGE_TEE_MARGIN
                   and math.dist(pts[-1], s) > EDGE_TEE_MARGIN for r, s in zip(opts, opts[1:]))
               or any(_seg_dist(opts[-1], p, q) <= EDGE_TOL and math.dist(opts[-1], p) > EDGE_TEE_MARGIN
                      and math.dist(opts[-1], q) > EDGE_TEE_MARGIN for p, q in zip(pts, pts[1:])))
        if overlap >= EDGE_MIN_OVERLAP or gap <= EDGE_TOL or tee:
            out.append((other, overlap, gap if gap <= EDGE_TOL else None, tee, where or pts[-1]))
    return out


def _edge_rules(model: GeometryModel, edge: GEdge, pts: list[Pt], report_all: bool) -> list[dict]:
    """边级硬规则。report_all=False 时,连线互扰只归到定义顺序在后的那条连线上(每对只报一次)。"""
    if not pts:
        return [_diag("G-PARSE", _edge_elem(edge), None, f"连线 {edge.name} 的路径解析不出坐标", HINT_RENDERER, "renderer")]
    pts = _simplify(pts)
    if len(pts) < 2:  # 自环曾被"修复"成起点等于终点的折返,画出来是一条看不见的短线——这种线不许过
        return [_diag("G-ORTH", _edge_elem(edge), pts[0], f"连线 {edge.name} 是零长度(图上看不见这条线)", HINT_RENDERER, "renderer")]
    out = _orth(edge, pts) + _anchor(model, edge, pts) + _clear(model, edge, pts)
    for other, overlap, gap, tee, where in _conflicts(model, edge, pts):
        if not report_all and other.index >= edge.index:
            continue
        parts = []
        if overlap >= EDGE_MIN_OVERLAP:
            parts.append(f"共线重叠 {overlap:.0f} 像素")
        if gap is not None:
            parts.append(f"箭头落点相距 {gap:.0f} 像素")
        if tee:
            parts.append("箭头搭在对方的线段内部")
        out.append(_diag("G-EDGE", _edge_elem(edge, other), where,
                         f"连线 {edge.name} 与连线 {other.name} " + ",".join(parts), HINT_RENDERER, "renderer"))
    if edge.locked and out:  # 没参与自动修复,因为输入显式声明了进入面:问题多半出在这个声明上,改图能解决
        for diag in out:
            diag["hint"], diag["fixable"] = HINT_EXPLICIT, "json"
    return out


def check_edge(model: GeometryModel, edge: GEdge, pts: list[Pt] | None = None) -> list[dict]:
    """单条连线的边级硬规则(修复时对候选折线反复调用;pts 省略时用 edge.pts)。"""
    return _edge_rules(model, edge, edge.pts if pts is None else pts, report_all=True)


# ---------- 全图规则 ----------

def _inside(inner: Box, outer: Box, tol: float) -> bool:
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol
            and inner[0] + inner[2] <= outer[0] + outer[2] + tol and inner[1] + inner[3] <= outer[1] + outer[3] + tol)


def _node_overlaps(model: GeometryModel) -> list[dict]:
    out, items = [], [n for n in model.nodes.values() if n.shape.kind != "lifeline"]
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            ax, ay, aw, ah = a.shape.box
            bx, by, bw, bh = b.shape.box
            ox, oy = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
            if ox > OVERLAP_TOL and oy > OVERLAP_TOL:
                out.append(_diag("G-NOOVERLAP", {"node": a.id, "other": b.id}, (max(ax, bx) + ox / 2, max(ay, by) + oy / 2),
                                 f"节点 {a.id} 与节点 {b.id} 外框重叠 {ox:.0f}×{oy:.0f} 像素", HINT_JSON, "json"))
    return out


def _container_rules(model: GeometryModel) -> list[dict]:
    out = []
    for nid, node in model.nodes.items():
        if node.note or node.shape.kind == "lifeline":
            continue  # 泳道便签跨泳道:只当障碍物,豁免归属
        box = node.shape.box
        at = (box[0] + box[2] / 2, box[1] + box[3] / 2)
        if model.diagram_type == "swimlane":
            lanes = [c.id for c in model.containers if _inside(box, c.box, 0.0)]
            if len(lanes) != 1:
                touching = [c for c in model.containers if min(box[0] + box[2], c.box[0] + c.box[2]) > max(box[0], c.box[0])
                            and min(box[1] + box[3], c.box[1] + c.box[3]) > max(box[1], c.box[1])]
                if lanes:
                    what = f"同时落在 {len(lanes)} 条泳道内"
                elif touching:
                    what = f"横跨泳道边界,没有完整落在任何一条泳道内"
                else:
                    what = "不在任何泳道内"
                out.append(_diag("W-LANE", {"node": nid, "container": lanes[0] if lanes else None}, at,
                                 f"节点 {nid} {what}", HINT_JSON, "json"))
        elif model.diagram_type == "architecture":
            for c in model.containers:  # 相对每个边界:要么完全在内,要么完全在外,不骑界
                ox = min(box[0] + box[2], c.box[0] + c.box[2]) - max(box[0], c.box[0])
                oy = min(box[1] + box[3], c.box[1] + c.box[3]) - max(box[1], c.box[1])
                if ox > CONTAINER_TOL and oy > CONTAINER_TOL and not _inside(box, c.box, CONTAINER_TOL):
                    out.append(_diag("A-BOUND", {"node": nid, "container": c.id}, at,
                                     f"节点 {nid} 骑在边界 {c.id} 上(既不全在边界内,也不全在外)", HINT_JSON, "json"))
        elif model.diagram_type == "dataflow":
            owner = next((c for c in model.containers if c.box[0] <= at[0] <= c.box[0] + c.box[2]
                          and c.box[1] <= at[1] <= c.box[1] + c.box[3]), None)
            if owner is None:
                out.append(_diag("D-STAGE", {"node": nid, "container": None}, at, f"节点 {nid} 不在任何阶段带内", HINT_JSON, "json"))
            elif not _inside(box, owner.box, 0.0):
                out.append(_diag("D-STAGE", {"node": nid, "container": owner.id}, at,
                                 f"节点 {nid} 超出阶段带 {owner.id}", HINT_JSON, "json"))
    return out


def _sequence_rules(model: GeometryModel) -> list[dict]:
    out, prev_y = [], None
    for n, edge in enumerate(model.edges, 1):
        label = f"消息 {n}({edge.name})"
        pts = _simplify(edge.pts)
        if not pts:
            continue
        for p, actor, what in ((pts[0], edge.source, "起点"), (pts[-1], edge.target, "终点")):
            node = model.nodes.get(actor)
            line = node.shape if node is not None and node.shape.kind == "lifeline" else None
            if line is None:
                out.append(_diag("S-LIFELINE", _edge_elem(edge), p, f"{label} 的{what}找不到参与者 {actor} 的生命线",
                                 HINT_SEQUENCE, "renderer"))
                continue
            tol = SELF_MSG_TOL if edge.source == edge.target else ANCHOR_TOL
            off = abs(p[0] - line.center[0])
            if off > tol or not line.span[0] <= p[1] <= line.span[1]:
                out.append(_diag("S-LIFELINE", _edge_elem(edge), p,
                                 f"{label} 的{what} ({p[0]:.0f},{p[1]:.0f}) 没有落在参与者 {actor} 的生命线上"
                                 f"(x 偏离 {off:.0f} 像素,上限 {tol})", HINT_SEQUENCE, "renderer"))
        if prev_y is not None and pts[0][1] <= prev_y:
            out.append(_diag("S-ORDER", _edge_elem(edge), pts[0],
                             f"{label} 没有排在上一条消息之下(y={pts[0][1]:.0f},上一条 y={prev_y:.0f})", HINT_SEQUENCE, "renderer"))
        prev_y = pts[0][1]
    return out


def _crossings(polys: list[list[Pt]]) -> int:
    """两条连线的可见交叉次数:竖段 × 横段的严格内部交点;共线重叠、共享端点不算。"""
    n = 0
    for i, a in enumerate(polys):
        for b in polys[i + 1:]:
            for p, q in zip(a, a[1:]):
                for r, s in zip(b, b[1:]):
                    ap, ao = _axis(p, q), _axis(r, s)
                    if ap == "v" and ao == "h":
                        if (min(r[0], s[0]) + ORTH_TOL < p[0] < max(r[0], s[0]) - ORTH_TOL
                                and min(p[1], q[1]) + ORTH_TOL < r[1] < max(p[1], q[1]) - ORTH_TOL):
                            n += 1
                    elif ap == "h" and ao == "v":
                        if (min(p[0], q[0]) + ORTH_TOL < r[0] < max(p[0], q[0]) - ORTH_TOL
                                and min(r[1], s[1]) + ORTH_TOL < p[1] < max(r[1], s[1]) - ORTH_TOL):
                            n += 1
    return n


def _overlap(a, b) -> float:
    """两个 (左, 上, 右, 下) 框的相交面积;不相交为 0。"""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _grown(frame, d: float = LABEL_CLEARANCE):
    """(左, 上, 右, 下) 字框四边各外扩 d。"""
    return (frame[0] - d, frame[1] - d, frame[2] + d, frame[3] + d)


def _crosses_border(frame, rect) -> bool:
    """字框与容器边线相交:不整个在容器内,也不整个在容器外。rect 是 (x, y, 宽, 高)。"""
    left, top, right, bottom = rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3]
    if left <= frame[0] and top <= frame[1] and frame[2] <= right and frame[3] <= bottom:
        return False
    sides = (((left, top), (right, top)), ((left, bottom), (right, bottom)),
             ((left, top), (left, bottom)), ((right, top), (right, bottom)))
    return any(_enters_box(p, q, frame[0], frame[1], frame[2], frame[3]) for p, q in sides)


def _label_rules(model: GeometryModel) -> list[dict]:
    """标签硬规则:字框外扩 LABEL_CLEARANCE 后不碰节点、不被任何连线穿过(包括自己的)、不碰别的标签。"""
    out = []
    for i, lab in enumerate(model.labels):
        wide = _grown(lab.frame)
        at = ((lab.frame[0] + lab.frame[2]) / 2, (lab.frame[1] + lab.frame[3]) / 2)
        own = {"label": lab.text, **({"edge": lab.edge} if lab.edge else {})}
        for nid, node in model.nodes.items():
            x, y, w, h = node.shape.box
            if node.shape.kind != "lifeline" and _overlap(wide, (x, y, x + w, y + h)) > 0:
                out.append(_diag("L-NODE", dict(own, node=nid), at, f"标签「{lab.text}」压住了节点 {nid}", HINT_LABEL, "renderer"))
        for edge in model.edges:
            pts = _simplify(edge.pts)
            if any(_enters_box(p, q, wide[0], wide[1], wide[2], wide[3]) for p, q in zip(pts, pts[1:])):
                out.append(_diag("L-EDGE", dict(own, other=edge.name), at,
                                 f"标签「{lab.text}」压在了连线 {edge.name} 上", HINT_LABEL, "renderer"))
        for other in model.labels[i + 1:]:
            if _overlap(wide, other.frame) > 0 or _overlap(_grown(other.frame), lab.frame) > 0:
                out.append(_diag("L-LABEL", dict(own, other=other.text), at,
                                 f"标签「{lab.text}」与标签「{other.text}」重叠", HINT_LABEL, "renderer"))
    return out


def _labels_on_border(model: GeometryModel) -> int:
    """跨了容器边线的标签个数(软指标)。泳道图的泳道边线不算:连线跨泳道时标签骑线是这个图型的既有画法。"""
    if model.diagram_type == "swimlane":
        return 0
    return sum(1 for lab in model.labels if any(_crosses_border(lab.frame, c.box) for c in model.containers))


def soft_metrics(model: GeometryModel) -> dict:
    polys = [_simplify(e.pts) for e in model.edges]
    bends = [max(0, len(p) - 2) for p in polys]
    return {"crossings": _crossings(polys), "bends": sum(bends), "max_bends_per_edge": max(bends, default=0),
            "labels_on_border": _labels_on_border(model)}


def check(model: GeometryModel) -> Report:
    """全图检查:硬规则诊断(必须为空才通过)+ 软指标。只查不修。"""
    rep = Report()
    for edge in model.edges:
        rep.diagnostics.extend(_edge_rules(model, edge, edge.pts, report_all=False))
    rep.diagnostics.extend(_node_overlaps(model))
    rep.diagnostics.extend(_container_rules(model))
    rep.diagnostics.extend(_label_rules(model))
    if model.diagram_type == "sequence":
        rep.diagnostics.extend(_sequence_rules(model))
    rep.soft = soft_metrics(model)
    return rep


# ---------- 修复阶梯(只在渲染器的路由层用) ----------

def _in_canvas(model: GeometryModel, pts: list[Pt]) -> bool:
    if not model.canvas:
        return True
    w, h = model.canvas
    return all(1 <= x <= w - 1 and 1 <= y <= h - 1 for x, y in pts)


def fireworks_compatible(model: GeometryModel, pts: list[Pt]) -> bool:
    """折线是否与 fireworks 的碰撞检查兼容:任何一段都不进入节点外接矩形的内部(贴边不算)。

    契约按真实轮廓判端点,落在圆弧、菱形斜边上的端点都合格;fireworks 却一律按外接矩形判碰撞,这样的端点
    会被它判成"连线穿过节点"。修复候选在契约规则之外再加这一道,两道门才不会各说各话。
    """
    for node in model.nodes.values():
        if node.shape.kind == "lifeline":
            continue
        x, y, w, h = node.shape.box
        if any(_enters_box(a, b, x, y, x + w, y + h) for a, b in zip(pts, pts[1:])):
            return False
    return True


def _acceptable(model: GeometryModel, edge: GEdge, cand: list[Pt]) -> bool:
    """候选折线能否接受:不出画布、与 fireworks 碰撞检查兼容、通过全部边级规则。"""
    return (_in_canvas(model, cand) and fireworks_compatible(model, cand)
            and not _edge_rules(model, edge, cand, report_all=True))


def _close_candidates(model: GeometryModel, edge: GEdge):
    """贴身走法的候选序列(确定性):渲染器登记的近距走法 → 两端能对齐就直连 → Z 型(走廊走在两节点之间)。"""
    s_node, t_node = model.nodes.get(edge.source), model.nodes.get(edge.target)
    if s_node is None or t_node is None:
        return
    s, t = s_node.shape, t_node.shape
    if s.kind == "lifeline" or t.kind == "lifeline":
        return
    if model.near_route is not None:
        cand = model.near_route(model, edge)
        if cand:
            yield cand
    if t.box[1] >= s.box[1] + s.box[3] or s.box[1] >= t.box[1] + t.box[3]:  # 上下排布:能对齐就竖直直连
        x = (max(s.box[0], t.box[0]) + min(s.box[0] + s.box[2], t.box[0] + t.box[2])) / 2
        a_side, b_side = ("bottom", "top") if t.box[1] >= s.box[1] + s.box[3] else ("top", "bottom")
        p0, p3 = s.port(a_side, x), t.port(b_side, x)
        if p0 is not None and p3 is not None and p0 != p3:
            yield [p0, p3]
    else:  # 左右排布:能对齐就水平直连
        y = (max(s.box[1], t.box[1]) + min(s.box[1] + s.box[3], t.box[1] + t.box[3])) / 2
        right = t.box[0] >= s.box[0] + s.box[2]
        p0, p3 = (s.port("right", y), t.port("left", y)) if right else (s.port("left", y), t.port("right", y))
        if p0 is not None and p3 is not None and p0 != p3:
            yield [p0, p3]
    for down in (True, False):  # Z 型:上方节点底出 → 走廊 → 下方节点顶进;出、进点各取 1/2、3/4、1/4 宽
        top, bottom = (s, t) if down else (t, s)
        gap_top, gap_bottom = top.box[1] + top.box[3], bottom.box[1]
        if gap_bottom - gap_top < 12:
            continue
        for f_top in (0.5, 0.75, 0.25):
            for f_bot in (0.5, 0.75, 0.25):
                a, b = top.port("bottom", top.box[0] + top.box[2] * f_top), bottom.port("top", bottom.box[0] + bottom.box[2] * f_bot)
                if a is None or b is None:
                    continue
                for cy in ((gap_top + gap_bottom) / 2, gap_top + 14, gap_bottom - 14):
                    if not gap_top + 6 < cy < gap_bottom - 6:
                        continue
                    cy = int(round(cy))
                    pts = [a] + ([(a[0], cy)] if a[0] == b[0] else [(a[0], cy), (b[0], cy)]) + [b]
                    yield pts if down else pts[::-1]


def _outer_candidate(model: GeometryModel, edge: GEdge) -> list[Pt] | None:
    """外围走法:源右侧出 → 全图最右侧通道 → 目标右侧进(与架构图回边走法同构)。"""
    if edge.source not in model.nodes or edge.target not in model.nodes:
        return None
    s, t = model.nodes[edge.source].shape, model.nodes[edge.target].shape
    p0, p3 = s.port("right", s.cy), t.port("right", t.cy)
    if p0 is None or p3 is None:
        return None
    right = max((n.shape.box[0] + n.shape.box[2] for n in model.nodes.values() if n.shape.kind != "lifeline"), default=0.0)
    chan = int(right + 34 + 22 * model.outer_used)
    return [p0, (chan, p0[1]), (chan, p3[1]), p3]


def repair_edge(model: GeometryModel, edge: GEdge, attempt: int) -> list[Pt] | None:
    """第 attempt 种走法的候选折线:端点所属节点不变,且通过全部边级规则;构造不出或都违规返回 None。

    attempt=1 贴身走法;attempt=2 外围走法。每种走法内部按固定顺序取第一个合格的参数组合。
    自环(source == target)没有对应的走法,恒返回 None:原样保留,由几何契约门报出它的问题。
    """
    if attempt not in (1, 2):
        raise ValueError(f"attempt 只能是 1 或 2,当前 {attempt!r}")
    if edge.source == edge.target:
        return None
    if attempt == 1:
        for cand in _close_candidates(model, edge):
            if _acceptable(model, edge, cand):
                return cand
        return None
    cand = _outer_candidate(model, edge)
    if cand and _acceptable(model, edge, cand):
        return cand
    return None


def repair_all(model: GeometryModel) -> dict:
    """渲染器侧修复循环:对每条有边级违规的连线依次试第 1、2 种走法,每条连线最多 2 次。

    候选必须一次化解它与所有节点、所有连线的冲突才被接受;就改 edge.pts。
    修不好的连线保持原样照常输出,由 finalize 的几何契约门拒绝交付并给出诊断。
    自环没有可换的走法;locked(输入里显式声明了进入面)的连线不参与,两者都不计入日志。
    返回 {"attempted": 尝试的连线数, "applied": [{"edge", "attempt"}], "failed": [{"edge", "attempts"}]}。
    """
    log = {"attempted": 0, "applied": [], "failed": []}
    for edge in model.edges:
        if edge.locked:
            continue  # 输入里显式声明了进入面:不替使用者改走法,违规由几何契约门连同声明一起报出
        if edge.source == edge.target:
            continue  # 自环没有可换的走法:一次都不试,也不计入日志(免得诊断说"已尝试 2 种走法")
        if not _edge_rules(model, edge, edge.pts, report_all=False):
            continue
        log["attempted"] += 1
        for attempt in (1, 2):
            cand = repair_edge(model, edge, attempt)
            if cand is None:
                continue
            edge.pts = cand
            log["applied"].append({"edge": edge.name, "attempt": attempt})
            if attempt == 2:
                model.outer_used += 1
            break
        else:
            log["failed"].append({"edge": edge.name, "attempts": 2})
    return log


# ---------- 从 SVG 解析 ----------

def _shape_of(el, kind: str) -> Shape | None:
    tag = _local(el.tag)

    def num(key: str) -> float:
        return float(el.get(key, "0"))

    if tag == "rect":
        return Shape.rect(num("x"), num("y"), num("width"), num("height"), kind=kind if kind in ("rect", "bar", "note") else "rect")
    if tag == "circle":
        return Shape.circle(num("cx"), num("cy"), num("r"))
    if tag == "polygon":
        v = [float(x) for x in _NUM_RE.findall(el.get("points", ""))]
        xs, ys = v[0::2], v[1::2]
        if len(xs) < 3:
            return None
        return Shape("diamond" if kind == "diamond" else "rect", (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    if tag == "path" and kind == "cylinder":
        pts = parse_path_vertices(el.get("d", ""))
        arc = re.search(r"A\s*" + _NUM + r"\s*(" + _NUM + ")", el.get("d", ""))
        if len(pts) < 4 or not arc:
            return None
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bulge = float(arc.group(1))  # 圆鼓半径:上下各凸出一个椭圆半径
        return Shape.cylinder(min(xs), min(ys) - bulge, max(xs) - min(xs), max(ys) - min(ys) + 2 * bulge, bulge)
    return None


def from_svg(svg_text: str, diagram_type: str) -> GeometryModel:
    """从最终 SVG 解析模型。只认标记,不做猜测:没有标记的元素不进入模型。

    标记契约:节点 data-graph-role="node" data-node-id data-shape;便签 role="decoration" data-shape="note";
    连线 data-edge-id data-source data-target(流程图、泳道图不带角色),显式声明了进入面的连线另带 data-entry-side;
    容器 role="container" data-container-id;
    生命线 role="decoration" data-lifeline-of;连线标签 role="label" data-graph-bounds="左 上 右 下" data-label-of。
    """
    root = ET.fromstring(svg_text)
    vb = [float(v) for v in _NUM_RE.findall(root.get("viewBox", ""))]
    canvas = (vb[2], vb[3]) if len(vb) == 4 else (float(root.get("width", "0") or 0), float(root.get("height", "0") or 0))
    model = GeometryModel(diagram_type, canvas)
    node_els, lifelines = [], {}
    for el in root.iter():
        role, tag = el.get("data-graph-role"), _local(el.tag)
        if role == "container" and tag == "rect" and el.get("data-container-id"):
            model.add_container(GContainer(el.get("data-container-id"),
                                           (float(el.get("x", "0")), float(el.get("y", "0")),
                                            float(el.get("width", "0")), float(el.get("height", "0")))))
        elif tag == "line" and el.get("data-lifeline-of"):
            x, y1, y2 = (float(el.get(k, "0")) for k in ("x1", "y1", "y2"))
            lifelines[el.get("data-lifeline-of")] = Shape.lifeline(x, y1, y2)
        elif (role == "node" or (role == "decoration" and el.get("data-shape") == "note")) and el.get("data-node-id"):
            node_els.append(el)
        elif role == "label" and tag == "text":
            v = [float(x) for x in _NUM_RE.findall(el.get("data-graph-bounds", ""))]
            if len(v) == 4 and v[2] >= v[0] and v[3] >= v[1]:
                model.labels.append(GLabel("".join(el.itertext()).strip(), (v[0], v[1], v[2], v[3]), el.get("data-label-of")))
        elif el.get("data-edge-id") and tag == "path":
            try:
                pts = parse_path_vertices(el.get("d", ""))
            except ValueError as ex:
                raise ValueError(f"连线 {el.get('data-edge-id')} 的路径 d 无法解析:{ex}") from None
            edge = GEdge(el.get("data-edge-id"), el.get("data-source", ""), el.get("data-target", ""), pts)
            edge.locked = bool(el.get("data-entry-side"))  # 渲染器没让它参与自动修复
            model.add_edge(edge)
    for el in node_els:
        nid, kind = el.get("data-node-id"), el.get("data-shape", "rect")
        shape = lifelines.get(nid) if kind == "lifeline" else _shape_of(el, kind)
        if shape is not None:
            model.add_node(GNode(nid, shape, note=(kind == "note")))
    return model


# 图型 → 输入 JSON 里 (节点列表, 连线列表) 所在的键:几何门据此核对标记没有漏打
DECLARED = {
    "swimlane": ("nodes", "edges"), "sequence": ("actors", "messages"), "flow": ("nodes", "edges"),
    "lifecycle": ("states", "transitions"), "architecture": ("components", "connections"), "dataflow": ("nodes", "edges"),
}


def declared_counts(diagram_type: str, data: dict) -> tuple[int, int]:
    """输入 JSON 声明的 (节点数, 连线数)。"""
    return tuple(len(data.get(key) or []) for key in DECLARED[diagram_type])  # type: ignore[return-value]


def _has_label(lab) -> bool:
    if isinstance(lab, str):
        return bool(lab.strip())
    return isinstance(lab, list) and any(isinstance(x, str) and x.strip() for x in lab)


def declared_labels(diagram_type: str, data: dict) -> int:
    """输入 JSON 里带标签的连线数(时序图的消息标签可以是多行,算一条)。供 gate 核对标签标记没有漏打。"""
    key = DECLARED[diagram_type][1]
    return sum(1 for item in (data.get(key) or []) if _has_label(item.get("label")))


def gate(svg_text: str, diagram_type: str, expect: tuple[int, int], want_labels: int | None = None) -> tuple[bool, list[dict], dict | None]:
    """几何契约门(finalize 与 regression 共用的入口):解析 → 核对标记齐全 → check。只查不修。

    返回 (是否通过, 诊断列表, 软指标)。expect 是输入 JSON 声明的 (节点数, 连线数):这道门只认标记,
    渲染器若漏打标记,缺标记的元素就查不到——所以宁可报 G-MARK,也不能让门空转通过。

    这道门自己不抛异常:解析、核对、检查任何一步出意外都算这门不过(G-PARSE)。finalize 靠它的返回值写回执;
    门一旦抛异常,回执就不会写,上一次的"通过"回执会原样留着,看起来像这次通过了。
    """
    try:
        return _gate(svg_text, diagram_type, expect, want_labels)
    except Exception as ex:  # 候选 SVG 解析不了,或检查途中出意外:同样算这门不过
        return False, [_diag("G-PARSE", {}, None, f"候选 SVG 无法解析: {ex}", HINT_RENDERER, "renderer")], None


def _gate(svg_text: str, diagram_type: str, expect: tuple[int, int], want_labels: int | None) -> tuple[bool, list[dict], dict | None]:
    model = from_svg(svg_text, diagram_type)
    missing = [f"{name} {len(items)}/{want}" for name, items, want in (("节点", model.nodes, expect[0]), ("连线", model.edges, expect[1]))
               if len(items) < want]
    if missing:
        return False, [_diag("G-MARK", {}, None, f"候选 SVG 的几何契约标记不全:{'、'.join(missing)}(输入里声明了这么多),"
                          "缺标记的元素这道门查不到", "渲染器没有按标记契约输出,请上报", "renderer")], soft_metrics(model)
    if want_labels is not None and len(model.labels) < want_labels:  # 标签漏打标记就查不到:宁可报出来,也不空转通过
        return False, [_diag("L-MARK", {}, None, f"候选 SVG 的标签标记不全:标签 {len(model.labels)}/{want_labels}(输入里带标签的连线有这么多),"
                           "缺标记的标签这道门查不到", HINT_LMARK, "renderer")], soft_metrics(model)
    report = check(model)
    return not report.diagnostics, report.diagnostics, report.soft
