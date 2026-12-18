"""共享标签放置库单元测试:字框、候选顺序、确定性、首选优先、硬与软的区分、放不下。

运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.geometry_contract import GContainer, GEdge, GNode, GeometryModel, Shape  # noqa: E402
from lib.label_placement import FRACTIONS, LabelField, label_attrs, label_field, text_box  # noqa: E402


def r6(box):
    return tuple(round(v, 6) for v in box)


def field(nodes=(), edges=(), borders=(), names=None):
    return LabelField(dict(nodes), list(edges), list(borders), names or {})


LINE = [("e0", [(100.0, 100.0), (300.0, 100.0)])]
ETL = [(214.0, 187.0), (290.0, 187.0), (290.0, 173.0), (366.0, 173.0)]   # 数据流图里典型的跨阶段连线


class TextBoxTest(unittest.TestCase):
    def test_box_follows_anchor_and_metrics(self):
        self.assertEqual(r6(text_box(100, 50, "建模", 14, "middle")), (86.0, 37.96, 114.0, 53.5))
        self.assertEqual(r6(text_box(100, 50, "建模", 14, "start")), (100.0, 37.96, 128.0, 53.5))
        self.assertEqual(r6(text_box(100, 50, "建模", 14, "end")), (72.0, 37.96, 100.0, 53.5))


class CandidateOrderTest(unittest.TestCase):
    def test_longest_segment_first_and_above_the_line(self):
        placed = field(edges=LINE).place("e0", LINE[0][1], "驳回", 14)
        self.assertEqual((placed.x, placed.y, placed.anchor), (200, 90, "middle"))
        self.assertEqual(r6(placed.box), (186.0, 77.96, 214.0, 93.5))    # 字框底离线 6.5px(取整后不少于 6)

    def test_falls_below_the_line_when_above_is_blocked(self):
        placed = field([("n", (150.0, 60.0, 250.0, 97.0))], LINE).place("e0", LINE[0][1], "驳回", 14)
        self.assertEqual((placed.x, placed.y), (200, 118))
        self.assertAlmostEqual(placed.box[1], 105.96, places=6)          # 字框顶离线约 6px

    def test_vertical_segment_tries_the_right_side_first(self):
        pts = [(100.0, 100.0), (100.0, 200.0)]
        placed = field(edges=[("e0", pts)]).place("e0", pts, "建模", 14)
        self.assertEqual((placed.x, placed.y), (120, 154))
        self.assertEqual(placed.box[0], 106.0)                            # 字框左边离线 6px

    def test_fractions_include_both_ends(self):
        self.assertEqual(FRACTIONS, (0.5, 0.25, 0.75, 0.0, 1.0))

    def test_corner_candidate_lands_between_two_borders(self):
        """跨阶段连线的标签:只有以拐点为中心,才能落在两条阶段带边线之间。"""
        borders = [("src", (24.0, 107.0, 252.0, 410.0)), ("etl", (328.0, 107.0, 556.0, 282.0))]
        f = field([("mysql", (63.0, 147.0, 213.0, 227.0))], [("e0", ETL)], borders)
        placed = f.place("e0", ETL, "全量/增量", 14)
        self.assertGreater(placed.box[0], 252.0)
        self.assertLess(placed.box[2], 328.0)
        self.assertEqual(f.on_border, [])

    def test_corner_candidate_is_rejected_when_the_other_segment_runs_through_it(self):
        box = text_box(290, 178, "全量/增量", 14, "middle")             # 以拐点为中心、贴在上段横线上方
        self.assertEqual(field(edges=[("e0", ETL)]).hard_problem(box), ("edge", "e0"))

    def test_border_crossing_is_only_a_fallback_and_is_recorded(self):
        borders = [("l", (-100.0, 0.0, 340.0, 800.0)), ("m", (240.0, 0.0, 60.0, 800.0)), ("r", (300.0, 0.0, 40.0, 800.0))]
        f = field(edges=[("e0", ETL)], borders=borders)                 # 三个容器的边线让每个候选都跨线
        placed = f.place("e0", ETL, "全量/增量", 14)
        self.assertEqual((placed.x, placed.y), (252, 178))              # 第一个硬干净的候选
        self.assertEqual(f.on_border, ["全量/增量"])


class PreferTest(unittest.TestCase):
    def test_prefer_wins_when_hard_clean_even_if_it_crosses_a_border(self):
        f = field(edges=LINE, borders=[("lane", (110.0, 0.0, 220.0, 300.0))])
        placed = f.place("e0", LINE[0][1], "驳回", 14, prefer=(120, 90, "middle"))
        self.assertEqual((placed.x, placed.y, placed.anchor), (120, 90, "middle"))
        self.assertEqual(f.on_border, ["驳回"])

    def test_prefer_dropped_when_it_hits_a_node(self):
        f = field([("n", (60.0, 60.0, 140.0, 130.0))], LINE)
        placed = f.place("e0", LINE[0][1], "驳回", 14, prefer=(120, 90, "middle"))
        self.assertEqual((placed.x, placed.y), (200, 90))                # 落到标准候选:中点、线上方

    def test_label_avoids_an_already_placed_label(self):
        pts = [(400.0, 100.0), (600.0, 100.0)]
        f = field(edges=LINE + [("e1", pts)])
        f.place("e0", LINE[0][1], "甲", 14, prefer=(390, 90, "middle"))   # 右端探出到 x=397
        f.place("e1", pts, "乙", 14, prefer=(405, 90, "middle"))          # 与「甲」重叠
        self.assertEqual(f.placed[1][1][0], 493.0)                       # 落到标准候选:中点 500

    def test_later_label_falls_below_when_the_first_one_took_the_place(self):
        close = [("e0", LINE[0][1]), ("e1", [(100.0, 104.0), (300.0, 104.0)])]

        def build():
            f = field(edges=close)
            f.place("e0", close[0][1], "甲", 14)
            f.place("e1", close[1][1], "乙", 14)
            return f

        first, second = build(), build()
        self.assertEqual(first.placed, second.placed)                    # 同输入同输出
        self.assertGreater(first.placed[1][1][1], 104.0)                 # 第二个标签落到了自己那条线的下方


class BlockedTest(unittest.TestCase):
    def test_returns_none_and_reports_the_blocker(self):
        text = "很长很长的标签放不下"
        pts = [(100.0, 100.0), (110.0, 100.0)]
        f = field([("l", (0.0, 0.0, 95.0, 200.0)), ("r", (115.0, 0.0, 300.0, 200.0))], [("e0", pts)], names={"e0": "a->b"})
        self.assertIsNone(f.place("e0", pts, text, 14))
        self.assertEqual(f.blocked, [{"edge": "e0", "label": text, "reason": ("node", "l")}])
        self.assertEqual(f.collision_errors(), [
            "label-collision: 连线 e0(a->b) 的标签「很长很长的标签放不下」找不到不压节点、不压线的位置"
            "(候选位置都碰到了 节点 l);请缩短标签,或调整布局让出空间"])


class LabelFieldFromModelTest(unittest.TestCase):
    def test_takes_nodes_edges_names_and_containers_from_the_model(self):
        m = GeometryModel("dataflow")
        m.add_container(GContainer("etl", (328.0, 107.0, 228.0, 175.0)))
        m.add_node(GNode("clean", Shape.rect(367.0, 147.0, 150.0, 80.0)))
        m.add_edge(GEdge("e0", "mysql", "clean", [(214.0, 187.0), (366.0, 187.0)]))
        f = label_field(m)
        self.assertEqual(f.nodes, {"clean": (367.0, 147.0, 517.0, 227.0)})
        self.assertEqual(f.edges, [("e0", [(214.0, 187.0), (366.0, 187.0)])])
        self.assertEqual(f.names, {"e0": "mysql->clean"})
        self.assertEqual(f.borders, [("etl", (328.0, 107.0, 556.0, 282.0))])
        self.assertEqual(label_field(m, borders=[]).borders, [])

    def test_label_attrs_mark_the_box_and_the_edge(self):
        placed = field(edges=LINE).place("e3", LINE[0][1], "驳回", 14)
        self.assertEqual(label_attrs(placed, "e3"),
                         ' data-graph-role="label" data-graph-bounds="186.0 78.0 214.0 93.5" data-label-of="e3"')


class CanvasAndDegenerateTest(unittest.TestCase):
    def test_a_label_that_would_leave_the_canvas_goes_to_the_other_side(self):
        """竖段本来先试右侧;右侧已在画布外时改放左侧,而不是把标签推出画布(fireworks 会拒绝)。"""
        pts = [(204.0, 100.0), (204.0, 300.0)]                  # 竖段离画布右缘只有 6px
        f = LabelField({}, [("e0", pts)], canvas=(210.0, 600.0))
        placed = f.place("e0", pts, "驳回", 14)
        self.assertEqual(r6(placed.box), (170.0, 191.96, 198.0, 207.5))     # 字框在竖段左侧、整个落在画布内

    def test_prefer_outside_the_canvas_is_dropped(self):
        pts = [(204.0, 100.0), (204.0, 300.0)]
        f = LabelField({}, [("e0", pts)], canvas=(210.0, 600.0))
        placed = f.place("e0", pts, "驳回", 14, prefer=(224, 200, "middle"))   # 首选位置的字框伸到画布外
        self.assertEqual(placed.box[2], 198.0)

    def test_canvas_comes_from_the_model(self):
        m = GeometryModel("lifecycle", canvas=(1180.0, 616.0))
        self.assertEqual(label_field(m).canvas, (1180.0, 616.0))

    def test_edge_without_any_segment_is_reported_not_crashed(self):
        """连线没有线段(单点、全零长度)时没有候选:要报出原因,不能在报错这一步自己崩溃。"""
        f = LabelField({}, [("e0", [(100.0, 100.0)])], names={"e0": "a->b"})
        self.assertIsNone(f.place("e0", [(100.0, 100.0)], "驳回", 14))
        self.assertEqual(f.collision_errors(), [
            "label-collision: 连线 e0(a->b) 的标签「驳回」所在的连线是零长度(没有可以放标签的线段);请调整图,让这条线有长度"])


if __name__ == "__main__":
    unittest.main()
