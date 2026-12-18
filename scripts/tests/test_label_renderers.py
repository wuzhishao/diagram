"""连线标签接入的测试(五个渲染器 + 时序图):标签带标记、过几何契约门的标签规则、放不下时报错。

运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

import geometry_contract as gc  # noqa: E402
import architecture_renderer, dataflow_renderer, flow_renderer, lifecycle_renderer, renderer, seq_renderer  # noqa: E402

EXAMPLES = SCRIPTS.parent / "examples"


def load(example):
    return json.loads((EXAMPLES / example).read_text(encoding="utf-8"))


def gate(svg, dtype, data):
    """渲染结果过几何契约门(含标签规则)。"""
    return gc.gate(svg, dtype, gc.declared_counts(dtype, data), gc.declared_labels(dtype, data))


def label_boxes(svg):
    """SVG 里全部连线标签的字框:(左, 上, 右, 下)。"""
    return [tuple(float(x) for x in m.group(1).split())
            for m in re.finditer(r'<text data-graph-role="label" data-graph-bounds="([^"]+)"', svg)]


def intersects(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def corners(edge):
    """连线的拐点:SVG 解析出来的折线带着圆角产生的共线点,断言走法之前先去掉。"""
    return gc._simplify(edge.pts)


def assert_labels_clean(test, svg, dtype, data, errors):
    """标签带齐标记、过门(硬规则零违规、没有标签跨容器边线)、没有一个标签压在节点上,fireworks 的几何与构图检查也挑不出毛病。"""
    test.assertEqual(errors, [])
    ok, diags, soft = gate(svg, dtype, data)
    test.assertEqual((ok, diags, soft["labels_on_border"]), (True, [], 0))
    test.assertEqual(len(label_boxes(svg)), gc.declared_labels(dtype, data))
    for lab in gc.from_svg(svg, dtype).labels:
        for nid, node in gc.from_svg(svg, dtype).nodes.items():
            if node.shape.kind == "lifeline":
                continue
            x, y, w, h = node.shape.box
            test.assertFalse(intersects(lab.frame, (x, y, x + w, y + h)), f"标签「{lab.text}」压住了节点 {nid}")
    # 渲染器按 3px 放标签,契约门与 fireworks 按 2px 复核:三者的结论必须一致,否则会出现"渲染器放好了、门却拒绝"
    import xml.etree.ElementTree as ET
    sys.path.insert(0, str(SCRIPTS / "fireworks"))
    import validate_svg  # noqa: E402  借来的校验器,只读
    root = ET.fromstring(svg)
    test.assertEqual(validate_svg.geometry_check(root) + validate_svg.composition_check(root), [])


def exit_code_when_render_adds_errors(test, module, renderer_class, example):
    """标签是在 render() 里放的:渲染阶段追加的错误必须拦住出图(主流程渲染后再查一次错误表)。"""
    original = renderer_class.render

    def render_then_fail(self):
        svg = original(self)
        self.errors.append("label-collision: 测试用")
        return svg

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "x.svg"
        src = Path(td) / "input.json"                       # example 可以是示例文件名,也可以是一个现成的字典
        if isinstance(example, dict):
            src.write_text(json.dumps(example, ensure_ascii=False), encoding="utf-8")
        else:
            src = EXAMPLES / example
        argv = ["x", str(src), str(out)]
        sinks = [io.TextIOWrapper(io.BytesIO(), encoding="utf-8") for _ in range(2)]   # 渲染器的主流程会把标准输出、标准错误换成 utf-8 包装
        with mock.patch.object(renderer_class, "render", render_then_fail), mock.patch.object(sys, "argv", argv), \
                mock.patch.object(sys, "stdout", sinks[0]), mock.patch.object(sys, "stderr", sinks[1]):
            with test.assertRaises(SystemExit) as stop:
                module.main()
            test.assertEqual(stop.exception.code, 1)
            sys.stderr.flush()   # 渲染器的主流程把标准错误换成了带缓冲的包装,不刷进去就读不到
            test.assertIn("label-collision: 测试用", sys.stderr.buffer.getvalue().decode("utf-8"))
        test.assertFalse(out.exists())


class ArchitectureLabelTest(unittest.TestCase):
    """只依赖公开的示例和一个合成的示例:别人克隆仓库之后,这些测试也要能跑。"""

    # 合成示例复刻了一张不公开的基线里的几种连线:同层相邻且带标签、跨两层的右出右进、带边界框
    ARCH = {
        "diagram_type": "architecture", "title": "标签让位", "subtitle": "",
        "layers": [{"id": "l0", "label": "接入"}, {"id": "l1", "label": "服务"}, {"id": "l2", "label": "数据"}],
        "components": [
            {"id": "gw", "type": "backend", "label": ["网关"], "layer": "l0"},
            {"id": "web", "type": "frontend", "label": ["前端"], "layer": "l0"},
            {"id": "ord", "type": "backend", "label": ["下单"], "layer": "l1"},
            {"id": "pay", "type": "backend", "label": ["支付"], "layer": "l1"},
            {"id": "db", "type": "database", "label": ["订单库"], "layer": "l2"},
            {"id": "ext", "type": "external", "label": ["外部渠道"]},
        ],
        "connections": [
            {"from": "web", "to": "gw", "label": "请求"},
            {"from": "gw", "to": "ord"},
            {"from": "ord", "to": "pay", "label": "创建支付单"},
            {"from": "pay", "to": "db", "label": "落库"},
            {"from": "pay", "to": "ext", "label": "渠道下单"},
        ],
        "boundaries": [{"id": "zone", "label": "内部域", "kind": "region", "wraps": ["gw", "web", "ord", "pay", "db"]}],
    }

    def render(self, data):
        r = architecture_renderer.ArchRenderer(data)
        r.validate()
        r.layout()
        return r, r.render()

    def test_labels_are_marked_and_pass_the_gate(self):
        for data in (self.ARCH, load("arch-webapp.json")):
            with self.subTest(title=data["title"]):
                r, svg = self.render(data)
                assert_labels_clean(self, svg, "architecture", data, r.errors)
        _r, svg = self.render(self.ARCH)
        self.assertIn("渠道下单", [lab.text for lab in gc.from_svg(svg, "architecture").labels])   # 这种标签以前整段被源节点盖住

    def test_neighbours_make_room_for_a_label(self):
        r, _svg = self.render(self.ARCH)
        left, right = sorted((r.nodes["ord"], r.nodes["pay"]), key=lambda n: n["x"])
        self.assertGreaterEqual(right["x"] - left["x"] - left["w"], 70 + 12)     # "创建支付单"宽 70px

    def test_boundary_tag_is_light_with_coloured_text(self):
        _r, svg = self.render(self.ARCH)
        self.assertIn('height="26" rx="6" fill="#FFFFFF" stroke="#546E7A" stroke-width="1.5"/>', svg)
        self.assertIn('font-size="14" font-weight="bold" fill="#546E7A">内部域</text>', svg)

    def test_errors_added_during_render_stop_the_renderer(self):
        exit_code_when_render_adds_errors(self, architecture_renderer, architecture_renderer.ArchRenderer, self.ARCH)


class DataflowLabelTest(unittest.TestCase):
    def render(self, example="dataflow-etl.json", mutate=None):
        data = load(example)
        if mutate:
            mutate(data)
        r = dataflow_renderer.DataflowRenderer(data)
        r.validate()
        r.layout()
        return data, r, r.render()

    def test_labels_are_marked_and_pass_the_gate(self):
        for example in ("dataflow-etl.json", "dataflow-tracking.json"):
            with self.subTest(example=example):
                data, r, svg = self.render(example)
                assert_labels_clean(self, svg, "dataflow", data, r.errors)

    def test_edge_to_a_target_above_enters_from_the_bottom(self):
        data, r, svg = self.render()
        edge = next(e for e in gc.from_svg(svg, "dataflow").edges if e.source == "logs" and e.target == "clean")
        logs, clean = r.nodes["logs"], r.nodes["clean"]
        pts = corners(edge)
        self.assertEqual(len(pts), 3)
        self.assertEqual((pts[0][0], pts[0][1]), (logs["x"] + logs["w"] + 1, logs["y"] + logs["h"] // 2))
        self.assertEqual((pts[1][0], pts[2][0]), (clean["x"] + clean["w"] // 2,) * 2)
        self.assertEqual(pts[2][1], clean["y"] + clean["h"] + 1)

    def test_edge_falls_back_to_the_corridor_when_the_l_shape_is_blocked(self):
        def block(data):
            data["nodes"].append({"id": "blk", "label": ["挡路"], "stage": "etl"})   # 落在 clean 正下方,挡住 L 形的竖段
        data, r, svg = self.render(mutate=block)
        edge = next(e for e in gc.from_svg(svg, "dataflow").edges if e.source == "logs" and e.target == "clean")
        pts = corners(edge)
        self.assertEqual(len(pts), 4)                                               # 列间隙走廊走法
        self.assertEqual(pts[-1], (r.nodes["clean"]["x"] - 1, pts[-2][1]))

    def test_stage_gap_makes_room_for_the_widest_label(self):
        _data, r, _svg = self.render()
        src, etl = r.stage_bands[0], r.stage_bands[1]
        self.assertGreaterEqual(etl["x"] - (src["x"] + src["w"]), 64 + 12)          # "全量/增量"宽约 64px

    def test_errors_added_during_render_stop_the_renderer(self):
        exit_code_when_render_adds_errors(self, dataflow_renderer, dataflow_renderer.DataflowRenderer, "dataflow-etl.json")


class LifecycleLabelTest(unittest.TestCase):
    def render(self, example="lifecycle-leave.json"):
        data = load(example)
        r = lifecycle_renderer.LifecycleRenderer(data)
        r.validate()
        r.layout()
        return data, r, r.render()

    def test_labels_are_marked_visible_and_pass_the_gate(self):
        leave_svg = ""
        for example in ("lifecycle-leave.json", "lifecycle-order-pay.json"):
            with self.subTest(example=example):
                data, r, svg = self.render(example)
                assert_labels_clean(self, svg, "lifecycle", data, r.errors)
                leave_svg = leave_svg or svg
        leave = gc.from_svg(leave_svg, "lifecycle")
        box = next(lab.frame for lab in leave.labels if lab.text == "进入待办")     # 之前它整段压在源节点"待审批"下面
        pts = corners(next(e for e in leave.edges if e.source == "s1" and e.target == "sw"))
        stem = max((seg for seg in zip(pts, pts[1:]) if seg[0][0] == seg[1][0]), key=lambda s: abs(s[1][1] - s[0][1]))
        self.assertEqual(box[0] - stem[0][0], 6.0)                                # 自己那条竖线的右侧 6px
        self.assertAlmostEqual((box[1] + box[3]) / 2, (stem[0][1] + stem[1][1]) / 2, delta=0.5)   # 沿竖线居中

    def test_a_labelled_self_loop_gets_room_on_its_right(self):
        data = {"diagram_type": "lifecycle", "title": "自环让位", "subtitle": "",
                "states": [{"id": "s0", "label": ["开始"], "kind": "initial"},
                           {"id": "a", "label": ["甲"], "kind": "normal"}, {"id": "b", "label": ["乙"], "kind": "normal"}],
                "transitions": [{"from": "s0", "to": "a", "label": "启动"}, {"from": "s0", "to": "b", "label": "启动"},
                                {"from": "a", "to": "a", "label": "失败重试"}, {"from": "b", "to": "b", "label": "失败重试"}]}
        r = lifecycle_renderer.LifecycleRenderer(data)
        r.validate()
        r.layout()
        left, right = sorted((r.nodes["a"], r.nodes["b"]), key=lambda n: n["x"])
        self.assertGreaterEqual(right["x"] - left["x"] - left["w"], 26 + 6 + 56 + 12)   # 环 + 缝 + 标签 + 余量

    def test_errors_added_during_render_stop_the_renderer(self):
        exit_code_when_render_adds_errors(self, lifecycle_renderer, lifecycle_renderer.LifecycleRenderer,
                                          "lifecycle-leave.json")


class FlowLabelTest(unittest.TestCase):
    TOO_LONG = "这个标签特别特别长肯定放不下呀呀呀呀"

    def render(self, example="flow-approval-back.json", mutate=None):
        data = load(example)
        if mutate:
            mutate(data)
        r = flow_renderer.FlowRenderer(data)
        r.layout()
        r.route_all()
        r.validate()
        return data, r, r.render()

    def test_labels_are_marked_and_pass_the_gate(self):
        for example in ("flow-approval-back.json", "flow-parallel.json"):
            with self.subTest(example=example):
                data, r, svg = self.render(example)
                assert_labels_clean(self, svg, "flow", data, r.errors)

    def test_same_height_back_edge_leaves_from_the_top_of_its_source(self):
        _data, r, svg = self.render()
        back = next(e for e in gc.from_svg(svg, "flow").edges if e.source == "fix" and e.target == "d1")
        fix, d1 = r.nodes["fix"], r.nodes["d1"]
        pts = corners(back)
        self.assertEqual(pts[0], (fix["x"] + fix["w"] // 2, fix["y"]))              # 源节点顶部正中
        self.assertEqual(pts[1], (fix["x"] + fix["w"] // 2, d1["y"] - 26))         # 升到目标顶上方的走廊
        self.assertEqual(pts[-1][1], d1["y"])                                        # 落点不变

    def test_back_edge_to_an_upper_row_still_leaves_from_the_right(self):
        r = flow_renderer.FlowRenderer(load("flow-approval-back.json"))
        r.layout()
        pts = r.route({"from": "hr", "to": "start", "kind": "back"})                    # 目标在上一行:右出右进
        self.assertEqual(pts, [(541, 406), (1060, 406), (1060, 130), (541, 130)])

    def test_unplaceable_label_is_reported_and_not_drawn(self):
        def too_long(data):
            next(e for e in data["edges"] if e["from"] == "d1" and e["to"] == "fix")["label"] = self.TOO_LONG
        _data, r, svg = self.render(mutate=too_long)
        self.assertTrue(any(e.startswith(f"label-collision: 连线 e2(d1->fix) 的标签「{self.TOO_LONG}」找不到不压节点、不压线的位置")
                            for e in r.errors), r.errors)
        self.assertNotIn(self.TOO_LONG, svg)


class SwimlaneLabelTest(unittest.TestCase):
    def render(self, example="swimlane-order-fulfillment.json"):
        data = load(example)
        r = renderer.Renderer(data)
        r.layout()
        r.route_all()
        r.repair()
        return data, r, r.render()

    def test_labels_are_marked_and_pass_the_gate(self):
        for example in ("swimlane-order-fulfillment.json",):   # 只用公开的示例
            with self.subTest(example=example):
                data, r, svg = self.render(example)
                assert_labels_clean(self, svg, "swimlane", data, r.errors)


class SequenceLabelTest(unittest.TestCase):
    def test_sequence_labels_already_pass_the_gate(self):
        """时序图的消息标签早就带标记、按净空排布;标签规则对它生效,但不需要改它。"""
        for example in ("seq-login.json",):   # 只用公开的示例;其余三张时序图基线只在本机的全量回归里过门
            with self.subTest(example=example):
                data = load(example)
                r = seq_renderer.SeqRenderer(data)
                r.layout()
                ok, diags, _soft = gate(r.render(), "sequence", data)
                self.assertEqual((ok, diags), (True, []))


class ReviewFixTest(unittest.TestCase):
    """独立评审之后的修复,每条先有这里的一个失败用例。"""

    def test_lifecycle_adjacent_states_make_room_for_a_wide_label(self):
        """同层相邻的两个状态之间有带标签的横向转移时,间距要放得下标签;上一版能出的图不能被新门卡住。"""
        data = load("lifecycle-order-pay.json")
        next(t for t in data["transitions"] if t["from"] == "sr" and t["to"] == "se")["label"] = "超过三次了"   # 70px:默认间距里放不下
        r = lifecycle_renderer.LifecycleRenderer(data)
        r.validate()
        r.layout()
        svg = r.render()
        assert_labels_clean(self, svg, "lifecycle", data, r.errors)
        left, right = sorted((r.nodes["sr"], r.nodes["se"]), key=lambda n: n["x"])
        self.assertGreaterEqual(right["x"] - left["x"] - left["w"], 70 + 12)

    def test_model_edge_ids_match_the_svg_markers(self):
        """放不下标签时的报错按连线 id 点名:模型里的连线 id 必须与 SVG 的 data-edge-id 是同一个。"""
        cases = ((architecture_renderer.ArchRenderer, "arch-webapp.json"),
                 (dataflow_renderer.DataflowRenderer, "dataflow-etl.json"),
                 (lifecycle_renderer.LifecycleRenderer, "lifecycle-leave.json"))
        for cls, example in cases:
            with self.subTest(renderer=cls.__name__):
                r = cls(load(example))
                r.validate()
                r.layout()
                svg = r.render()
                self.assertEqual([e.id for e in r.geometry_model().edges], re.findall(r'data-edge-id="([^"]+)"', svg))

    def test_lifecycle_back_edge_label_beside_the_right_edge_stays_inside_the_canvas(self):
        """上下两层各横排三个很宽的状态时,回边走的右缘通道贴近画布右缘;它的标签不能被推到画布外(fireworks 会拒绝出图)。"""
        line = "支付回调超时之后系统自动关闭该订单"             # 17 个汉字:状态宽 300,三个并排后右缘在 1112,通道在 1168
        data = {"diagram_type": "lifecycle", "title": "宽层", "subtitle": "",
                "states": [{"id": "s0", "label": ["开始"], "kind": "initial"}]
                         + [{"id": k, "label": [line], "kind": "normal"} for k in ("a", "b", "c", "d", "e", "f")]
                         + [{"id": "sF", "label": ["结束"], "kind": "final"}],
                "transitions": [{"from": "s0", "to": "a", "label": "启动"}, {"from": "s0", "to": "b"}, {"from": "s0", "to": "c"},
                                {"from": "a", "to": "d"}, {"from": "b", "to": "e"}, {"from": "c", "to": "f"},
                                {"from": "f", "to": "c", "label": "重试一次", "kind": "back"},
                                {"from": "d", "to": "sF"}, {"from": "e", "to": "sF"}, {"from": "f", "to": "sF"}]}
        r = lifecycle_renderer.LifecycleRenderer(data)
        r.validate()
        r.layout()
        svg = r.render()
        ok, diags, _soft = gate(svg, "lifecycle", data)
        self.assertEqual((ok, diags, r.errors), (True, [], []))
        width, height = (float(v) for v in re.search(r'viewBox="0 0 (\S+) (\S+)"', svg).groups())
        for box in label_boxes(svg):
            self.assertTrue(1 <= box[0] and box[2] <= width - 1 and 1 <= box[1] and box[3] <= height - 1,
                            f"标签字框 {box} 出了画布 {width}x{height}")


if __name__ == "__main__":
    unittest.main()
