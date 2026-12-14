"""流程图的结构规则 F-GATE:fork 恰好 1 条入边、至少 2 条出边;join 至少 2 条入边、恰好 1 条出边。

它从 JSON 判断,放在渲染器的语义校验层(不属于几何契约库)。运行: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
import copy
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import flow_renderer  # noqa: E402

BASE = {
    "diagram_type": "flow", "title": "F-GATE", "subtitle": "",
    "nodes": [
        {"id": "a", "kind": "process", "label": ["前"]},
        {"id": "fk", "kind": "fork", "label": ["并行"]},
        {"id": "b", "kind": "process", "label": ["分支一"], "col": "branch"},
        {"id": "c", "kind": "process", "label": ["分支二"]},
        {"id": "jn", "kind": "join", "label": ["汇总"]},
        {"id": "d", "kind": "process", "label": ["后"]},
    ],
    "edges": [
        {"from": "a", "to": "fk"}, {"from": "fk", "to": "b"}, {"from": "fk", "to": "c"},
        {"from": "b", "to": "jn"}, {"from": "c", "to": "jn"}, {"from": "jn", "to": "d"},
    ],
}
FORK_RULE = "fork-gate: fork 节点fk 应为 1 条入边、至少 2 条出边,当前 {ins} 入 {outs} 出(改用 process,或补齐分支)"
JOIN_RULE = "join-gate: join 节点jn 应为至少 2 条入边、恰好 1 条出边,当前 {ins} 入 {outs} 出(改用 process,或补齐汇聚分支)"


def gate_errors(edges):
    data = copy.deepcopy(BASE)
    data["edges"] = copy.deepcopy(edges)
    r = flow_renderer.FlowRenderer(data)
    r.layout()
    r.validate()
    return [e for e in r.errors if e.startswith(("fork-gate", "join-gate"))]


class FlowGateTest(unittest.TestCase):
    def test_valid_fork_and_join_pass(self):
        self.assertEqual(gate_errors(BASE["edges"]), [])

    def test_fork_with_fewer_than_two_exits_is_rejected(self):
        edges = [e for e in BASE["edges"] if e != {"from": "fk", "to": "c"}]
        self.assertEqual(gate_errors(edges), [FORK_RULE.format(ins=1, outs=1)])

    def test_fork_without_entry_is_rejected(self):
        edges = [e for e in BASE["edges"] if e != {"from": "a", "to": "fk"}]
        self.assertEqual(gate_errors(edges), [FORK_RULE.format(ins=0, outs=2)])

    def test_join_with_fewer_than_two_entries_is_rejected(self):
        edges = [e for e in BASE["edges"] if e != {"from": "c", "to": "jn"}]
        self.assertEqual(gate_errors(edges), [JOIN_RULE.format(ins=1, outs=1)])


if __name__ == "__main__":
    unittest.main()
