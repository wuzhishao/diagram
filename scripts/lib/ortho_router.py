#!/usr/bin/env python3
"""正交路由公共库(新图型渲染器共用:架构/数据流/状态)。

原则:同列直下优先;错列 Z 型走行间走廊;回边走右侧通道(与 v1.x 泳道走廊同哲学)。
确定性:通道分配按边迭代序递增,无随机。
"""
from __future__ import annotations

from .geometry import path_hits_rect, Rect, Pt

Box = dict  # {id: {"x","y","w","h"}}


def _cx(b: dict) -> float:
    return b["x"] + b["w"] / 2


def route_down(s: dict, t: dict, corridor_y: float) -> list[Pt]:
    """下行边:对齐直下;否则 Z(源底出→走廊→目标顶进)。"""
    sx = int(_cx(s))
    if t["x"] <= sx <= t["x"] + t["w"]:
        return [(sx, s["y"] + s["h"]), (sx, t["y"])]
    tx = int(_cx(t))
    return [(sx, s["y"] + s["h"]), (sx, corridor_y), (tx, corridor_y), (tx, t["y"])]


def route_back(s: dict, t: dict, mid_y: float) -> list[Pt]:
    """回边(层间走廊式):源顶出 → 走廊横行 → 目标底进。
    走廊位于目标层与源层之间的空带,天然不穿任何节点;多条回边按序递增错开。"""
    scx = int(_cx(s))
    tcx = int(_cx(t))
    return [(scx, s["y"] - 1), (scx, int(mid_y)), (tcx, int(mid_y)), (tcx, t["y"] + t["h"] + 1)]


def route_all(boxes: Box, edges: list[dict]) -> dict[str, list[Pt]]:
    """edges: [{from,to,kind?}]。kind=back 走右通道;其余 route_down。
    走廊 y = 源行底 + 递增偏移(同层多边错开);右通道 x = 最右边界 + 递增偏移。
    返回 {edge_index: pts}。"""
def route_all(boxes: Box, edges: list[dict]) -> dict[str, list[Pt]]:
    """edges: [{from,to,kind?}]。

    回边(目标在源上层或 kind=back):外围通道式——
      源顶出 → 源层上走廊(空带) → 右侧通道(全图最右+递增) → 目标层下走廊(空带) → 目标底进。
      全部横段走层间隙空带、竖段走图外通道,结构上不穿任何节点。
    同层边:相邻直连(水平)。
    下行边:route_down(Z 走廊)。
    确定性:通道/走廊按边迭代序递增,无随机。
    """
