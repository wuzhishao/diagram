"""时序图消息标签与生命线的单元测试:压到中间生命线的标签垫不透明底板;压到自己两端参与者的生命线才报错。

运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import seq_renderer  # noqa: E402

MASK = re.compile(r'<rect data-graph-role="decoration" data-mask-of="(m\d+)" x="([-\d.]+)" y="([-\d.]+)" '
                  r'width="([-\d.]+)" height="([-\d.]+)" fill="(#[0-9A-Fa-f]{6})"/>')
LABEL = re.compile(r'<text data-graph-role="label" data-graph-bounds="([^"]+)"')


def diagram(messages, **extra):
    data = {"diagram_type": "sequence", "title": "标签底板", "subtitle": "",
            "actors": [{"id": i, "label": [t]} for i, t in (("a", "发起方"), ("b", "中间方"), ("c", "接收方"))],
            "messages": messages}
    data.update(extra)
    return data


def render(data):
    r = seq_renderer.SeqRenderer(data)
    r.layout()
    return r, r.render()


def lifeline_x(svg, actor):
    return float(re.search(r'data-lifeline-of="%s" x1="([-\d.]+)"' % actor, svg).group(1))


SKIP = [{"from": "a", "to": "c", "label": "跨过中间参与者的消息标签"}]      # a→c 中间隔着 b,标签居中,正好压在 b 的生命线上


class LabelMaskTest(unittest.TestCase):
    def test_label_over_an_intermediate_lifeline_gets_an_opaque_mask(self):
        r, svg = render(diagram(SKIP))
        self.assertEqual(r.errors, [])
        mask = MASK.search(svg)
        self.assertIsNotNone(mask, "跨参与者消息的标签压在中间生命线上,必须垫不透明底板")
        label = LABEL.search(svg)
        left, top, right, bottom = (float(v) for v in label.group(1).split())
        self.assertEqual([float(mask.group(k)) for k in (2, 3, 4, 5)], [left, top, right - left, bottom - top])   # 底板与字框同大
        self.assertEqual(mask.group(6), "#FFFFFF")                       # 与画布底色相同,生命线在文字处断开
        self.assertLess(mask.start(), label.start())                     # 先垫底板,后写文字
        self.assertTrue(left < lifeline_x(svg, "b") < right)             # 确认这条标签真的压着中间那条生命线

    def test_label_clear_of_every_lifeline_has_no_mask(self):
        _r, svg = render(diagram([{"from": "a", "to": "b", "label": "相邻消息"}]))
        self.assertNotIn("data-mask-of", svg)

    def test_mask_inside_a_frame_keeps_the_frame_tint(self):
        frame = {"label": "alt · 示例", "actors": ["a", "b", "c"], "from_msg": 0, "to_msg": 0}
        r, svg = render(diagram(SKIP, frames=[frame]))
        self.assertEqual(r.errors, [])
        mask = MASK.search(svg)
        self.assertIsNotNone(mask)
        self.assertEqual(mask.group(6), "#FFFDED")                       # 淡黄分组框(#FFF9C4,30% 不透明)叠在白底上的颜色


    def test_self_loop_label_reaching_the_next_lifeline_gets_a_mask(self):
        """自环的标签从环右侧伸出,够长时会压到右边那条生命线:同样垫底板。"""
        r, svg = render(diagram([{"from": "a", "to": "a", "label": "自" * 30}]))       # 420px,越过 380px 之外的 b
        self.assertEqual(r.errors, [])
        self.assertIn('data-mask-of="m0"', svg)


class MaskedDiagramPassesTheGatesTest(unittest.TestCase):
    """带底板的输出必须过得了 finalize 的两道门:公开仓库里没有带底板的基线,这条路径只能靠单测覆盖。"""

    def test_svg_with_a_mask_passes_the_geometry_gate_and_fireworks(self):
        data = diagram(SKIP)
        _r, svg = render(data)
        sys.path.insert(0, str(SCRIPTS / "lib"))
        import geometry_contract as gc  # noqa: E402
        ok, diags, _soft = gc.gate(svg, "sequence", gc.declared_counts("sequence", data), gc.declared_labels("sequence", data))
        self.assertEqual((ok, diags), (True, []))
        sys.path.insert(0, str(SCRIPTS / "fireworks"))
        import validate_svg  # noqa: E402  借来的校验器,只读
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "x.svg"
            path.write_text(svg, encoding="utf-8")
            for check in ("collisions", "geometry", "composition"):
                passed, details = validate_svg.run_check(path, check)
                self.assertTrue(passed, (check, details))


class EndpointLifelineTest(unittest.TestCase):
    def test_label_wider_than_its_own_span_is_rejected(self):
        """标签宽到压住自己两端参与者的生命线:那是它自己的线,垫底板也说不清,必须报错。"""
        r = seq_renderer.SeqRenderer(diagram([{"from": "a", "to": "c", "label": "很" * 55}]))   # 770px,而两列之间只有 760px
        r.layout()
        reported = [e for e in r.errors if e.startswith("label-lifeline: 消息1")]
        self.assertEqual(len(reported), 1, r.errors)                     # 一个标签只报一条,不按两端各报一次
        self.assertIn("宽 770px,超过两端参与者的间距 760px", reported[0])   # 说清差多少
        self.assertIn("请缩短标签或拆成多行", reported[0])                   # 说清怎么办

    def test_label_just_inside_its_span_is_accepted(self):
        """净空 4px:756px 的标签两端各余 2px,接受;宽到 770px 才拒绝。"""
        r = seq_renderer.SeqRenderer(diagram([{"from": "a", "to": "c", "label": "很" * 54}]))
        r.layout()
        self.assertEqual(r.errors, [])

    def test_label_touching_only_intermediate_lifelines_is_not_an_error(self):
        r = seq_renderer.SeqRenderer(diagram(SKIP))
        r.layout()
        self.assertEqual(r.errors, [])


if __name__ == "__main__":
    unittest.main()
