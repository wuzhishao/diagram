#!/usr/bin/env python3
"""连线标签放置(五个渲染器共用):按固定顺序试候选位置,取第一个与节点、连线、已放标签都不相碰的。

契约:
  干净      字框外扩 clearance(默认 3px)后不碰节点框、没有任何连线线段进入、不碰已放的标签框,
            且整个落在画布内(四周留 1px,与连线的画布规则同口径;模型没给画布时不查)
  软性干净  在干净之外,字框还不跨任何容器边线(整个在容器内或整个在容器外)
  放不下    place() 返回 None,原因记进 blocked,由渲染器报 label-collision
            (改图能解决:缩短标签,或调整布局让出空间)

确定性:无随机。线段按长度降序(同长按定义顺序);沿线取 中点 / 1/4 / 3/4 / 两端;
水平段先试线上方再试线下方,竖段先试右侧再试左侧。标签按调用顺序放置,后放的避让先放的。

公开接口:
  text_box(x, y, text, size, anchor="start") -> Box          字框 (左, 上, 右, 下)
  label_field(model, borders=None) -> LabelField              从几何模型造放置场
  LabelField.place(edge_id, pts, text, size, prefer=None) -> Placement | None
  LabelField.hard_problem(box) / soft_problem(box) / problem(box)
  LabelField.placed / on_border / blocked / collision_errors()
  label_attrs(placement, edge_id) -> str                      标签的标记属性
"""
from __future__ import annotations

import math

from .geometry_contract import _enters_box as segment_enters_box
from .geometry_contract import _simplify
from .text_metrics import text_width

Box = tuple[float, float, float, float]  # (左, 上, 右, 下)
Pt = tuple[float, float]

CLEARANCE = 3.0                          # 字框与节点、连线、别的标签至少相距这么多(fireworks 的标签净空检查要求 2px)
LINE_GAP = 6.0                           # 字框离自己那条线的距离
FRACTIONS = (0.5, 0.25, 0.75, 0.0, 1.0)  # 沿线段取点;"两端"以拐点为中心,跨阶段连线的标签靠它落在两条边线之间


def text_box(x: float, y: float, text: str, size: float, anchor: str = "start") -> Box:
    """字框:宽 = text_width;顶 = 基线 − 0.86 × 字号,底 = 基线 + 0.25 × 字号。"""
    w = text_width(text, size)
    left = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
    return (left, y - 0.86 * size, left + w, y + 0.25 * size)


def _grow(box: Box, d: float) -> Box:
    return (box[0] - d, box[1] - d, box[2] + d, box[3] + d)


def _overlap(a: Box, b: Box) -> float:
    """两个 (左, 上, 右, 下) 框的相交面积;不相交为 0。"""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _crosses_border(box: Box, rect: Box) -> bool:
    """字框与矩形的边线相交:不整个在矩形内,也不整个在矩形外。"""
    if rect[0] <= box[0] and rect[1] <= box[1] and box[2] <= rect[2] and box[3] <= rect[3]:
        return False
    sides = (((rect[0], rect[1]), (rect[2], rect[1])), ((rect[0], rect[3]), (rect[2], rect[3])),
             ((rect[0], rect[1]), (rect[0], rect[3])), ((rect[2], rect[1]), (rect[2], rect[3])))
    return any(segment_enters_box(p, q, box[0], box[1], box[2], box[3]) for p, q in sides)


def _hits_line(pts: list[Pt], box: Box) -> bool:
    return any(segment_enters_box(p, q, box[0], box[1], box[2], box[3]) for p, q in zip(pts, pts[1:]))


def _ltrb(box) -> Box:
    """(x, y, 宽, 高) → (左, 上, 右, 下)。"""
    return (box[0], box[1], box[0] + box[2], box[1] + box[3])


def _describe(kind: str, who: str, names: dict[str, str]) -> str:
    if kind == "node":
        return f"节点 {who}"
    if kind == "edge":
        return f"连线 {who}({names.get(who, '')})"
    if kind == "label":
        return f"标签「{who}」"
    if kind == "canvas":
        return "画布边界"
    return f"容器 {who}"


class Placement:
    def __init__(self, x: int, y: int, anchor: str, box: Box):
        self.x, self.y, self.anchor, self.box = x, y, anchor, box


def label_attrs(placement: Placement, edge_id: str) -> str:
    """连线标签的标记属性:finalize 的几何契约门与 fireworks 的构图检查都靠它识别标签、取字框。"""
    b = placement.box
    return (f' data-graph-role="label" data-graph-bounds="{b[0]:.1f} {b[1]:.1f} {b[2]:.1f} {b[3]:.1f}"'
            f' data-label-of="{edge_id}"')


def label_field(model, borders: list[tuple[str, Box]] | None = None) -> "LabelField":
    """从几何模型造放置场:节点框、全部连线(都已在最终位置)、连线名;容器边线默认取模型里的容器。

    borders 传 [] 表示不把任何边线当障碍(泳道图:标签骑在泳道线上是既有画法)。
    """
    if borders is None:
        borders = [(c.id, _ltrb(c.box)) for c in model.containers]
    nodes = {nid: _ltrb(n.shape.box) for nid, n in model.nodes.items() if n.shape.kind != "lifeline"}
    return LabelField(nodes, [(e.id, _simplify(e.pts)) for e in model.edges], borders, {e.id: e.name for e in model.edges},
                      canvas=model.canvas)


