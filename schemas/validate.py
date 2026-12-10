#!/usr/bin/env python3
"""schema 门:纯标准库子集校验器(path 定位诊断)。

支持:type/required/properties/items/enum/minItems/maxItems/minimum/maximum/pattern/多类型数组。
设计:additionalProperties 默认允许(扩展字段 evidence/pins/layers 等合法)。
CLI: python schemas/validate.py <type> <input.json> → {"ok":bool,"errors":[{path,message}]}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent

TYPES = {"swimlane", "sequence", "flow"}


def _type_ok(value, t) -> bool:
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    if t == "string":
        return isinstance(value, str)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "null":
        return value is None
    return False


def _validate(value, schema: dict, path: str, errors: list) -> None:
    if "anyOf" in schema:
        probe: list[str] = []
        for sub in schema["anyOf"]:
            _validate(value, sub, path, probe)
            if not probe:
                return
        errors.append({"path": path, "message": "不满足 anyOf 任一分支"})
        return

    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_type_ok(value, tt) for tt in types):
            errors.append({"path": path, "message": f"类型应为 {'/'.join(types)},实际 {type(value).__name__}"})
            return

    if "enum" in schema and value not in schema["enum"]:
        errors.append({"path": path, "message": f"取值 {value!r} 不在枚举 {schema['enum']}"})

    if isinstance(value, str) and "pattern" in schema:
        import re
        if not re.match(schema["pattern"], value):
            errors.append({"path": path, "message": f"不符合模式 {schema['pattern']}"})

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append({"path": path, "message": f"{value} 低于最小值 {schema['minimum']}"})
        if "maximum" in schema and value > schema["maximum"]:
            errors.append({"path": path, "message": f"{value} 超过最大值 {schema['maximum']}"})

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append({"path": path, "message": f"元素数 {len(value)} 少于 minItems={schema['minItems']}"})
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append({"path": path, "message": f"元素数 {len(value)} 超过 maxItems={schema['maxItems']}(复杂度预算:超限拆总览+详情两张图)"})
        if "items" in schema:
            for i, item in enumerate(value):
                _validate(item, schema["items"], f"{path}[{i}]", errors)

    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errors.append({"path": path, "message": f"缺少必填字段 {req!r}"})
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value:
                _validate(value[key], sub, f"{path}/{key}", errors)
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append({"path": f"{path}/{key}", "message": "未声明的字段(此 schema 已封锁扩展)"})


def _annotate(errors: list[dict], data: dict) -> list[dict]:
    """给 nodes/actors 错误补 id 标注(Archify 式 /nodes/3 (id:router))。"""
    for e in errors:
        p = e["path"]
        if "/nodes[" in p or "/actors[" in p:
            try:
                idx = int(p.split("[")[1].split("]")[0])
                coll = "nodes" if "/nodes[" in p else "actors"
                nid = data.get(coll, [{}])[idx].get("id")
                if nid:
                    e["path"] = f"{p.split('[')[0]}[{idx}] (id:{nid})"
            except Exception:
                pass
    return errors


def validate_file(dtype: str, input_path: Path) -> tuple[bool, list[dict], dict]:
    schema = json.loads((SCHEMA_DIR / f"{dtype}.schema.json").read_text(encoding="utf-8"))
    data = json.loads(Path(input_path).read_text(encoding="utf-8"))
    errors: list[dict] = []
    _validate(data, schema, "$", errors)
    return (not errors), _annotate(errors, data), data


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if len(argv) != 2 or argv[0] not in TYPES:
        print(json.dumps({"ok": False, "errors": [{"path": "$", "message": f"用法: validate.py <{'|'.join(sorted(TYPES))}> <input.json>"}]}, ensure_ascii=False))
        return 2
    ok, errors, _ = validate_file(argv[0], Path(argv[1]))
    print(json.dumps({"ok": ok, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
