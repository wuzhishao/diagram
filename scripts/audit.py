import json, sys, io, os, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from renderer import Renderer
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ap = argparse.ArgumentParser(description="布局审计: dump 节点坐标与连线折点供人工核对")
ap.add_argument("input", help="diagram.json 路径")
args = ap.parse_args()
try:
    data = json.load(open(args.input, encoding="utf-8"))
except FileNotFoundError:
    sys.stderr.write(f"错误: 输入文件不存在: {args.input}\n修复: 检查路径,通常为 examples/<示例名>.json 或你的 diagram.json\n")
    sys.exit(2)
except json.JSONDecodeError as ex:
    sys.stderr.write(f"错误: JSON 语法错误(第{ex.lineno}行): {ex.msg}\n修复: 检查引号/逗号后重试\n")
    sys.exit(2)
r = Renderer(data); r.layout()
print("lane_x:", r.lane_x, "lane_w:", r.lane_w)
print("canvas:", r.W, "x", r.H)
for nd in data["nodes"]:
    print(f"{nd['id']:>4} lane{nd['lane']} x={nd['x']:>5}-{nd['x']+nd['w']:<5} y={nd['y']:>4}-{nd['y']+nd['h']:<4} cx={int(nd['x']+nd['w']/2)}")
for e in data["edges"]:
    pts = r.route(e)
    print(f"{e['from']:>4}->{e['to']:<4} " + " -> ".join(f"({x},{y})" for x, y in pts))