class LabelField:
    """一张图里放标签要避让的东西:节点框、连线折线、已放的标签、容器的边线。"""

    def __init__(self, nodes: dict[str, Box], edges: list[tuple[str, list[Pt]]],
                 borders: list[tuple[str, Box]] | None = None, names: dict[str, str] | None = None,
                 clearance: float = CLEARANCE, canvas: tuple[float, float] | None = None):
        self.nodes, self.edges, self.names, self.clearance = nodes, edges, names or {}, clearance
        self.borders: list[tuple[str, Box]] = borders or []
        self.canvas = canvas                      # (宽, 高);给了就要求标签整个落在画布内
        self.placed: list[tuple[str, Box]] = []   # (标签文字, 字框),按放置顺序
        self.on_border: list[str] = []            # 最后落在容器边线上的标签文字
        self.blocked: list[dict] = []             # 放不下的标签:[{"edge", "label", "reason": (类别, 对象)}]

    def hard_problem(self, box: Box):
        """硬性的不干净:("node" | "edge" | "label" | "canvas", 对象);干净返回 None。"""
        wide = _grow(box, self.clearance)
        for nid, nb in self.nodes.items():
            if _overlap(wide, nb) > 0:
                return "node", nid
        for eid, pts in self.edges:
            if _hits_line(pts, wide):
                return "edge", eid
        for text, lb in self.placed:
            if _overlap(wide, lb) > 0 or _overlap(_grow(lb, self.clearance), box) > 0:
                return "label", text
        if self.outside_canvas(box):               # 放在最后:同一个位置既压节点又出画布时,报更具体的那一个
            return "canvas", ""
        return None

    def outside_canvas(self, box: Box) -> bool:
        """字框没有整个落在画布内(四周留 1px,与连线的画布规则同口径);没给画布时恒为 False。"""
        if not self.canvas:
            return False
        w, h = self.canvas
        return not (1 <= box[0] and box[2] <= w - 1 and 1 <= box[1] and box[3] <= h - 1)

    def soft_problem(self, box: Box):
        for bid, rb in self.borders:
            if _crosses_border(box, rb):
                return "border", bid
        return None

    def problem(self, box: Box):
        return self.hard_problem(box) or self.soft_problem(box)

    def place(self, edge_id: str, pts: list[Pt], text: str, size: float, prefer=None):
        """放一个标签,返回 Placement;所有候选都不干净返回 None(原因记进 blocked)。

        prefer 是渲染器自己算的首选位置 (x, y, anchor):只要硬性干净就直接用,不管它是否跨容器边线。
        """
        if prefer is not None:
            box = text_box(round(prefer[0]), round(prefer[1]), text, size, prefer[2])
            if self.hard_problem(box) is None:
                return self._accept(text, round(prefer[0]), round(prefer[1]), prefer[2], box)
        fallback, first = None, None
        for x, y in self._candidates(pts, text, size):
            x, y = round(x), round(y)
            box = text_box(x, y, text, size, "middle")
            issue = self.problem(box)
            if issue is None:
                return self._accept(text, x, y, "middle", box)
            if fallback is None and issue[0] == "border":
                fallback = (x, y, box)
            if first is None:
                first = issue
        if fallback is not None:
            return self._accept(text, fallback[0], fallback[1], "middle", fallback[2])
        self.blocked.append({"edge": edge_id, "label": text, "reason": first})
        return None

    def collision_errors(self) -> list[str]:
        """放不下的标签对应的报错(改图能解决)。"""
        errors = []
        for b in self.blocked:
            head = f"label-collision: 连线 {b['edge']}({self.names.get(b['edge'], '')}) 的标签「{b['label']}」"
            if b["reason"] is None:   # 连线没有任何线段(单点或全零长度):一个候选位置都没有
                errors.append(f"{head}所在的连线是零长度(没有可以放标签的线段);请调整图,让这条线有长度")
                continue
            errors.append(f"{head}找不到不压节点、不压线的位置(候选位置都碰到了 {_describe(*b['reason'], self.names)});"
                          f"请缩短标签,或调整布局让出空间")
        return errors

    def _accept(self, text: str, x: int, y: int, anchor: str, box: Box) -> Placement:
        self.placed.append((text, box))
        if self.soft_problem(box) is not None:
            self.on_border.append(text)
        return Placement(x, y, anchor, box)

    def _candidates(self, pts: list[Pt], text: str, size: float):
        """标准候选(按优先级):(x, y),一律 middle 对齐。"""
        segs = sorted(((math.dist(a, b), i, a, b) for i, (a, b) in enumerate(zip(pts, pts[1:]))),
                      key=lambda s: (-s[0], s[1]))
        half_h = (0.86 - 0.25) * size / 2           # 让字框沿竖段居中时,基线相对线段中点的偏移
        half_w = text_width(text, size) / 2
        for length, _i, a, b in segs:
            if length <= 0:
                continue
            for f in FRACTIONS:
                px, py = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
                if abs(b[0] - a[0]) >= abs(b[1] - a[1]):    # 水平段:先线上方,再线下方
                    yield px, py - LINE_GAP - 0.25 * size
                    yield px, py + LINE_GAP + 0.86 * size
                else:                                       # 竖段:先右侧,再左侧
                    yield px + LINE_GAP + half_w, py + half_h
                    yield px - LINE_GAP - half_w, py + half_h
