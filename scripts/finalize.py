#!/usr/bin/env python3
"""finalize:单命令验证闭环(schema → render 三层 → geometry 几何契约 → fireworks check → 原子交付 → receipt)。

用法:
  python scripts/finalize.py <type> <input.json> <output.svg> [--pin] [--draft] [--json]

契约(诚实性):
  退出码 0=全门通过 | 1=某门失败(receipt 指明 gate+条目) | 2=用法错误
  交付原子性:渲染到候选文件,全绿后 os.replace 替换目标;失败不动旧成品
  receipt:<output 同名>.receipt.json(门状态/源语义 hash/渲染版本/pins 状态/时间/几何诊断/修复记录/软指标)
  --pin:成功后把机器布局坐标写回 JSON 的 pins(含 _meta:{sem_hash,renderer_version,diagram_type});
        人不得手写 pins;语义变更后 sem_hash 不匹配 → pins 自动降级(degraded),receipt 明示
  --draft:跳过构图优化(新渲染器)/加 DRAFT 水印;draft 产物禁止归档
  几何契约门:从候选 SVG 独立解析并复核(连线正交、端点落在轮廓上、不穿节点、节点不重叠、连线不互扰;
         标签不压节点、不压线、不压标签)。
         渲染器已先自行修复过(每条连线最多 2 次),这里只查不修;草稿同样要过;不过不交付
  修复纪律:≤3 轮且只修 receipt 点名的对象;超限→降级报告+audit+人决策(见 SKILL.md)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
sys.path.insert(0, str(ROOT / "schemas"))

import geometry_contract as gc  # noqa: E402
import receipt as rlib  # noqa: E402
from validate import validate_file  # noqa: E402

RENDERERS = {
    "swimlane": "renderer.py",
    "sequence": "seq_renderer.py",
    "flow": "flow_renderer.py",
    "lifecycle": "lifecycle_renderer.py",
    "architecture": "architecture_renderer.py",
    "dataflow": "dataflow_renderer.py",
}

CHECKS = ["xml", "markers", "collisions", "geometry", "composition"]


def renderer_version() -> str:
    try:
        rel = json.loads((ROOT / "skill-release.json").read_text(encoding="utf-8"))
        return f"{rel.get('version', '?')}"
    except Exception:
        return "unknown"


def run(cmd: list[str]) -> tuple[int, str]:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, cwd=str(ROOT))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def fireworks_check(svg: Path) -> tuple[bool, dict]:
    code, out = run([sys.executable, str(ROOT / "scripts" / "fireworks" / "fireworks.py"), "check", str(svg)])
    payload = {}
    try:
        payload = json.loads(out.strip())
    except Exception:
        for line in (out or "").splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    payload = json.loads(line)
                    break
                except Exception:
                    continue
    checks = payload.get("checks", {})
    detail = {k: v for k, v in checks.items() if not (isinstance(v, dict) and v.get("ok"))}
    return code == 0 and bool(payload.get("ok")), detail or ({} if code == 0 else {"stderr": out[-300:]})


def draft_watermark(svg_text: str) -> str:
    wm = ('<g data-graph-role="decoration" opacity="0.85">'
          '<rect x="0" y="0" width="240" height="44" fill="#FFF3E0" stroke="#E65100" stroke-width="2"/>'
          '<text x="120" y="29" text-anchor="middle" font-size="22" font-weight="bold" fill="#BF360C">DRAFT 草稿</text>'
          '</g>')
    return svg_text.replace("</svg>", wm + "\n</svg>")


def pins_status(data: dict, ver: str, dtype: str) -> str:
    pins = data.get("pins")
    if not isinstance(pins, dict) or not pins:
        return "none"
    meta = pins.get("_meta")
    if not isinstance(meta, dict):
        return "degraded"
    if meta.get("sem_hash") != rlib.sem_hash(data) or meta.get("diagram_type") != dtype:
        return "degraded"
    if meta.get("renderer_version") != ver:
        return "stale-version"
    return "recorded-only"  # 旧三渲染器:确定性已保证字节稳定,pins 仅记录;新渲染器为 pinned


def write_back_pins(input_path: Path, data: dict, layout: dict, ver: str, dtype: str) -> None:
    coords = layout.get("actors", layout) if dtype == "sequence" else layout
    pins = {"_meta": {"sem_hash": rlib.sem_hash(data), "renderer_version": ver, "diagram_type": dtype}}
    for nid, box in coords.items():
        if nid in ("_meta", "_repair") or not isinstance(box, dict):
            continue
        entry = {k: box[k] for k in ("x", "y", "w", "h") if k in box}
        if entry:
            pins[nid] = entry
    data["pins"] = pins
    input_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def geometry_gate(svg: Path, dtype: str, data: dict) -> tuple[bool, list[dict], dict | None]:
    """门3 几何契约:从候选 SVG 独立解析并复核,只查不修;并核对标记数不少于输入里声明的节点数、连线数、带标签的连线数。"""
    return gc.gate(svg.read_text(encoding="utf-8"), dtype, gc.declared_counts(dtype, data), gc.declared_labels(dtype, data))


def _tried(diag: dict, repair_log: dict | None) -> str:
    """边级规则、且修复阶梯的走法都试过仍不过:写明试了几种。"""
    failed = next((f for f in (repair_log or {}).get("failed", [])
                   if f["edge"] == diag.get("element", {}).get("edge")), None)
    return f";已尝试 {failed['attempts']} 种走法仍未通过" if failed else ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="finalize 单命令验证闭环")
    ap.add_argument("type", choices=sorted(RENDERERS))
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--pin", action="store_true", help="成功后写回机器 pins")
    ap.add_argument("--draft", action="store_true", help="草稿模式(水印,禁归档)")
    ap.add_argument("--json", action="store_true", help="输出 receipt JSON")
    args = ap.parse_args(argv)

    dtype = args.type
    ver = renderer_version()

    if not args.input.exists():
        print(json.dumps({"ok": False, "error": f"输入不存在: {args.input}"}, ensure_ascii=False))
        return 2
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    except json.JSONDecodeError as ex:
        print(json.dumps({"ok": False, "error": f"JSON 语法错误(行{ex.lineno}): {ex.msg}"}, ensure_ascii=False))
        return 2
    if data.get("diagram_type") not in (None, dtype):
        print(json.dumps({"ok": False, "error": f"diagram_type={data.get('diagram_type')!r} 与命令类型 {dtype!r} 不符"}, ensure_ascii=False))
        return 2

    rec = rlib.new_receipt(dtype, rlib.obj_hash(data), ver)
    rec["pins_status"] = pins_status(data, ver, dtype)
    rec["draft"] = bool(args.draft)

    # 门1: schema(path 定位诊断)
    ok, errors, _ = validate_file(dtype, args.input)
    rlib.gate(rec, "schema", ok, json.dumps(errors[:10], ensure_ascii=False))

    # 门2: render + 三层内置校验(渲染器退出码)
    candidate = args.output.with_suffix(".candidate.svg")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    layout, repair_log, render_ok = None, None, False
    if ok:
        with tempfile.TemporaryDirectory() as td:
            layout_dump = Path(td) / "layout.json"
            cmd = [sys.executable, str(ROOT / "scripts" / RENDERERS[dtype]),
                   str(args.input), str(candidate), "--layout-dump", str(layout_dump)]
            code, out = run(cmd)
            render_ok = code == 0
            rlib.gate(rec, "render", render_ok, out.strip()[-500:])
            layout = json.loads(layout_dump.read_text(encoding="utf-8")) if (render_ok and layout_dump.exists()) else None
        if render_ok and args.draft:
            candidate.write_text(draft_watermark(candidate.read_text(encoding="utf-8")), encoding="utf-8")
        if isinstance(layout, dict):
            repair_log = layout.pop("_repair", None)  # 渲染器的修复记录随布局导出传来;它不是布局坐标
    else:
        rlib.gate(rec, "render", False, "跳过(schema 门未过)")

    # 门3: geometry(几何契约:从最终 SVG 独立解析、复核,只查不修;草稿同样要过)
    diagnostics, soft = [], None
    if render_ok:
        geo_ok, diagnostics, soft = geometry_gate(candidate, dtype, data)
        rlib.gate(rec, "geometry", geo_ok, json.dumps(diagnostics[:10], ensure_ascii=False))
    else:
        rlib.gate(rec, "geometry", False, "跳过(render 门未过)")

    # 门4: fireworks check
    check_ok = False
    if render_ok:
        check_ok, detail = fireworks_check(candidate)
        rlib.gate(rec, "check", check_ok, json.dumps(detail, ensure_ascii=False))
    else:
        rlib.gate(rec, "check", False, "跳过(render 门未过)")

    rec["diagnostics"] = diagnostics
    rec["repair"] = ({"attempted": repair_log["attempted"], "applied": repair_log["applied"]}
                     if repair_log else {"attempted": 0, "applied": []})
    rec["soft"] = soft

    # 原子交付 + pin 写回 + receipt
    receipt_path = args.output.with_suffix(".receipt.json")
    if rec_all_ok := all(g["ok"] for g in rec["gates"]):
        os.replace(candidate, args.output)
        if args.pin and layout:
            write_back_pins(args.input, data, layout, ver, dtype)
            data2 = json.loads(args.input.read_text(encoding="utf-8"))
            rec["pins_status"] = pins_status(data2, ver, dtype)
        rec["artifact"] = str(args.output)
        rec["artifact_hash"] = rlib.file_hash(args.output)
    else:
        if candidate.exists():
            candidate.unlink(missing_ok=True)
        if args.output.exists():
            rec["artifact"] = f"保留旧成品未动(hash={rlib.file_hash(args.output)[:12]}…)"
    rlib.write_receipt(receipt_path, rec)

    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        for g in rec["gates"]:
            if g["name"] == "geometry" and not g["ok"] and rec["diagnostics"]:
                for diag in rec["diagnostics"]:  # 逐条诊断比门的 JSON 明细可读
                    print(f"[FAIL] geometry  {diag['rule']}  {diag['message']}{_tried(diag, repair_log)};{diag['hint']}")
                continue
            print(f"[{'PASS' if g['ok'] else 'FAIL'}] {g['name']}" + (f"  {g['detail'][:200]}" if not g["ok"] else ""))
        print(f"receipt: {receipt_path}  pins={rec['pins_status']}" + ("  [DRAFT]" if args.draft else ""))
        print("FINALIZE " + ("OK" if rec["ok"] else "FAILED"))
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