def route_all(boxes: Box, edges: list[dict]) -> dict[str, list[Pt]]:
    """edges: [{from,to,kind?}]。

    下行边:锚点分布——同源出边沿源底 1/(n+1) 等分出,同目标入边沿目标顶等分进
    (防共 stem 重叠);Z 走廊走行间空带。
    回边:右缘通道→全图底板(空带)→目标左侧进入(左通道自适应:被挡则退全图最左)。
    同层边(垂直重叠):水平直连。
    确定性:通道/锚点按边迭代序分配,无随机。
    """
    if not boxes:
        return {}
    right = max(b["x"] + b["w"] for b in boxes.values())
    min_x = min(b["x"] for b in boxes.values())
    all_bottom = max(b["y"] + b["h"] for b in boxes.values())

    kinds = []
    for e in edges:
        s, t = boxes.get(e["from"]), boxes.get(e["to"])
        if not s or not t:
            kinds.append(None)
            continue
        same_row = (min(s["y"] + s["h"], t["y"] + t["h"]) - max(s["y"], t["y"])) > min(s["h"], t["h"]) * 0.4
        same_col = abs(_cx(s) - _cx(t)) < 2 and s["x"] == t["x"]
        span2 = (t["y"] - (s["y"] + s["h"])) > 150  # 跨层(越过至少一个完整行带)
        if same_col and t["y"] > s["y"]:
            kinds.append("vdown")
        elif same_row:
            kinds.append("same")
        elif e.get("kind") == "back" or t["y"] < s["y"]:
            kinds.append("back")
        elif span2:
            kinds.append("long")
        else:
            kinds.append("down")

    # 锚点分布:同源出边按目标 x 排序等分(防扇出 X 交叉);同目标入边按源 x 排序等分
    from collections import defaultdict
    src_groups: dict = defaultdict(list)
    tgt_groups: dict = defaultdict(list)
    for i, (e, k) in enumerate(zip(edges, kinds)):
        if k == "down":
            src_groups[e["from"]].append((i, boxes[e["to"]]["x"] + boxes[e["to"]]["w"] / 2))
            tgt_groups[e["to"]].append((i, boxes[e["from"]]["x"] + boxes[e["from"]]["w"] / 2))
    src_frac: dict = {}
    tgt_frac: dict = {}
    for nid, lst in src_groups.items():
        for rank, (i, _) in enumerate(sorted(lst, key=lambda x: (x[1], x[0]))):
            src_frac[i] = (rank + 1) / (len(lst) + 1)
    for nid, lst in tgt_groups.items():
        for rank, (i, _) in enumerate(sorted(lst, key=lambda x: (x[1], x[0]))):
            tgt_frac[i] = (rank + 1) / (len(lst) + 1)
    # 走廊分配:按"源行底"分组;升降两种堆叠序都生成,全图实测交叉数选优(确定性,tie 取升序)
    row_edges: dict = defaultdict(list)
    for i, (e, k) in enumerate(zip(edges, kinds)):
        if k == "down":
            row_edges[boxes[e["from"]]["y"] + boxes[e["from"]]["h"]].append(
                (boxes[e["to"]]["x"], i, boxes[e["to"]]["y"]))

    def _corridors(desc: bool) -> dict[int, int]:
        out_y: dict[int, int] = {}
        for row_y, lst in row_edges.items():
            ordered = sorted(lst, reverse=desc)
            next_top = min(item[2] for item in ordered)
            n = len(ordered)
            start = row_y + 14
            end_limit = next_top - 10
            step = 22 if n == 1 else min(22, max(4.0, (end_limit - start) / (n - 1)))
            for idx, (_, i, _) in enumerate(ordered):
                out_y[i] = int(start + idx * step)
        return out_y

    def _build(corr: dict[int, int]) -> dict[str, list[Pt]]:
        routes: dict[str, list[Pt]] = {}
        ch_n = 0
        for i, (e, k) in enumerate(zip(edges, kinds)):
            if k is None:
                continue
            s, t = boxes[e["from"]], boxes[e["to"]]
            if k in ("down", "vdown"):
                sx = int(s["x"] + s["w"] * src_frac.get(i, 0.5))
                tx = int(t["x"] + t["w"] * tgt_frac.get(i, 0.5))
                if k == "vdown":
                    routes[str(i)] = [(sx, s["y"] + s["h"] + 1), (tx, t["y"] - 1)]
                else:
                    cy = corr[i]
                    routes[str(i)] = [(sx, s["y"] + s["h"]), (sx, cy), (tx, cy), (tx, t["y"])]
            elif k == "same":
                sy = int((max(s["y"], t["y"]) + min(s["y"] + s["h"], t["y"] + t["h"])) / 2)
                if t["x"] > s["x"]:
                    seg = [(int(s["x"] + s["w"]) + 1, sy), (int(t["x"]) - 1, sy)]
                else:
                    seg = [(int(s["x"]) - 1, sy), (int(t["x"] + t["w"]) + 1, sy)]
                blocked = any(path_hits_rect(seg, (o["x"], o["y"], o["w"], o["h"]))
                              for oid, o in boxes.items() if oid not in (e["from"], e["to"]))
                if not blocked:
                    routes[str(i)] = seg
                else:
                    rowbot = max(s["y"] + s["h"], t["y"] + t["h"])
                    det = rowbot + 46
                    routes[str(i)] = [(int(_cx(s)), s["y"] + s["h"] + 1), (int(_cx(s)), det),
                                      (int(_cx(t)), det), (int(_cx(t)), t["y"] + t["h"] + 1)]
            else:  # back / long:右出→右通道→右进(端点须行内最右,由调用方排序保证)
                ch_n += 1
                chan = right + 34 + ch_n * 22
                sy = int(s["y"] + s["h"] / 2)
                ty = int(t["y"] + t["h"] / 2)
                routes[str(i)] = [(int(s["x"] + s["w"]) + 1, sy), (chan, sy),
                                  (chan, ty), (int(t["x"] + t["w"]) + 1, ty)]
        return routes

    def _cross_count(routes: dict[str, list[Pt]]) -> int:
        items = list(routes.values())
        n = 0
        for a_i in range(len(items)):
            for b_i in range(a_i + 1, len(items)):
                a, b = items[a_i], items[b_i]
                for x in range(len(a) - 1):
                    for y in range(len(b) - 1):
                        p1, p2 = a[x], a[x + 1]
                        q1, q2 = b[y], b[y + 1]
                        if p1[0] == p2[0] and q1[0] == q2[0]:
                            continue
                        if p1[1] == p2[1] and q1[1] == q2[1]:
                            continue
                        if p1[0] == p2[0]:  # a 竖 b 横
                            vx, hy = p1[0], q1[1]
                            if (min(q1[0], q2[0]) + 1 < vx < max(q1[0], q2[0]) - 1
                                    and min(p1[1], p2[1]) + 1 < hy < max(p1[1], p2[1]) - 1):
                                n += 1
                        else:  # a 横 b 竖
                            hy, vx = p1[1], q1[0]
                            if (min(p1[0], p2[0]) + 1 < vx < max(p1[0], p2[0]) - 1
                                    and min(q1[1], q2[1]) + 1 < hy < max(q1[1], q2[1]) - 1):
                                n += 1
        return n

    cand_asc = _build(_corridors(False))
    cand_desc = _build(_corridors(True))
    out = cand_asc if _cross_count(cand_asc) <= _cross_count(cand_desc) else cand_desc
    return out


def hit_report(boxes: Box, routes: dict[str, list[Pt]], edges: list[dict]) -> list[str]:
    """连线穿盒检测(报告用;渲染门应 FAIL)。"""
    problems = []
    for i, pts in routes.items():
        e = edges[int(i)]
        for oid, o in boxes.items():
            if oid in (e["from"], e["to"]):
                continue
            if path_hits_rect(pts, (o["x"], o["y"], o["w"], o["h"])):
                problems.append(f"edge {e['from']}->{e['to']} 穿过节点 {oid}")
    return problems
