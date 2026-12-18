"""finalize 的几何契约门(端到端):真的跑一遍 finalize,核对门序、回执字段,以及"不通过就不交付"。

此前的门序、回执字段只靠临时目录里的一次性脚本验证过,regression.py 也不跑 finalize。
运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import geometry_contract as gc  # noqa: E402

TOO_LONG_LABEL = "这个标签特别特别长肯定放不下呀呀呀呀"   # 比"主管审批 → 员工修改申请"两个节点之间的空当还宽,放不下

# 状态图里常见的一幕:带自转移的状态同时有一条从顶部进入的入边,两个箭头的落点只差 1 像素。
# 修复阶梯没有自环的走法——渲染器照常输出,由 finalize 拒绝交付并点名这条连线。
SELF_LOOP = {
    "diagram_type": "lifecycle", "title": "自环", "subtitle": "",
    "states": [{"id": "s0", "label": ["开始"], "kind": "initial"},
               {"id": "s1", "label": ["处理"], "kind": "normal"},
               {"id": "sF", "label": ["完成"], "kind": "final"}],
    "transitions": [{"from": "s0", "to": "s1", "label": "启动"},
                    {"from": "s1", "to": "s1", "label": "重试"},
                    {"from": "s1", "to": "sF", "label": "成功"}],
}
# 回到初始:回边的箭头离初始圆点 8 像素,需要修复;从圆点顶进又会与直下的入边共线,
# 所以只能走外围通道、落在圆的右顶点——那是在外接矩形的边线上,fireworks 才不判它穿盒。
BACK_TO_INITIAL = {
    "diagram_type": "lifecycle", "title": "回到初始", "subtitle": "",
    "states": [{"id": "s0", "label": ["开始"], "kind": "initial"},
               {"id": "s1", "label": ["处理"], "kind": "normal"}],
    "transitions": [{"from": "s0", "to": "s1", "label": "启动"},
                    {"from": "s1", "to": "s0", "label": "重来", "kind": "back"}],
}
# 初始状态有两条出边。出边锚点沿底边等分,x 偏离圆心:起点若落在圆弧上,就在圆的外接矩形内部,
# fireworks 的碰撞检查会判"连线穿过节点"。旧版(d9f0515)能出图,这张图用来钉住它不被新门误拒。
INITIAL_FANOUT = {
    "diagram_type": "lifecycle", "title": "初始扇出", "subtitle": "",
    "states": [{"id": "s0", "label": ["开始"], "kind": "initial"},
               {"id": "s1", "label": ["分支一"], "kind": "normal"},
               {"id": "s2", "label": ["分支二"], "kind": "normal"}],
    "transitions": [{"from": "s0", "to": "s1", "label": "甲"}, {"from": "s0", "to": "s2", "label": "乙"}],
}


def finalize(src: Path, out: Path) -> tuple[int, str, dict]:
    dtype = json.loads(src.read_text(encoding="utf-8"))["diagram_type"]
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "finalize.py"), dtype, str(src), str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"), cwd=str(ROOT))
    return p.returncode, p.stdout, json.loads(out.with_suffix(".receipt.json").read_text(encoding="utf-8"))


class FinalizeGeometryGateTest(unittest.TestCase):
    """整个类只跑四次 finalize:先让同一位置有一张合格的成品,再让它面对一次几何契约不通过的运行;
    另跑一张初始扇出的图、一张标签放不下的图。"""

    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._td.name)
        cls.out = cls.dir / "out.svg"
        for name, data in (("back.json", BACK_TO_INITIAL), ("loop.json", SELF_LOOP), ("fanout.json", INITIAL_FANOUT)):
            (cls.dir / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        blocked = json.loads((EXAMPLES / "flow-approval-back.json").read_text(encoding="utf-8"))
        next(e for e in blocked["edges"] if e["from"] == "d1" and e["to"] == "fix")["label"] = TOO_LONG_LABEL
        (cls.dir / "blocked.json").write_text(json.dumps(blocked, ensure_ascii=False), encoding="utf-8")
        cls.blocked = finalize(cls.dir / "blocked.json", cls.dir / "blocked.svg")
        cls.passed = finalize(cls.dir / "back.json", cls.out)
        cls.old_artifact = cls.out.read_bytes()
        cls.failed = finalize(cls.dir / "loop.json", cls.out)
        cls.fanout = finalize(cls.dir / "fanout.json", cls.dir / "fanout.svg")

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def test_gate_order_is_schema_render_geometry_check(self):
        self.assertEqual([g["name"] for g in self.passed[2]["gates"]], ["schema", "render", "geometry", "check"])

    def test_initial_state_with_two_exits_is_delivered(self):
        code, _, rec = self.fanout
        self.assertEqual((code, rec["ok"]), (0, True))
        self.assertEqual(rec["repair"], {"attempted": 0, "applied": []})   # 主走法本身就合格,不靠修复
        svg = (self.dir / "fanout.svg").read_text(encoding="utf-8")
        cx, cy, r = (float(v) for v in re.search(r'data-node-id="s0"[^>]*cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', svg).groups())
        starts = [(float(x), float(y)) for x, y in re.findall(r'<path data-graph-role="edge"[^>]*d="M ([\d.]+) ([\d.]+)', svg)]
        self.assertEqual(len(starts), 2)
        for x, y in starts:   # 两条出边都从初始圆点出发:起点不得落在圆的外接矩形内部(fireworks 按外接矩形判碰撞)
            self.assertFalse(cx - r < x < cx + r and cy - r < y < cy + r, f"起点 ({x},{y}) 在外接矩形 {cx - r},{cy - r} 内")

    def test_pass_delivers_artifact_and_records_the_repair(self):
        code, stdout, rec = self.passed
        self.assertEqual((code, rec["ok"], stdout.strip().splitlines()[-1]), (0, True, "FINALIZE OK"))
        self.assertTrue(all(g["ok"] for g in rec["gates"]))
        self.assertEqual(rec["repair"], {"attempted": 1, "applied": [{"edge": "s1->s0", "attempt": 2}]})
        self.assertEqual((rec["diagnostics"], sorted(rec["soft"])),
                         ([], ["bends", "crossings", "labels_on_border", "max_bends_per_edge"]))
        self.assertIn("L 603.0 116.0", self.old_artifact.decode("utf-8"))   # 修复后的箭头落在圆的右顶点
        self.assertFalse(self.out.with_suffix(".candidate.svg").exists())

    def test_failed_gate_delivers_nothing_and_keeps_the_old_artifact(self):
        code, stdout, rec = self.failed
        self.assertEqual((code, rec["ok"], stdout.strip().splitlines()[-1]), (1, False, "FINALIZE FAILED"))
        self.assertEqual([(g["name"], g["ok"]) for g in rec["gates"]][:3],
                         [("schema", True), ("render", True), ("geometry", False)])
        self.assertTrue(rec["artifact"].startswith("保留旧成品未动"))
        self.assertEqual(self.out.read_bytes(), self.old_artifact)         # 旧成品一个字节都没动
        self.assertFalse(self.out.with_suffix(".candidate.svg").exists())  # 候选文件没有残留

    def test_failed_gate_names_the_edge_and_does_not_claim_untried_attempts(self):
        _, stdout, rec = self.failed
        self.assertEqual(rec["repair"], {"attempted": 0, "applied": []})   # 自环没有可换的走法,一次都没试
        diag = rec["diagnostics"][0]
        self.assertEqual((diag["rule"], diag["element"]["edge"], diag["fixable"]), ("G-EDGE", "s1->s1", "renderer"))
        line = next(ln for ln in stdout.splitlines() if ln.startswith("[FAIL] geometry"))
        self.assertIn("s1->s1", line)
        self.assertNotIn("已尝试", line)                                    # 没试过,就不能说"已尝试 N 种走法"

    def test_geometry_gate_is_told_how_many_labels_the_input_declares(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import finalize  # noqa: E402
        data = json.loads((EXAMPLES / "flow-approval-back.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            argv = ["finalize.py", "flow", str(EXAMPLES / "flow-approval-back.json"), str(Path(td) / "wired.svg")]
            with mock.patch.object(finalize.gc, "gate", wraps=finalize.gc.gate) as spy, \
                    mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(finalize.main(), 0)
        self.assertEqual(spy.call_args.args[2:], (gc.declared_counts("flow", data), gc.declared_labels("flow", data)))

    def test_regression_gate_is_told_how_many_labels_the_input_declares(self):
        import regression  # noqa: E402
        data = json.loads((EXAMPLES / "flow-approval-back.json").read_text(encoding="utf-8"))
        with mock.patch.object(regression.gc, "gate", wraps=regression.gc.gate) as spy:
            regression.geometry_gate(EXAMPLES / "flow-approval-back.svg", "flow", data)
        self.assertEqual(spy.call_args.args[3], gc.declared_labels("flow", data))

    def test_unplaceable_label_stops_at_the_render_gate(self):
        code, _, rec = self.blocked
        self.assertEqual((code, rec["ok"]), (1, False))
        gates = {g["name"]: g for g in rec["gates"]}
        self.assertEqual((gates["schema"]["ok"], gates["render"]["ok"], gates["geometry"]["ok"]), (True, False, False))
        self.assertIn(f"label-collision: 连线 e2(d1->fix) 的标签「{TOO_LONG_LABEL}」", gates["render"]["detail"])
        self.assertFalse((self.dir / "blocked.svg").exists())
        self.assertFalse((self.dir / "blocked.candidate.svg").exists())

    def test_tried_suffix_reports_only_real_attempts(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import finalize  # noqa: E402
        diag = {"element": {"edge": "a->b"}}
        log = {"failed": [{"edge": "a->b", "attempts": 2}, {"edge": "x->y", "attempts": 2}]}
        self.assertEqual(finalize._tried(diag, log), ";已尝试 2 种走法仍未通过")   # 点名的正是这条连线
        self.assertEqual(finalize._tried({"element": {"edge": "p->q"}}, log), "")   # 别的连线试过,不算在它头上
        self.assertEqual(finalize._tried(diag, None), "")


if __name__ == "__main__":
    unittest.main()
