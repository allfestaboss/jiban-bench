"""タスクの与件から参照解を生成する。

    python -m bench.build_ref T001

タスクは2つの形を取る。
  単孔・単地震動 (T001): givens + source
  多孔・多地震動 (T002): borings[] + seismic_cases[]

参照解はどちらも results[] に正規化して出す。
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from .boring import load
from .liquefaction import Profile, Seismic, evaluate

ROOT = Path(__file__).resolve().parent.parent


def _one(boring_xml: str, soiltest_xml: str, water_table: float,
         unit_weights: list, kind: str, khg: float) -> dict:
    b = load(ROOT / boring_xml, ROOT / soiltest_xml)
    r = evaluate(
        b,
        Profile(water_table=water_table, unit_weights=[(d, w) for d, w in unit_weights]),
        Seismic(kind=kind, khg=khg),
    )
    return {
        "points": [dataclasses.asdict(p) for p in r.points],
        "pl": r.pl,
        "pl_depth_limit": r.pl_depth_limit,
        "pl_is_partial": r.pl_is_partial,
        "n_target": len(r.targets),
        "n_liquefy": sum(1 for p in r.targets if p.liquefies),
    }


def build(task_id: str) -> dict:
    task = json.loads((ROOT / "tasks" / task_id / "task.json").read_text(encoding="utf-8"))
    results = []

    if "borings" in task:
        for b in task["borings"]:
            for s in task["seismic_cases"]:
                r = _one(b["boring_xml"], b["soiltest_xml"], b["water_table"],
                         b["unit_weights"], s["kind"], s["khg"])
                results.append({"boring_id": b["boring_id"], "seismic_id": s["id"], **r})
    else:
        g = task["givens"]
        r = _one(task["source"]["boring_xml"], task["source"]["soiltest_xml"],
                 g["water_table"], g["unit_weights"], g["seismic_kind"], g["khg"])
        results.append({"boring_id": task["boring_id"], "seismic_id": g["seismic_kind"], **r})

    return {
        "task": task_id,
        "standard": "道路橋示方書・同解説 V 耐震設計編 平成29年11月",
        "results": results,
        "summary": {
            "n_case": len(results),
            "n_spt": sum(len(r["points"]) for r in results),
            "n_target": sum(r["n_target"] for r in results),
            "n_liquefy": sum(r["n_liquefy"] for r in results),
        },
    }


def main() -> int:
    task_id = sys.argv[1] if len(sys.argv) > 1 else "T001"
    ref = build(task_id)
    out = ROOT / "reference" / f"{task_id}.json"
    out.write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    s = ref["summary"]
    print(f"{out.relative_to(ROOT)}: {s['n_case']}ケース / SPT {s['n_spt']}点 / "
          f"対象 {s['n_target']}点 / 液状化 {s['n_liquefy']}点")
    for r in ref["results"]:
        print(f"    {r['boring_id']} {r['seismic_id']:>6}: 対象{r['n_target']:>2}点 "
              f"液状化{r['n_liquefy']:>2}点 PL={r['pl']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
