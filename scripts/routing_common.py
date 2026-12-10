# -*- coding: utf-8 -*-
"""routing_common.py — 图型无关的走线通用件(v1.2)
锚点分布(R4)/绕行兜底(通道枚举+交叉代价 PCB Greedy)/标签避让/桥拱 hop
时序图结构免疫不需要;泳道/流程(v2)按需 import
"""

def label_hits_other_edges(edges, e, bbox):
    x1, y1, w, h = bbox
    for oe in edges:
        if oe is e or "_pts" not in oe:
            continue
        for i in range(len(oe["_pts"]) - 1):
            (ax, ay), (bx, by) = oe["_pts"][i], oe["_pts"][i + 1]
            if ax == bx and x1 <= ax <= x1 + w and not (max(ay, by) < y1 or min(ay, by) > y1 + h):
                return True
            if ay == by and y1 <= ay <= y1 + h and not (max(ax, bx) < x1 or min(ax, bx) > x1 + w):
                return True
    return False

def place_hlabel(edges, e, y, xa, xb, text, tw_fn, font_size, errors):
    lw = tw_fn(text, font_size)
    for frac in (0.5, 0.25, 0.75):
        cx = int(xa + (xb - xa) * frac)
        if not label_hits_other_edges(edges, e, (cx - lw / 2 - 6, y - 16, lw + 12, 22)):
            return cx
    errors.append(f"label-collision: 边 {e.get('from')}->{e.get('to')} 标签[{text}]候选位均与其他边相交")
    return int((xa + xb) / 2)

def anchor_spread(edges, nodes):
    """同节点同侧入边锚点分布(R4 等分 1/(N+1))"""
    groups = {}
    for e in edges:
        pts = e.get("_pts")
        if not pts or len(pts) < 2:
            continue
        t = nodes[e["to"]]
        last = (pts[-2], pts[-1])
        if last[0][1] == last[1][1]:
            side = "right" if last[1][0] < last[0][0] else "left"
        else:
            side = "bottom" if last[1][1] < last[0][1] else "top"
        groups.setdefault((e["to"], side), []).append(e)
    for (nid, side), es in groups.items():
        if len(es) < 2:
            continue
        t = nodes[nid]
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

def find_crossings(edges):
    """返回 {(edge_id_A, edge_id_B): [(x, y), ...]} 正交交叉点(排除共享端点)"""
    crossings = {}
    for i, ea in enumerate(edges):
        for eb in edges[i + 1:]:
            if "_pts" not in ea or "_pts" not in eb:
                continue
            for a in range(len(ea["_pts"]) - 1):
                for b in range(len(eb["_pts"]) - 1):
                    a1, a2 = ea["_pts"][a], ea["_pts"][a + 1]
                    b1, b2 = eb["_pts"][b], eb["_pts"][b + 1]
                    if a1[0] == a2[0] and b1[1] == b2[1]:  # 竖×横
                        if min(b1[0], b2[0]) < a1[0] < max(b1[0], b2[0]) and min(a1[1], a2[1]) < b1[1] < max(a1[1], a2[1]):
                            key = (id(ea), id(eb))
                            crossings.setdefault(key, []).append((a1[0], b1[1]))
                    elif a1[1] == a2[1] and b1[0] == b2[0]:  # 横×竖
                        if min(a1[0], a2[0]) < b1[0] < max(a1[0], a2[0]) and min(b1[1], b2[1]) < a1[1] < max(b1[1], b2[1]):
                            key = (id(ea), id(eb))
                            crossings.setdefault(key, []).append((b1[0], a1[1]))
    return crossings

def hop_path(pts, hops, r=8):
    """正交路径 + 指定交叉点插入 8px 半圆弧(桥拱 hop)"""
    if not hops:
        return None  # 无 hop 点走 rounded_path
    d = [f"M {pts[0][0]} {pts[0][1]}"]
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        seg_hops = sorted([h for h in hops if min(x1, x2) <= h[0] <= max(x1, x2) and min(y1, y2) <= h[1] <= max(y1, y2)],
                          key=lambda h: (h[0] - x1) ** 2 + (h[1] - y1) ** 2)
        if not seg_hops:
            d.append(f"L {x2} {y2}")
            continue
        cx, cy = pts[i]
        for hx, hy in seg_hops:
            if x1 == x2:  # 竖段:弧向左/右拱
                d.append(f"L {x1} {hy - r}")
                d.append(f"A {r} {r} 0 0 1 {x1} {hy + r}" if cx >= x1 else f"A {r} {r} 0 0 0 {x1} {hy + r}")
            else:  # 横段:弧向上/下拱
                d.append(f"L {hx - r} {y1}")
                d.append(f"A {r} {r} 0 0 1 {hx + r} {y1}")
        d.append(f"L {x2} {y2}")
    return " ".join(d)
