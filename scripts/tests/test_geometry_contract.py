"""几何契约库单元测试:每条规则至少一个失败用例和一个通过用例。

运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import geometry_contract as gc  # noqa: E402
from geometry import rounded_path  # noqa: E402


def model_with(nodes, edges, dtype="flow", containers=(), canvas=None):
    """nodes: [(id, (x, y, w, h), kind)];edges: [(源, 目标, 折线)];containers: [(id, (x, y, w, h))]"""
    m = gc.GeometryModel(dtype, canvas)
    for nid, box, kind in nodes:
        m.add_node(gc.GNode(nid, gc.make_shape(kind, box), note=(kind == "note")))
    for src, tgt, pts in edges:
        m.add_edge(gc.GEdge(f"{src}->{tgt}", src, tgt, [tuple(p) for p in pts]))
    for cid, box in containers:
        m.add_container(gc.GContainer(cid, box))
    return m


def sequence_model(actor_x, edges):
    """actor_x: {参与者 id: 生命线 x};生命线一律从 y=128 到 y=500。"""
    m = gc.GeometryModel("sequence")
    for aid, x in actor_x.items():
        m.add_node(gc.GNode(aid, gc.Shape.lifeline(x, 128, 500)))
    for src, tgt, pts in edges:
        m.add_edge(gc.GEdge(f"{src}->{tgt}", src, tgt, [tuple(p) for p in pts]))
    return m


def rules(diags):
    return [d["rule"] for d in diags]


def message_of(diags, rule):
    return next(d["message"] for d in diags if d["rule"] == rule)


# 一张带齐全部标记、几何合格的小图(6 个节点、2 条连线);没标记的徽章块不应进模型
SAMPLE_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="600" viewBox="0 0 1180 600">\n'
               '<rect data-graph-role="container" data-container-id="lane0" x="48" y="152" width="400" height="400"/>\n'
               '<rect data-graph-role="node" data-node-id="n1" data-shape="rect" x="150" y="200" width="168" height="60"/>\n'
               '<polygon data-graph-role="node" data-node-id="d1" data-shape="diamond" points="700,200 800,250 700,300 600,250"/>\n'
               '<rect data-graph-role="node" data-node-id="fk" data-shape="bar" x="150" y="400" width="340" height="12"/>\n'
               '<circle data-graph-role="node" data-node-id="s0" data-shape="circle" cx="590" cy="135" r="13"/>\n'
               '<path data-graph-role="node" data-node-id="db" data-shape="cylinder" '
               'd="M 500 517 A 75.0 12 0 0 1 650 517 L 650 587 A 75.0 12 0 0 1 500 587 Z"/>\n'
               '<polygon data-graph-role="decoration" data-node-id="nt" data-shape="note" '
               'points="48,560 200,560 214,560 214,574 214,590 48,590"/>\n'
               '<rect x="10" y="10" width="24" height="18" fill="#E65100"/>\n')
SAMPLE_E0 = 'M 318 230 L 592 230 Q 600 230 600 238.0 L 600 250'
SAMPLE_E1 = 'M 490 406 L 567 406 Q 575 406 575 414.0 L 575 505'


def sample_svg(e0=None):
    return (SAMPLE_HEAD + f'<path data-edge-id="e0" data-source="n1" data-target="d1" d="{e0 or SAMPLE_E0}"/>\n'
            + f'<path data-graph-role="edge" data-edge-id="e1" data-source="fk" data-target="db" d="{SAMPLE_E1}"/>\n</svg>')


class ShapeTest(unittest.TestCase):
    def test_rect_outline_and_inside(self):
        s = gc.make_shape("rect", (100, 100, 200, 60))
        self.assertEqual(s.outline_dist((300, 130)), 0.0)   # 右边中点在轮廓上
        self.assertEqual(s.outline_dist((306, 130)), 6.0)
        self.assertFalse(s.inside((300, 130), 2.0))          # 轮廓上不算进入
        self.assertFalse(s.inside((299, 130), 2.0))          # 内缩 2px 内的贴边点不算进入
        self.assertTrue(s.inside((297, 130), 2.0))
        self.assertEqual(s.port("bottom", 150), (150, 160.0))
        self.assertIsNone(s.port("bottom", 400))             # 超出跨度

    def test_diamond_follows_slanted_edges(self):
        s = gc.make_shape("diamond", (200, 200, 200, 100))   # 中心 (300,250),右顶点 (400,250)
        self.assertEqual(s.outline_dist((406, 250)), 6.0)    # 判定出边离右顶点 6px 起笔
        self.assertAlmostEqual(s.outline_dist((350, 225)), 0.0)  # 按到斜边的距离算,不按外接矩形
        self.assertFalse(s.inside((300, 205), 12.0))         # 内缩 12px 后,上顶点附近不算内部
        self.assertTrue(s.inside((300, 250), 12.0))
        self.assertEqual(s.port("bottom", 350), (350, 275.0))  # 下方右斜边:y 随 x 下移
        self.assertIsNone(s.port("bottom", 400))

    def test_tiny_diamond_has_no_interior(self):
        tiny = gc.make_shape("diamond", (200, 200, 40, 24))   # 高 24:内缩 12px 后半高为 0
        self.assertEqual([tiny.inside(p, 12.0) for p in ((220, 212), (220, 220), (219, 211))], [False, False, False])
        flat = gc.make_shape("diamond", (200, 200, 20, 60))   # 宽 20:内缩后分母为负,不得把周围的点判成内部
        self.assertFalse(flat.inside((210, 230), 12.0))

    def test_circle_and_cylinder(self):
        c = gc.Shape.circle(300, 250, 13)
        self.assertEqual(c.outline_dist((300, 263)), 0.0)
        self.assertEqual(c.outline_dist((300, 270)), 7.0)    # 状态图初始圆点下方 7px(既有缺陷的位置)
        self.assertFalse(c.inside((300, 262), 2.0))
        cyl = gc.Shape.cylinder(100, 100, 200, 100, 12)
        self.assertEqual(cyl.outline_dist((200, 100)), 0.0)      # 顶部圆鼓的最高点
        self.assertGreater(cyl.outline_dist((100, 100)), 5.0)    # 外框左上角在圆鼓之外,不属于轮廓
        self.assertTrue(cyl.inside((200, 104), 2.0))
        self.assertFalse(cyl.inside((104, 102), 2.0))

    def test_lifeline_is_never_an_obstacle(self):
        line = gc.Shape.lifeline(300, 128, 500)
        self.assertFalse(line.inside((300, 300), 0.0))
        self.assertEqual(line.outline_dist((306, 300)), 6.0)
        self.assertEqual(line.outline_dist((300, 510)), 10.0)    # 超出生命线下端:按到端点的距离算

    def test_parse_path_vertices_keeps_real_corners_only(self):
        pts = [(1061, 262), (1060, 262), (1060, 182), (370, 182), (370, 207)]
        m = gc.GeometryModel("flow")
        m.add_edge(gc.GEdge("e0", "a", "b", gc.parse_path_vertices(rounded_path(pts))))
        self.assertEqual(gc.soft_metrics(m)["max_bends_per_edge"], 3)  # 圆角产生的共线点不算折点
        d = "M 500 517 A 75.0 12 0 0 1 650 517 L 650 587 A 75.0 12 0 0 1 500 587 Z"
        self.assertEqual(gc.parse_path_vertices(d), [(500.0, 517.0), (650.0, 517.0), (650.0, 587.0), (500.0, 587.0)])

    def test_svg_attr_escapes_markup(self):
        self.assertEqual(gc.svg_attr('a"&b'), "a&quot;&amp;b")


class EdgeRuleTest(unittest.TestCase):
    A, B, C = ("a", (100, 100, 120, 60), "rect"), ("b", (100, 300, 120, 60), "rect"), ("c", (240, 100, 120, 60), "rect")

    def test_g_orth(self):
        good = model_with([("a", (100, 100, 120, 60), "rect"), ("c", (400, 100, 120, 60), "rect")],
                          [("a", "c", [(220, 130), (400, 130)])])
        self.assertEqual(rules(gc.check(good).diagnostics), [])
        bad = model_with([("a", (100, 100, 120, 60), "rect"), ("c", (400, 100, 120, 60), "rect")],
                         [("a", "c", [(220, 130), (400, 160)])])
        self.assertEqual(rules(gc.check(bad).diagnostics), ["G-ORTH"])

    def test_g_anchor(self):
        gap7 = model_with([self.A, self.B], [("a", "b", [(160, 167), (160, 300)])])   # 起点离源节点底边 7px
        self.assertEqual(rules(gc.check(gap7).diagnostics), ["G-ANCHOR"])
        gap6 = model_with([self.A, self.B], [("a", "b", [(160, 166), (160, 300)])])   # 6px 在容差内
        self.assertEqual(rules(gc.check(gap6).diagnostics), [])
        d = model_with([("d", (200, 200, 200, 100), "diamond"), ("c", (500, 220, 120, 60), "rect")],
                       [("d", "c", [(406, 250), (500, 250)])])                          # 判定出边离右顶点 6px 起笔
        self.assertEqual(rules(gc.check(d).diagnostics), [])

    def test_g_clear(self):
        through = model_with([self.A, ("x", (100, 200, 120, 40), "rect"), self.B], [("a", "b", [(160, 160), (160, 300)])])
        self.assertEqual(rules(gc.check(through).diagnostics), ["G-CLEAR"])
        self.assertIn("穿过节点 x", message_of(gc.check(through).diagnostics, "G-CLEAR"))
        inside = model_with([self.A, self.B], [("a", "b", [(160, 120), (160, 300)])])   # 从源节点身体里穿出
        self.assertIn("穿过它的起点节点 a", message_of(gc.check(inside).diagnostics, "G-CLEAR"))
        near = model_with([self.A, self.B], [("a", "b", [(160, 155), (160, 300)])])     # 离自身端点 8px 内豁免
        self.assertEqual(rules(gc.check(near).diagnostics), [])
        bar = model_with([("fk", (200, 208, 340, 12), "bar"), ("t", (300, 40, 140, 60), "rect")],
                         [("fk", "t", [(370, 220), (370, 100)])])                        # 12px 粗条:取样会漏,区间判定不漏
        self.assertEqual(rules(gc.check(bar).diagnostics), ["G-CLEAR"])

    def test_g_edge(self):
        first = ("a", "b", [(160, 160), (160, 300)])
        overlap = model_with([self.A, self.B, self.C],
                             [first, ("c", "b", [(300, 160), (300, 250), (160, 250), (160, 299)])])
        diags = gc.check(overlap).diagnostics
        self.assertEqual(rules(diags), ["G-EDGE"])
        self.assertEqual(diags[0]["element"]["edge"], "c->b")             # 归到定义顺序在后的那条
        self.assertIn("共线重叠", diags[0]["message"])
        stack = model_with([self.A, self.B, self.C],
                           [first, ("c", "b", [(300, 160), (300, 270), (161, 270), (161, 300)])])
        self.assertIn("箭头落点相距 1 像素", message_of(gc.check(stack).diagnostics, "G-EDGE"))
        tee = model_with([self.A, ("c", (400, 100, 120, 60), "rect"), ("top", (280, 20, 40, 40), "rect"),
                          ("x", (290, 125, 20, 10), "rect")],
                         [("a", "c", [(220, 130), (400, 130)]), ("top", "x", [(300, 60), (300, 130)])])
        self.assertIn("搭在对方的线段内部", message_of(gc.check(tee).diagnostics, "G-EDGE"))
        cross = model_with([("l", (40, 200, 60, 60), "rect"), self.A, self.B, ("r", (400, 200, 120, 60), "rect")],
                           [first, ("l", "r", [(100, 230), (400, 230)])])
        rep = gc.check(cross)
        self.assertEqual(rep.diagnostics, [])                             # 交叉是软指标,不是硬规则
        self.assertEqual(rep.soft["crossings"], 1)

    def test_g_nooverlap(self):
        bad = model_with([self.A, ("b", (215, 100, 120, 60), "rect")], [])
        self.assertEqual(rules(gc.check(bad).diagnostics), ["G-NOOVERLAP"])
        ok = model_with([self.A, ("b", (219, 100, 120, 60), "rect")], [])   # 重叠 1px 在容差内
        self.assertEqual(rules(gc.check(ok).diagnostics), [])


class DiagramRuleTest(unittest.TestCase):
    def test_w_lane(self):
        lanes = [("lane0", (48, 152, 400, 400)), ("lane1", (464, 152, 400, 400))]
        ok = model_with([("n1", (150, 200, 168, 60), "rect")], [], "swimlane", lanes)
        self.assertEqual(rules(gc.check(ok).diagnostics), [])
        ride = model_with([("n1", (430, 200, 168, 60), "rect")], [], "swimlane", lanes)   # 压在两道之间
        self.assertIn("横跨泳道边界", message_of(gc.check(ride).diagnostics, "W-LANE"))
        out = model_with([("n1", (950, 200, 100, 60), "rect")], [], "swimlane", lanes)
        self.assertIn("不在任何泳道内", message_of(gc.check(out).diagnostics, "W-LANE"))
        note = model_with([("nt", (48, 480, 816, 60), "note")], [], "swimlane", lanes)   # 便签跨泳道:豁免归属
        self.assertEqual(rules(gc.check(note).diagnostics), [])

    def test_a_bound(self):
        prod = [("prod", (349, 103, 1010, 522))]
        inside = model_with([("bff", (710, 129, 150, 80), "rect")], [], "architecture", prod)
        outside = model_with([("wx", (605, 695, 150, 80), "rect")], [], "architecture", prod)
        self.assertEqual(rules(gc.check(inside).diagnostics) + rules(gc.check(outside).diagnostics), [])
        ride = model_with([("wx", (605, 600, 150, 80), "rect")], [], "architecture", prod)
        self.assertEqual(rules(gc.check(ride).diagnostics), ["A-BOUND"])
        touch = model_with([("wx", (605, 624, 150, 80), "rect")], [], "architecture", prod)   # 压线 1px 在容差内
        self.assertEqual(rules(gc.check(touch).diagnostics), [])

    def test_d_stage(self):
        stages = [("s0", (24, 88, 300, 300)), ("s1", (388, 88, 300, 200))]
        ok = model_with([("n", (100, 150, 150, 60), "rect")], [], "dataflow", stages)
        self.assertEqual(rules(gc.check(ok).diagnostics), [])
        out = model_with([("n", (250, 150, 100, 60), "rect")], [], "dataflow", stages)
        self.assertIn("超出阶段带 s0", message_of(gc.check(out).diagnostics, "D-STAGE"))
        gap = model_with([("n", (330, 150, 40, 60), "rect")], [], "dataflow", stages)       # 中心落在带间隙
        self.assertIn("不在任何阶段带内", message_of(gc.check(gap).diagnostics, "D-STAGE"))

    def test_s_lifeline(self):
        actors = {"A": 300, "B": 600}
        ok = sequence_model(actors, [("A", "B", [(306, 200), (594, 200)])])              # 离生命线 6px
        self.assertEqual(rules(gc.check(ok).diagnostics), [])
        self_msg = sequence_model({"A": 300}, [("A", "A", [(308, 320), (348, 320), (348, 336), (312, 336)])])
        self.assertEqual(rules(gc.check(self_msg).diagnostics), [])                       # 自消息 8px / 12px
        off = sequence_model(actors, [("A", "B", [(320, 260), (594, 260)])])
        self.assertEqual(rules(gc.check(off).diagnostics), ["S-LIFELINE"])
        low = sequence_model(actors, [("A", "B", [(306, 520), (594, 520)])])              # 低于生命线下端:两个端点各报一条
        self.assertEqual(rules(gc.check(low).diagnostics), ["S-LIFELINE", "S-LIFELINE"])

    def test_s_order(self):
        loop = [(308, 200), (348, 200), (348, 216), (312, 216)]
        ok = sequence_model({"A": 300}, [("A", "A", loop), ("A", "A", [(x, y + 56) for x, y in loop])])
        self.assertEqual(rules(gc.check(ok).diagnostics), [])
        shifted = [(x + 300, y) for x, y in loop]
        same = sequence_model({"A": 300, "B": 600}, [("A", "A", loop), ("B", "B", shifted)])   # 两条消息同高
        self.assertEqual(rules(gc.check(same).diagnostics), ["S-ORDER"])


class RepairTest(unittest.TestCase):
    def test_close_route_fixes_diagonal_deterministically(self):
        def build():
            return model_with([("a", (100, 100, 120, 60), "rect"), ("b", (100, 300, 120, 60), "rect")],
                              [("a", "b", [(220, 160), (100, 300)])])
        first, second = build(), build()
        self.assertIn("G-ORTH", rules(gc.check(first).diagnostics))
        log = gc.repair_all(first)
        self.assertEqual(log, {"attempted": 1, "applied": [{"edge": "a->b", "attempt": 1}], "failed": []})
        self.assertEqual(first.edges[0].pts, [(160.0, 160.0), (160.0, 300.0)])   # 两端能对齐 → 直连
        self.assertEqual(rules(gc.check(first).diagnostics), [])
        gc.repair_all(second)
        self.assertEqual(first.edges[0].pts, second.edges[0].pts)                # 同输入同输出

    def test_renderer_near_route_wins_first(self):
        m = model_with([("fk", (200, 208, 340, 12), "bar"), ("a", (720, 172, 340, 84), "rect")],
                       [("fk", "a", [(370, 220), (370, 172)])])                    # 旧的跨列 fork 走法
        m.near_route = lambda model, edge: [(540, 214), (720, 214)]
        log = gc.repair_all(m)
        self.assertEqual(log["applied"], [{"edge": "fk->a", "attempt": 1}])
        self.assertEqual(m.edges[0].pts, [(540, 214), (720, 214)])

    def test_edge_conflict_moves_the_later_edge_only(self):
        m = model_with([("a", (100, 100, 120, 60), "rect"), ("b", (100, 300, 120, 60), "rect"), ("c", (240, 100, 120, 60), "rect")],
                       [("a", "b", [(160, 160), (160, 300)]), ("c", "b", [(300, 160), (300, 250), (160, 250), (160, 299)])])
        log = gc.repair_all(m)
        self.assertEqual([d["edge"] for d in log["applied"]], ["c->b"])
        self.assertEqual(m.edges[0].pts, [(160, 160), (160, 300)])              # 前一条连线不动
        self.assertEqual(m.edges[1].pts, [(300.0, 160.0), (300.0, 230), (190.0, 230), (190.0, 300.0)])
        self.assertEqual(rules(gc.check(m).diagnostics), [])

    WALL = [("s", (400, 100, 100, 60), "rect"), ("t", (400, 300, 100, 60), "rect"), ("o", (380, 200, 140, 40), "rect")]

    def test_outer_route_when_close_routes_are_blocked(self):
        m = model_with(self.WALL, [("s", "t", [(450, 160), (450, 300)])], canvas=(1180, 600))
        log = gc.repair_all(m)
        self.assertEqual(log, {"attempted": 1, "applied": [{"edge": "s->t", "attempt": 2}], "failed": []})
        self.assertEqual(m.edges[0].pts, [(500.0, 130.0), (554, 130.0), (554, 330.0), (500.0, 330.0)])

    def test_unfixable_keeps_original_and_reports(self):
        m = model_with(self.WALL, [("s", "t", [(450, 160), (450, 300)])], canvas=(530, 600))   # 外围通道在画布外
        log = gc.repair_all(m)
        self.assertEqual(log, {"attempted": 1, "applied": [], "failed": [{"edge": "s->t", "attempts": 2}]})
        self.assertEqual(m.edges[0].pts, [(450, 160), (450, 300)])
        self.assertEqual(rules(gc.check(m).diagnostics), ["G-CLEAR"])

    def test_attempt_must_be_1_or_2(self):
        m = model_with([("a", (100, 100, 120, 60), "rect")], [("a", "a", [(130, 130), (190, 130)])])
        with self.assertRaises(ValueError):
            gc.repair_edge(m, m.edges[0], 3)


class FromSvgTest(unittest.TestCase):
    def test_parses_every_marked_kind(self):
        m = gc.from_svg(sample_svg(), "flow")
        self.assertEqual(m.canvas, (1180.0, 600.0))
        self.assertEqual([c.id for c in m.containers], ["lane0"])
        self.assertEqual(sorted(m.nodes), ["d1", "db", "fk", "n1", "nt", "s0"])     # 没标记的徽章块不进模型
        self.assertEqual((m.nodes["d1"].shape.kind, m.nodes["d1"].shape.box), ("diamond", (600.0, 200.0, 200.0, 100.0)))
        self.assertEqual((m.nodes["fk"].shape.kind, m.nodes["nt"].note), ("bar", True))
        self.assertEqual((m.nodes["s0"].shape.kind, m.nodes["s0"].shape.radius), ("circle", 13.0))
        self.assertEqual((m.nodes["db"].shape.kind, m.nodes["db"].shape.box, m.nodes["db"].shape.bulge),
                         ("cylinder", (500.0, 505.0, 150.0, 94.0), 12.0))
        self.assertEqual([(e.id, e.source, e.target) for e in m.edges], [("e0", "n1", "d1"), ("e1", "fk", "db")])
        self.assertEqual(gc.soft_metrics(m), {"crossings": 0, "bends": 2, "max_bends_per_edge": 1, "labels_on_border": 0})

    def test_sequence_markers(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 600">'
               '<rect data-graph-role="node" data-node-id="u" data-shape="lifeline" x="180" y="80" width="240" height="48"/>'
               '<line data-graph-role="decoration" data-lifeline-of="u" x1="300" y1="128" x2="300" y2="500"/>'
               '<path data-graph-role="edge" data-edge-id="m0" data-source="u" data-target="u" '
               'd="M 308 200 L 348 200 L 348 216 L 312 216"/></svg>')
        m = gc.from_svg(svg, "sequence")
        self.assertEqual((m.nodes["u"].shape.kind, m.nodes["u"].shape.span), ("lifeline", (128.0, 500.0)))
        self.assertEqual(gc.check(m).diagnostics, [])

    def test_container_rules_from_markers(self):
        diags = gc.check(gc.from_svg(sample_svg(), "swimlane")).diagnostics
        self.assertEqual({d["rule"] for d in diags}, {"W-LANE"})                     # 只有 n1 在泳道里
        self.assertIn("横跨泳道边界", next(d["message"] for d in diags if d["element"]["node"] == "fk"))  # 粗条压在泳道右边界上
        self.assertNotIn("nt", {d["element"]["node"] for d in diags})               # 便签豁免归属

    def test_svg_side_matches_model_side(self):
        def hand_model(e0_pts):
            m = gc.GeometryModel("flow", (1180, 600))
            m.add_container(gc.GContainer("lane0", (48, 152, 400, 400)))
            m.add_node(gc.GNode("n1", gc.Shape.rect(150, 200, 168, 60)))
            m.add_node(gc.GNode("d1", gc.Shape.diamond(600, 200, 200, 100)))
            m.add_node(gc.GNode("fk", gc.Shape.rect(150, 400, 340, 12, kind="bar")))
            m.add_node(gc.GNode("s0", gc.Shape.circle(590, 135, 13)))
            m.add_node(gc.GNode("db", gc.Shape.cylinder(500, 505, 150, 94, 12)))
            m.add_node(gc.GNode("nt", gc.Shape.rect(48, 560, 166, 30, kind="note"), note=True))
            m.add_edge(gc.GEdge("e0", "n1", "d1", e0_pts))
            m.add_edge(gc.GEdge("e1", "fk", "db", [(490, 406), (575, 406), (575, 505)]))
            return m
        clean = [(318, 230), (600, 230), (600, 250)]
        self.assertEqual(gc.check(gc.from_svg(sample_svg(), "flow")).diagnostics, [])
        self.assertEqual(gc.check(hand_model(clean)).diagnostics, [])
        broken = 'M 318 230 L 592 230 Q 600 230 600 238.0 L 600 320'                 # 终点掉到菱形外面
        self.assertEqual(gc.check(gc.from_svg(sample_svg(broken), "flow")).diagnostics,
                         gc.check(hand_model([(318, 230), (600, 230), (600, 320)])).diagnostics)
        self.assertEqual(rules(gc.check(gc.from_svg(sample_svg(broken), "flow")).diagnostics), ["G-ANCHOR"])


class GateTest(unittest.TestCase):
    """几何契约门入口:标记不全、SVG 解析不了都要拦下,不许空转通过。"""

    def test_passes_when_model_is_complete_and_clean(self):
        self.assertEqual(gc.gate(sample_svg(), "flow", (6, 2)),
                         (True, [], {"crossings": 0, "bends": 2, "max_bends_per_edge": 1, "labels_on_border": 0}))

    def test_fails_when_markers_are_missing(self):
        self.assertEqual(gc.gate(sample_svg(), "flow", (7, 2))[1][0]["rule"], "G-MARK")   # 少一个节点的标记
        unmarked = '<svg xmlns="http://www.w3.org/2000/svg"><rect x="1" y="1" width="9" height="9"/></svg>'
        ok, diags, _ = gc.gate(unmarked, "flow", (6, 2))                                  # 一个标记都没有
        self.assertEqual((ok, [d["rule"] for d in diags]), (False, ["G-MARK"]))
        self.assertIn("节点 0/6、连线 0/2", diags[0]["message"])

    def test_fails_when_svg_cannot_be_parsed(self):
        self.assertEqual(gc.gate("<svg><rect></svg>", "flow", (6, 2))[::2], (False, None))
        self.assertEqual(gc.gate("<svg><rect></svg>", "flow", (6, 2))[1][0]["rule"], "G-PARSE")

    def test_declared_counts(self):
        self.assertEqual(gc.declared_counts("sequence", {"actors": [{}, {}], "messages": [{}]}), (2, 1))
        self.assertEqual(gc.declared_counts("lifecycle", {"states": [{}]}), (1, 0))
        self.assertEqual(gc.declared_counts("architecture", {"components": [{}] * 3, "connections": [{}] * 2}), (3, 2))


class HardeningTest(unittest.TestCase):
    """终审补上的用例:自环、零长度连线、坏路径、与 fireworks 同口径的修复候选、不参与修复的连线、诊断措辞。"""

    A, B = ("a", (100, 100, 120, 60), "rect"), ("b", (100, 300, 120, 60), "rect")

    @staticmethod
    def loop_model():
        """状态图里常见的一幕:状态 s1 带自转移,同时有一条从顶部进入的入边(两个箭头落点只差 1px)。"""
        m = gc.GeometryModel("lifecycle")
        m.add_node(gc.GNode("s0", gc.Shape.circle(590, 135, 13)))
        m.add_node(gc.GNode("s1", gc.Shape.rect(520, 239, 140, 56)))
        m.add_edge(gc.GEdge("0", "s0", "s1", [(590, 149), (590, 239)]))
        m.add_edge(gc.GEdge("1", "s1", "s1", [(660, 267), (686, 267), (686, 223), (590, 223), (590, 238)]))
        return m

    @staticmethod
    def back_model():
        """回到初始:回边的箭头落在初始圆点右侧 8px(布局盒比圆大),需要修复;从圆点顶进又会与直下的入边共线。"""
        m = gc.GeometryModel("lifecycle")
        m.add_node(gc.GNode("s0", gc.Shape.circle(590, 116, 13)))
        m.add_node(gc.GNode("s1", gc.Shape.rect(520, 239, 140, 56)))
        m.add_edge(gc.GEdge("0", "s0", "s1", [(590, 130), (590, 239)]))
        m.add_edge(gc.GEdge("1", "s1", "s0", [(661, 267), (694, 267), (694, 116), (611, 116)]))
        return m

    def test_self_loop_is_left_alone_and_reported(self):
        m = self.loop_model()
        before = list(m.edges[1].pts)
        log = gc.repair_all(m)
        self.assertEqual(log, {"attempted": 0, "applied": [], "failed": []})   # 没有可换的走法:一次都不试,也不计入日志
        self.assertEqual(m.edges[1].pts, before)   # 自环原样保留,没有被"修"成图上看不见的短线
        self.assertIn("s1->s1", message_of(gc.check(m).diagnostics, "G-EDGE"))

    def test_zero_length_edge_is_a_violation(self):
        m = model_with([self.A], [("a", "a", [(160, 130), (160, 130)])])
        diags = gc.check(m).diagnostics
        self.assertEqual(rules(diags), ["G-ORTH"])
        self.assertIn("零长度", diags[0]["message"])

    def test_zero_length_edge_in_svg_fails_the_gate(self):
        svg = sample_svg().replace(f'd="{SAMPLE_E0}"', 'd="M 318 230 L 318 230"')
        ok, diags, _ = gc.gate(svg, "flow", (6, 2))
        self.assertEqual((ok, rules(diags)), (False, ["G-ORTH"]))

    def test_unsupported_path_command_is_a_parse_failure(self):
        svg = sample_svg().replace(f'd="{SAMPLE_E0}"', 'd="m 318 230 l 274 0"')   # 相对坐标:本技能的渲染器从不输出
        ok, diags, soft = gc.gate(svg, "flow", (6, 2))
        self.assertEqual((ok, rules(diags), soft), (False, ["G-PARSE"], None))
        with self.assertRaises(ValueError):
            gc.parse_path_vertices("m 10 10 l 0 140")

    def test_edge_without_path_data_is_reported_not_crashed(self):
        svg = sample_svg().replace(f'd="{SAMPLE_E0}"', 'd=""')
        ok, diags, _ = gc.gate(svg, "flow", (6, 2))
        self.assertEqual((ok, rules(diags)), (False, ["G-PARSE"]))   # 另一条合格的连线不因它崩溃,也不被连坐
        self.assertEqual(diags[0]["element"], {"edge": "n1->d1", "source": "n1", "target": "d1"})   # 点名是哪条连线
        self.assertIn("解析不出坐标", diags[0]["message"])

    def test_repaired_endpoints_stay_on_the_bounding_box_edge(self):
        m = self.back_model()
        log = gc.repair_all(m)
        self.assertEqual([d["attempt"] for d in log["applied"]], [2])
        self.assertEqual(m.edges[1].pts[-1], (603.0, 116.0))   # 圆的右顶点:在外接矩形的边线上,fireworks 不会判成穿盒
        self.assertEqual(gc.check(m).diagnostics, [])

    def test_fireworks_compatible_rejects_points_inside_a_bounding_box(self):
        m = self.back_model()
        self.assertTrue(gc.fireworks_compatible(m, [(694, 116), (603, 116)]))    # 贴着圆的右顶点
        self.assertFalse(gc.fireworks_compatible(m, [(694, 116), (600, 124)]))   # 落在圆弧上:在外接矩形内部

    def test_fireworks_compatible_agrees_with_the_real_collision_check(self):
        """与 fireworks 的碰撞检查逐例对拍(它才是门 4 的裁判):同一个节点、同一条折线,两边结论必须相同。

        只拿 fireworks 当障碍物的形状对拍(矩形、粗条、菱形、圆);圆柱在 fireworks 眼里不是障碍物,契约这边照查,只会更严。
        """
        import random
        import xml.etree.ElementTree as ET
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fireworks"))
        import validate_svg  # noqa: E402  借来的校验器,只读

        rng = random.Random(20261214)
        tally = {True: 0, False: 0}
        for _ in range(600):
            kind = rng.choice(["rect", "bar", "diamond", "circle"])
            w = rng.randint(12, 160)
            h = 12 if kind == "bar" else rng.randint(26, 90)
            x, y = rng.randint(0, 600), rng.randint(0, 400)
            if kind == "circle":
                r = rng.randint(12, 20)
                x, y, w, h = x, y, 2 * r, 2 * r
                el = f'<circle data-graph-role="node" data-node-id="n" data-shape="circle" cx="{x + r}" cy="{y + r}" r="{r}"/>'
                shape = gc.Shape.circle(x + r, y + r, r)
            elif kind == "diamond":
                cx, cy = x + w / 2, y + h / 2
                el = f'<polygon data-graph-role="node" data-node-id="n" data-shape="diamond" points="{cx},{y} {x + w},{cy} {cx},{y + h} {x},{cy}"/>'
                shape = gc.Shape.diamond(x, y, w, h)
            else:
                el = f'<rect data-graph-role="node" data-node-id="n" data-shape="{kind}" x="{x}" y="{y}" width="{w}" height="{h}"/>'
                shape = gc.Shape.rect(x, y, w, h, kind=kind)
            # 起点:贴在外接矩形的边线上、或离边线不到 0.5px(内、外都有)、或在别处;随后 1~3 段正交线段
            px, py = round(rng.uniform(x - 30, x + w + 30), 2), round(rng.uniform(y - 30, y + h + 30), 2)
            edge, delta = rng.choice([x, x + w, y, y + h]), rng.choice([0.0, 0.05, 0.2, 0.49, 0.51, 1.0, 3.0])
            if edge in (x, x + w):
                px = round(edge + rng.choice([-1, 1]) * delta, 2)
            else:
                py = round(edge + rng.choice([-1, 1]) * delta, 2)
            pts = [(px, py)]
            for _ in range(rng.randint(1, 3)):
                last, step = pts[-1], round(rng.uniform(0.5, 80.0), 2) * rng.choice([-1, 1])
                pts.append((last[0], round(last[1] + step, 2)) if rng.random() < 0.5 else (round(last[0] + step, 2), last[1]))
            model = gc.GeometryModel("flow")
            model.add_node(gc.GNode("n", shape))
            root = ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg">' + el
                                 + '<path data-graph-role="edge" data-edge-id="e0" data-source="a" data-target="n" d="'
                                 + "M " + " L ".join(f"{a} {b}" for a, b in pts) + '"/></svg>')
            theirs = not validate_svg.find_collisions(root)
            tally[theirs] += 1
            self.assertEqual(gc.fireworks_compatible(model, pts), theirs, (kind, el, pts))
        self.assertGreater(tally[True], 100)    # 对拍里"兼容"与"不兼容"两类样本都足够多,不是只在一类上一致
        self.assertGreater(tally[False], 100)

    def test_locked_edge_is_not_repaired(self):
        m = model_with([self.A, self.B], [("a", "b", [(220, 160), (100, 300)])])
        m.edges[0].locked = True
        log = gc.repair_all(m)
        self.assertEqual(log, {"attempted": 0, "applied": [], "failed": []})
        self.assertEqual(m.edges[0].pts, [(220, 160), (100, 300)])
        diag = gc.check(m).diagnostics[0]   # 违规原样留给几何门去报,并说明是显式声明所致
        self.assertEqual((diag["rule"], diag["fixable"]), ("G-ORTH", "json"))
        self.assertIn("entry_side", diag["hint"])

    def test_explicit_side_marker_is_read_from_svg(self):
        def svg(e0):
            return sample_svg(e0).replace('data-target="d1"', 'data-target="d1" data-entry-side="right"', 1)
        self.assertEqual([e.locked for e in gc.from_svg(svg(SAMPLE_E0), "flow").edges], [True, False])
        diag = gc.check(gc.from_svg(svg('M 318 230 L 592 230 Q 600 230 600 238.0 L 600 320'), "flow")).diagnostics[0]   # 终点掉到菱形外面
        self.assertEqual((diag["rule"], diag["fixable"]), ("G-ANCHOR", "json"))
        self.assertIn("entry_side", diag["hint"])

    def test_edge_through_unrelated_node_suggests_moving_it(self):
        through = model_with([self.A, ("x", (100, 200, 120, 40), "rect"), self.B], [("a", "b", [(160, 160), (160, 300)])])
        diag = next(d for d in gc.check(through).diagnostics if d["rule"] == "G-CLEAR")
        self.assertEqual((diag["element"]["node"], diag["fixable"]), ("x", "json"))   # 点名被穿过的节点:挪开它可能就解决了
        self.assertIn("调整", diag["hint"])
        own = model_with([self.A, self.B], [("a", "b", [(160, 120), (160, 300)])])
        diag = next(d for d in gc.check(own).diagnostics if d["rule"] == "G-CLEAR")
        self.assertEqual((diag["element"]["node"], diag["fixable"]), ("a", "renderer"))   # 穿过的是自己的起点节点:确实是渲染器的问题
        self.assertIn("改图无效", diag["hint"])


class LabelRuleTest(unittest.TestCase):
    """标签硬规则(L-*):不压节点、不压线、不压别的标签;漏打标记报 L-MARK;跨容器边线只记软指标。"""

    @staticmethod
    def svg(labels):
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1180 600">'
                '<rect data-graph-role="container" data-container-id="lane0" x="48" y="152" width="400" height="400"/>'
                '<rect data-graph-role="node" data-node-id="n1" data-shape="rect" x="150" y="200" width="168" height="60"/>'
                '<rect data-graph-role="node" data-node-id="n2" data-shape="rect" x="600" y="200" width="168" height="60"/>'
                '<path data-edge-id="e0" data-source="n1" data-target="n2" d="M 318 230 L 599 230"/>'
                + "".join(f'<text data-graph-role="label" data-graph-bounds="{b}" data-label-of="{e}" x="0" y="0" '
                          f'font-size="14" text-anchor="middle">{t}</text>' for b, t, e in labels)
                + '</svg>')

    def test_clean_label_passes_and_is_parsed(self):
        m = gc.from_svg(self.svg([("430 200 486 215", "驳回", "e0")]), "flow")
        self.assertEqual([(l.text, l.frame, l.edge) for l in m.labels], [("驳回", (430.0, 200.0, 486.0, 215.0), "e0")])
        self.assertEqual(gc.check(m).diagnostics, [])

    def test_label_on_a_node(self):
        diag = gc.check(gc.from_svg(self.svg([("260 205 316 220", "驳回", "e0")]), "flow")).diagnostics[0]
        self.assertEqual((diag["rule"], diag["element"], diag["fixable"]),
                         ("L-NODE", {"label": "驳回", "edge": "e0", "node": "n1"}, "renderer"))
        self.assertIn("标签「驳回」压住了节点 n1", diag["message"])

    def test_label_on_an_edge_including_its_own(self):
        diag = gc.check(gc.from_svg(self.svg([("430 222 486 238", "驳回", "e0")]), "flow")).diagnostics[0]
        self.assertEqual((diag["rule"], diag["element"]["other"]), ("L-EDGE", "n1->n2"))
        self.assertIn("压在了连线 n1->n2 上", diag["message"])

    def test_label_on_another_label(self):
        m = gc.from_svg(self.svg([("430 200 486 215", "重新提交", "e0"), ("440 205 496 220", "驳回", "e0")]), "flow")
        self.assertEqual([(d["rule"], d["element"]["label"], d["element"]["other"]) for d in gc.check(m).diagnostics],
                         [("L-LABEL", "重新提交", "驳回")])

    def test_clearance_is_two_pixels(self):
        two = gc.check(gc.from_svg(self.svg([("430 213 486 228", "驳回", "e0")]), "flow")).diagnostics       # 字框底离线正好 2px
        closer = gc.check(gc.from_svg(self.svg([("430 213.5 486 228.5", "驳回", "e0")]), "flow")).diagnostics  # 1.5px
        self.assertEqual((rules(two), rules(closer)), ([], ["L-EDGE"]))

    def test_crossing_a_container_border_is_only_a_soft_metric(self):
        m = gc.from_svg(self.svg([("430 200 486 215", "驳回", "e0")]), "flow")        # 字框 430–486 跨了 lane0 的右边线 x=448
        self.assertEqual(gc.soft_metrics(m)["labels_on_border"], 1)
        m.diagram_type = "swimlane"                                                  # 泳道图的泳道边线不算
        self.assertEqual(gc.soft_metrics(m)["labels_on_border"], 0)
        inside = gc.from_svg(self.svg([("300 200 356 215", "驳回", "e0")]), "flow")  # 整个在容器里
        self.assertEqual(gc.soft_metrics(inside)["labels_on_border"], 0)

    def test_declared_labels_counts_labeled_edges_and_messages(self):
        self.assertEqual(gc.declared_labels("flow", {"edges": [{"from": "a", "to": "b", "label": "驳回"},
                                                                {"from": "b", "to": "a"}, {"label": "  "}]}), 1)
        self.assertEqual(gc.declared_labels("sequence", {"messages": [{"label": ["登录", "校验"]}, {"label": " "}, {}]}), 1)
        self.assertEqual(gc.declared_labels("lifecycle", {}), 0)

    def test_gate_reports_missing_label_markers(self):
        svg = sample_svg().replace("</svg>", '<text data-graph-role="label" data-graph-bounds="700 100 728 115" '
                                              'data-label-of="e0" x="714" y="115" font-size="14" text-anchor="middle">驳回</text></svg>')
        self.assertEqual(gc.gate(svg, "flow", (6, 2), 1)[::2],
                         (True, {"crossings": 0, "bends": 2, "max_bends_per_edge": 1, "labels_on_border": 0}))
        ok, diags, soft = gc.gate(svg, "flow", (6, 2), 2)
        self.assertEqual((ok, rules(diags), soft["labels_on_border"]), (False, ["L-MARK"], 0))
        self.assertIn("标签 1/2", diags[0]["message"])


if __name__ == "__main__":
    unittest.main()
