#!/usr/bin/env python3
"""回执(receipt):机器可读交付证据。

字段契约(finalize/delta/regression 共用):
  ok / gates[{name, ok, detail}] / source_hash / renderer_version / diagram_type
  pins_status(pinned|recorded-only|degraded|none) / draft / candidates / timestamp
  finalize 另附 diagnostics / repair / soft(几何契约门的诊断、修复记录、软指标)
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)


def obj_hash(obj) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sem_hash(data: dict) -> str:
    """源语义哈希:剔除 pins 后的规范哈希(pins 失效判定依据)。"""
    return obj_hash({k: v for k, v in data.items() if k != "pins"})


def new_receipt(diagram_type: str, source_hash: str, renderer_version: str) -> dict:
    return {
        "ok": False,
        "diagram_type": diagram_type,
        "source_hash": source_hash,
        "renderer_version": renderer_version,
        "pins_status": "none",
        "draft": False,
        "gates": [],
        "candidates": None,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }


def gate(receipt: dict, name: str, ok: bool, detail: str = "") -> None:
    receipt["gates"].append({"name": name, "ok": ok, "detail": detail[:600]})


def write_receipt(path: Path, receipt: dict) -> None:
    receipt["ok"] = all(g["ok"] for g in receipt["gates"]) if receipt["gates"] else False
    Path(path).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
