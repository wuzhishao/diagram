#!/usr/bin/env python3
"""多候选生成 + 美学评分选优(确定性;零随机)。

候选来源(全部确定性):
  identity    输入序保持(L1 一等约束,arc-kit 实证:声明序=近优初始解)
  barycenter  双向扫掠 barycenter 定序(经典 Sugiyama)
  median      中位数启发式(zindex 同款)
评分(硬项零容忍由渲染/校验门负责,此处软项排序):
  crossings(直线近似) > bends_est > length_var
ties: 按 identity > barycenter > median 顺序优先(稳定)。
"""
from __future__ import annotations

from .geometry import lines_cross


def _pos_index(layers: list[list[str]]) -> dict[str, tuple[int, int]]:
    return {nid: (li, pi) for li, layer in enumerate(layers) for pi, nid in enumerate(layer)}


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
    pos = _pos_index(layers)
    coords = {nid: (pi, li) for nid, (li, pi) in pos.items()}  # (x=pos, y=layer)
    crossings = 0
    pass_through = 0  # 同层边中间隔着其他节点(直连必穿盒,重惩罚)
    segs = []
    for u, v in edges:
        if u in coords and v in coords:
            segs.append((coords[u], coords[v]))
            if coords[u][1] == coords[v][1]:
                li = coords[u][1]
                lo = min(coords[u][0], coords[v][0])
                hi = max(coords[u][0], coords[v][0])
                others = [nid for nid, p in pos.items() if p[0] == li and lo < p[0] < hi]
                pass_through += len(others) * 50
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a, b = segs[i], segs[j]
            if len({a[0][0], a[1][0], b[0][0], b[1][0]}) < 4:
                continue
            if lines_cross(a[0], a[1], b[0], b[1]):
                crossings += 1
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
