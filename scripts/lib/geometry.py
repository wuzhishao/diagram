#!/usr/bin/env python3
"""几何公共库:路径圆角/线段-矩形命中/正交交叉计数(新渲染器与评分器共用)。"""
from __future__ import annotations

Rect = tuple[float, float, float, float]  # (x, y, w, h)
Pt = tuple[float, float]


def rounded_path(pts: list[Pt], r: float = 8) -> str:
    """折线转 SVG path,拐角圆角 r(避免尖角,good continuation)。"""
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


def seg_hits_rect(p1: Pt, p2: Pt, r: Rect) -> bool:
    """轴对齐线段(水平或垂直)是否触碰矩形(含边界)。"""
    x, y, w, h = r
    x1, y1 = p1
    x2, y2 = p2
    lo_x, hi_x = min(x1, x2), max(x1, x2)
    lo_y, hi_y = min(y1, y2), max(y1, y2)
    if y1 == y2:  # 水平段
        return y - 1e-9 <= y1 <= y + h + 1e-9 and hi_x >= x and lo_x <= x + w
    if x1 == x2:  # 垂直段
        return x - 1e-9 <= x1 <= x + w + 1e-9 and hi_y >= y and lo_y <= y + h
    return False  # 斜线段不判(本库只服务正交路由)


def path_hits_rect(pts: list[Pt], r: Rect) -> bool:
    return any(seg_hits_rect(pts[i], pts[i + 1], r) for i in range(len(pts) - 1))


def ortho_crossings(a: list[Pt], b: list[Pt]) -> int:
    """两条正交折线的交叉段计数(candidate_scorer 评分用,直线近似)。"""
    n = 0
    for i in range(len(a) - 1):
        for j in range(len(b) - 1):
            p1, p2 = a[i], a[i + 1]
            q1, q2 = b[j], b[j + 1]
            if p1[0] == p2[0] and q1[0] == q2[0]:
                continue  # 平行竖
            if p1[1] == p2[1] and q1[1] == q2[1]:
                continue  # 平行横
            if p1[0] == p2[0]:  # a 竖 b 横
                vx, hy = p1[0], q1[1]
                if min(p1[1], p2[1]) < vx is not None and min(q1[0], q2[0]) < vx < max(q1[0], q2[0]) \
                        and min(p1[1], p2[1]) < hy < max(p1[1], p2[1]):
                    n += 1
            else:  # a 横 b 竖
                hy, vx = p1[1], q1[0]
                if min(p1[0], p2[0]) < vx < max(p1[0], p2[0]) \
                        and min(q1[1], q2[1]) < hy < max(q1[1], q2[1]):
                    n += 1
    return n


def straight_line(p1: Pt, p2: Pt) -> list[Pt]:
    return [p1, p2]


def lines_cross(p1: Pt, p2: Pt, q1: Pt, q2: Pt) -> bool:
    """两直线段是否相交(通用参数法,评分器交叉计数用)。"""
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(v) < 1e-9:
            return 0
        return 1 if v > 0 else -1
    o1, o2 = orient(p1, p2, q1), orient(p1, p2, q2)
    o3, o4 = orient(q1, q2, p1), orient(q1, q2, p2)
    return o1 != o2 and o3 != o4
