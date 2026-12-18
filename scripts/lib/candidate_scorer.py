#!/usr/bin/env python3
"""多候选生成 + 美学评分选优(确定性;零随机)。

候选来源(全部确定性):
  identity    输入序保持(L1 一等约束,arc-kit 实证:声明序=近优初始解)
  barycenter  双向扫掠 barycenter 定序(经典 Sugiyama)
  median      中位数启发式(zindex 同款)
评分(硬项零容忍由渲染/校验门负责,此处软项排序):
  crossings    交叉的连线对数:不共享端点的两条边,在它们共同经过的各层上上下位置发生过换位(先在一侧、后到另一侧;中间并列也算)
  pass_through 同层边中间隔着别的节点(每个被隔开的节点记 50)
  avg_span     平均跨度(层数差 + 层内位置差);键按字典序比较
ties: 按 identity > barycenter > median 顺序优先(稳定)。
"""
from __future__ import annotations


def _pos_index(layers: list[list[str]]) -> dict[str, tuple[int, int]]:
    return {nid: (li, pi) for li, layer in enumerate(layers) for pi, nid in enumerate(layer)}


def _pos_at(ends: tuple[tuple[int, int], tuple[int, int]], li: int) -> float:
    """一条边在第 li 层的层内位置:端点就是它自己,否则在两端之间线性插值(ends 已按层号升序)。"""
    (l1, p1), (l2, p2) = ends
    return float(p1) if l1 == l2 else p1 + (p2 - p1) * (li - l1) / (l2 - l1)


def _crossings(coords: dict[str, tuple[int, int]], edges: list[tuple[str, str]]) -> int:
    """交叉的连线对数。同层边不算交叉(由 pass_through 计);回边先按层号归一,方向不影响计数。"""
    spans = []
    for u, v in edges:
        if u in coords and v in coords:
            a, b = sorted((coords[u], coords[v]))
            if a[0] != b[0]:
                spans.append(((u, v), a, b))
    count = 0
    for i, (uv, a0, a1) in enumerate(spans):
        for xy, b0, b1 in spans[i + 1:]:
            if {uv[0], uv[1]} & {xy[0], xy[1]}:
                continue                                    # 共享端点的两条线不算交叉
            gaps = [_pos_at((a0, a1), li) - _pos_at((b0, b1), li)
                    for li in range(max(a0[0], b0[0]), min(a1[0], b1[0]) + 1)]    # 共同经过的每一层(含两端)上的上下差
            if gaps and min(gaps) < 0 < max(gaps):                                # 两侧都待过:换位,即交叉(中间并列也算)
                count += 1
    return count


def _barycenter_sweep(layers: list[list[str]], edges: list[tuple[str, str]],
                      up: bool, use_median: bool) -> list[list[str]]:
    pos = _pos_index(layers)
    layers = [list(l) for l in layers]
    idx = range(len(layers) - 1, -1, -1) if up else range(len(layers))
    for li in idx:
        neighbours: dict[str, list[int]] = {nid: [] for nid in layers[li]}
        adjacent = layers[li - 1] if (up and li > 0) else (layers[li + 1] if not up and li + 1 < len(layers) else None)
        if adjacent is None:
            continue
        aindex = {nid: p for p, nid in enumerate(adjacent)}
        for u, v in edges:
            if u in neighbours and v in aindex:
                neighbours[u].append(aindex[v])
            if v in neighbours and u in aindex:
                neighbours[v].append(aindex[u])
        def key(item):
            ns = neighbours[item]
            if not ns:
                return (1, pos[item][1])  # 无邻居:保持原序(输入序 tie-break)
            ns = sorted(ns)
            val = ns[len(ns) // 2] if use_median else sum(ns) / len(ns)
            return (0, val, pos[item][1])
        layers[li] = sorted(layers[li], key=key)
    return layers


def score(layers: list[list[str]], edges: list[tuple[str, str]]) -> dict:
    pos = _pos_index(layers)                      # nid -> (层号, 层内位置)
    crossings = _crossings(pos, edges)
    pass_through = 0  # 同层边中间隔着其他节点(直连必穿盒,重惩罚)
    for u, v in edges:
        if u in pos and v in pos and pos[u][0] == pos[v][0]:
            li = pos[u][0]
            lo, hi = sorted((pos[u][1], pos[v][1]))
            pass_through += sum(1 for other_li, other_p in pos.values()
                                if other_li == li and lo < other_p < hi) * 50
    span_len = sum(abs(pos[v][0] - pos[u][0]) + abs(pos[v][1] - pos[u][1]) for u, v in edges if u in pos and v in pos)
    n = max(len(edges), 1)
    return {"crossings": crossings, "pass_through": pass_through, "avg_span": round(span_len / n, 2)}


def best(layers: list[list[str]], edges: list[tuple[str, str]]) -> dict:
    """返回 {name, layers, score}。确定性:同输入同输出;tie 按 identity> barycenter> median。"""
    cands: list[tuple[str, list[list[str]]]] = [("identity", [list(l) for l in layers])]
    for use_median, nm in ((False, "barycenter"), (True, "median")):
        cur = [list(l) for l in layers]
        for up in (False, True, False):
            cur = _barycenter_sweep(cur, edges, up, use_median)
        cands.append((nm, cur))
    best_item = None
    for name, cand in cands:
        s = score(cand, edges)
        key = (s["crossings"], s["pass_through"], s["avg_span"])
        if best_item is None or key < best_item["key"]:
            best_item = {"key": key, "name": name, "layers": cand, "score": s}
    best_item.pop("key")
    return best_item
