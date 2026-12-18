"""层内排序候选评分的单元测试:交叉计数、同层穿越、选优结果里的分数是否属实。

运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import candidate_scorer  # noqa: E402


def crossings(layers, edges):
    return candidate_scorer.score(layers, edges)["crossings"]


class CrossingCountTest(unittest.TestCase):
    def test_classic_crossing_between_two_layers_is_counted(self):
        """上下两层各两个节点、交叉连:最典型的交叉,必须计 1。"""
        layers = [["a", "b"], ["c", "d"]]
        self.assertEqual(crossings(layers, [("a", "d"), ("b", "c")]), 1)

    def test_uncrossed_edges_are_not_counted(self):
        layers = [["a", "b"], ["c", "d"]]
        self.assertEqual(crossings(layers, [("a", "c"), ("b", "d")]), 0)

    def test_edges_sharing_an_endpoint_do_not_cross(self):
        layers = [["a", "b"], ["c", "d"]]
        self.assertEqual(crossings(layers, [("a", "c"), ("a", "d"), ("b", "d")]), 0)

    def test_long_edge_is_judged_on_every_layer_it_passes(self):
        """跨两层的长边:按它经过的每一层与那一层的边比较,位置在两端之间线性插值。"""
        layers = [["a", "b"], ["c", "d"], ["e", "f"]]       # a→f 在第 1 层位于 c、d 之间
        self.assertEqual(crossings(layers, [("a", "f"), ("d", "e")]), 1)     # d→e 与它换位:相交
        self.assertEqual(crossings(layers, [("a", "f"), ("c", "e")]), 0)     # c→e 始终在它上方:不相交

    def test_swap_tied_at_a_middle_layer_is_still_a_crossing(self):
        """两条长边在中间层恰好并列(对称的 X):位置先在一侧、并列、再到另一侧,仍是交叉。"""
        layers = [["a", "b"], ["c", "d"], ["e", "f"]]
        self.assertEqual(crossings(layers, [("a", "f"), ("b", "e")]), 1)
        self.assertEqual(crossings(layers, [("a", "f"), ("b", "d")]), 0)     # 只在一端并列、随即分开:不算

    def test_edges_in_disjoint_layer_ranges_do_not_cross(self):
        layers = [["a"], ["b"], ["c"]]
        self.assertEqual(crossings(layers, [("a", "b"), ("b", "c")]), 0)

    def test_backward_edges_are_judged_like_any_other_edge(self):
        """回边按方向归一后比较:谁在上层谁在下层,不看成负长度。"""
        layers = [["a", "b"], ["c", "d"]]
        self.assertEqual(crossings(layers, [("d", "a"), ("c", "b")]), 1)     # a—d 与 b—c 交叉
        self.assertEqual(crossings(layers, [("d", "b"), ("c", "a")]), 0)     # a—c 与 b—d 平行


class PassThroughTest(unittest.TestCase):
    def test_same_layer_edge_with_a_node_in_between_is_counted(self):
        """同层边 a→b 中间隔着 m:不论在第几层都要计(每个被隔开的节点记 50)。"""
        self.assertEqual(candidate_scorer.score([["a", "m", "b"]], [("a", "b")])["pass_through"], 50)
        self.assertEqual(candidate_scorer.score([["s"], ["a", "m", "b"]], [("a", "b")])["pass_through"], 50)

    def test_same_layer_edge_with_nothing_in_between_is_free(self):
        self.assertEqual(candidate_scorer.score([["s"], ["a", "b"]], [("a", "b")])["pass_through"], 0)


class BestOrderTest(unittest.TestCase):
    def test_reported_score_of_the_winner_is_truthful(self):
        """选优结果里报告的分数必须是真的:三个候选相同时输入序胜出,它的同层穿越不能报成 0。"""
        result = candidate_scorer.best([["a", "m", "b"]], [("a", "b")])
        self.assertEqual((result["name"], result["score"]["pass_through"]), ("identity", 50))

    def test_ordering_with_a_crossing_loses_to_a_crossing_free_one(self):
        """输入序有交叉时,选出来的顺序必须没有交叉。"""
        result = candidate_scorer.best([["a", "b"], ["c", "d"]], [("a", "d"), ("b", "c")])
        self.assertEqual(crossings(result["layers"], [("a", "d"), ("b", "c")]), 0)

    def test_crossings_decide_when_spans_tie(self):
        """平均跨度并列时只能靠交叉数分胜负:有交叉的输入序必须输给无交叉的排法。(修复前的评分器在这里会选输入序。)"""
        layers = [["a", "b", "c"], ["d", "e"]]
        edges = [("d", "e"), ("b", "e"), ("d", "a"), ("d", "c")]
        self.assertEqual(candidate_scorer.score(layers, edges), {"crossings": 1, "pass_through": 0, "avg_span": 1.5})   # 输入序:有 1 个交叉
        result = candidate_scorer.best(layers, edges)
        self.assertEqual(result["layers"], [["a", "c", "b"], ["d", "e"]])
        self.assertEqual(result["score"], {"crossings": 0, "pass_through": 0, "avg_span": 1.5})                         # 胜出序:跨度相同,交叉为 0


if __name__ == "__main__":
    unittest.main()
