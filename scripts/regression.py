#!/usr/bin/env python3
"""一键回归器:examples 基线全量重渲 + fireworks check + 逐字节比对。

用法:
  python scripts/regression.py            # 全量回归(渲染型 JSON + 存量 SVG check)
  python scripts/regression.py --json     # 机器可读输出

判定:
  0) 先跑 scripts/tests 下的单元测试(几何契约库);
  1) 每个 examples/*.json:按 diagram_type 选渲染器 → 渲染到临时目录 → 几何契约门 → check 全绿;
     若存在同名 .svg 基线 → 逐字节比对(哈希)。
  2) 每个无 .json 对应的 examples/*.svg:check 全绿。
  全部通过退出码 0;任一失败退出码 1。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import geometry_contract as gc  # noqa: E402

# diagram_type → 渲染器脚本(scripts/ 下);P2/P3 新图型在落地时追加
RENDERERS = {
    "swimlane": "renderer.py",
    "sequence": "seq_renderer.py",
    "flow": "flow_renderer.py",
    "lifecycle": "lifecycle_renderer.py",
    "architecture": "architecture_renderer.py",
    "dataflow": "dataflow_renderer.py",
}

ENV = dict(os.environ, PYTHONIOENCODING="utf-8")


def run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=ENV, cwd=str(ROOT))
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def check_svg(svg: Path) -> tuple[bool, str]:
    code, out = run([sys.executable, str(ROOT / "scripts" / "fireworks" / "fireworks.py"),
                     "check", str(svg)])
    ok = code == 0
    detail = ""
    try:
        payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        ok = ok and bool(payload.get("ok"))
        detail = json.dumps(payload.get("checks", {}), ensure_ascii=False)
    except Exception:
        detail = out.strip()[:400]
    return ok, detail


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unit_tests() -> tuple[bool, str]:
    """先跑 scripts/tests 下的单元测试(几何契约库)。"""
    code, out = run([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "scripts" / "tests"), "-p", "test_*.py"])
    return code == 0, out


def geometry_gate(svg: Path, dtype: str, data: dict) -> tuple[bool, str]:
    """几何契约门:从渲染结果独立复核(与 finalize 用同一个契约库、同一个入口)。"""
    ok, diags, _ = gc.gate(svg.read_text(encoding="utf-8"), dtype, gc.declared_counts(dtype, data), gc.declared_labels(dtype, data))
    return ok, "; ".join(f"{d['rule']} {d['message']}" for d in diags)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")
    args = parser.parse_args(argv)

    results: list[dict] = []
    all_ok = True

    tests_ok, tests_out = unit_tests()
    results.append({"item": "scripts/tests", "type": "unittest", "ok": tests_ok,
                    "stage": "unittest" if tests_ok else "unittest-fail", "detail": "" if tests_ok else tests_out.strip()[-400:]})
    all_ok = all_ok and tests_ok

    json_files = sorted(p for p in EXAMPLES.glob("*.json") if not p.name.endswith(".receipt.json"))
    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            results.append({"item": jf.name, "ok": False, "stage": "parse", "error": str(exc)})
            all_ok = False
            continue
        dtype = data.get("diagram_type")
        renderer = RENDERERS.get(dtype)
        if renderer is None:
            results.append({"item": jf.name, "ok": False, "stage": "type-map",
                            "error": f"无渲染器映射: diagram_type={dtype!r}"})
            all_ok = False
            continue
        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / (jf.stem + ".svg")
            code, out = run([sys.executable, str(ROOT / "scripts" / renderer),
                             str(jf), str(out_svg)])
            entry = {"item": jf.name, "type": dtype, "render_ok": code == 0}
            if code != 0:
                entry.update(ok=False, stage="render", error=out.strip()[-400:])
                results.append(entry)
                all_ok = False
                continue
            geo_ok, geo_detail = geometry_gate(out_svg, dtype, data)
            entry["geometry_ok"] = geo_ok
            if not geo_ok:
                entry.update(ok=False, stage="geometry", detail=geo_detail)
                results.append(entry)
                all_ok = False
                continue
            ok, detail = check_svg(out_svg)
            entry["check_ok"] = ok
            baseline = jf.with_suffix(".svg")
            if baseline.exists():
                same = sha256(out_svg) == sha256(baseline)
                entry["byte_same_as_baseline"] = same
                if not same:
                    ok = False
                    entry["stage"] = "byte-compare"
            entry["ok"] = ok
            if not ok:
                all_ok = False
                entry.setdefault("stage", "check")
                entry["detail"] = detail
            results.append(entry)

    json_stems = {jf.stem for jf in json_files}
    for svg in sorted(EXAMPLES.glob("*.svg")):
        if svg.stem in json_stems:
            continue
        ok, detail = check_svg(svg)
        results.append({"item": svg.name, "type": "svg-only", "ok": ok,
                        "stage": "check" if ok else "check-fail", "detail": detail if not ok else ""})
        if not ok:
            all_ok = False

    if args.json:
        print(json.dumps({"ok": all_ok, "results": results}, ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = "PASS" if r.get("ok") else "FAIL"
            line = f"[{mark}] {r['item']}"
            if "geometry_ok" in r:
                line += f" 几何契约={r['geometry_ok']}"
            if "byte_same_as_baseline" in r:
                line += f" 字节一致={r['byte_same_as_baseline']}"
            if not r.get("ok"):
                line += f" @{r.get('stage','?')}: {r.get('error') or r.get('detail','')[:200]}"
            print(line)
        print(f"=== regression: {'ALL GREEN' if all_ok else 'FAILED'} ({len(results)} 项) ===")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
