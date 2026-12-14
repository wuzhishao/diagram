"""渲染器接入修复阶梯的回写测试:修复结果必须写回路由、画进 SVG(五个渲染器各一例)。

做法:在渲染器装完几何模型之后,人为把其中一条本来合格的连线改成两点斜线(两端都在轮廓上,只是斜),
再走渲染器自己的修复流程;断言被修复的恰好是"这条 + 改之前就有违规的"、修复后的折线确实出现在 SVG 里、整张图过几何契约门。
运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import copy
import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

import geometry_contract as gc  # noqa: E402
import architecture_renderer, dataflow_renderer, flow_renderer, lifecycle_renderer, renderer  # noqa: E402
from geometry import rounded_path  # noqa: E402

EXAMPLES = SCRIPTS.parent / "examples"


def render_with_one_broken_edge(cls, example, prepare):
    """返回 (图型, 输入 JSON, SVG 文本, 被改坏的连线, 应当被修复的连线名列表, 修复记录)。"""
    data = json.loads((EXAMPLES / example).read_text(encoding="utf-8"))
    original, seen = cls.geometry_model, {}

    def patched(self):
        model = original(self)
        clean = [e.name for e in model.edges if not gc.check_edge(model, e)]
        edge = next(e for e in model.edges if e.name in clean
                    and abs(model.nodes[e.source].shape.cx - model.nodes[e.target].shape.cx) > 2)
        s, t = model.nodes[edge.source].shape, model.nodes[edge.target].shape
        edge.pts = [(s.cx, s.box[1] + s.box[3]), (t.cx, t.box[1])]  # 源底中 → 目标顶中:两端都在轮廓上,只是斜
        seen["edge"] = edge
        seen["expected"] = [e.name for e in model.edges if e.name not in clean or e is edge]
        return model

    cls.geometry_model = patched
    try:
        r = cls(data)
        prepare(r)
    finally:
        cls.geometry_model = original
    return data["diagram_type"], data, r.render(), seen["edge"], seen["expected"], r.repair_log


class RendererRepairWriteBackTest(unittest.TestCase):
    def check(self, cls, example, prepare):
        dtype, data, svg, edge, expected, log = render_with_one_broken_edge(cls, example, prepare)
        self.assertEqual([d["edge"] for d in log["applied"]], expected)   # 修复的恰好是:改坏的这一条 + 改之前就有违规的
        self.assertIn(f'd="{rounded_path(edge.pts)}"', svg)               # 修复后的折线确实画进了 SVG
        ok, diags, _ = gc.gate(svg, dtype, gc.declared_counts(dtype, data))
        self.assertEqual((ok, diags), (True, []))

    def test_flow(self):
        self.check(flow_renderer.FlowRenderer, "flow-parallel.json", lambda r: (r.layout(), r.route_all()))

    def test_swimlane(self):
        self.check(renderer.Renderer, "swimlane-order-fulfillment.json",
                   lambda r: (r.layout(), r.route_all(), r.repair()))

    def test_lifecycle(self):
        self.check(lifecycle_renderer.LifecycleRenderer, "lifecycle-leave.json", lambda r: (r.validate(), r.layout()))

    def test_architecture(self):
        self.check(architecture_renderer.ArchRenderer, "arch-webapp.json", lambda r: (r.validate(), r.layout()))

    def test_dataflow(self):
        self.check(dataflow_renderer.DataflowRenderer, "dataflow-etl.json", lambda r: (r.validate(), r.layout()))


EXPLICIT_SIDE = {
    "diagram_type": "swimlane", "title": "显式右进", "subtitle": "", "lanes": ["甲", "乙"],
    "phases": [{"label": None, "rows": [1, 1]}],
    "nodes": [{"id": "a", "label": ["源"], "lane": 0, "phase": 0, "row": 0},
              {"id": "b", "label": ["目标"], "lane": 0, "phase": 0, "row": 1}],
    "edges": [{"from": "a", "to": "b", "label": "右进", "entry_side": "right"}],
}


class ExplicitSideTest(unittest.TestCase):
    """显式 entry_side 的连线不参与自动修复(泳道图)。

    源在目标正上方时,右进的 L 形走法会横穿目标本体(渲染器这条走法的既有缺陷)。自动修复不得悄悄把它改成
    直连顶进——那等于抹掉使用者明确要求的形态;应当原样输出,由几何契约门拒绝交付,并指明问题出在显式声明上。
    """

    def test_explicit_side_edge_is_left_to_the_gate(self):
        r = renderer.Renderer(copy.deepcopy(EXPLICIT_SIDE))
        r.layout()
        r.route_all()
        declared = list(r.d["edges"][0]["_pts"])
        r.repair()
        self.assertEqual(r.repair_log, {"attempted": 0, "applied": [], "failed": []})
        self.assertEqual(r.d["edges"][0]["_pts"], declared)               # 走法没被改写
        ok, diags, _ = gc.gate(r.render(), "swimlane", gc.declared_counts("swimlane", r.d))   # 终审门只看最终 SVG
        self.assertEqual((ok, [(d["rule"], d["element"].get("node"), d["fixable"]) for d in diags]),
                         (False, [("G-CLEAR", "b", "json")]))
        self.assertIn("entry_side", diags[0]["hint"])


if __name__ == "__main__":
    unittest.main()
