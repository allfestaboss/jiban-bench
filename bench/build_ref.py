"""タスクの与件から参照解を生成する。

    python -m bench.build_ref T001
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from .boring import load
from .liquefaction import Profile, Seismic, evaluate

ROOT = Path(__file__).resolve().parent.parent


def build(task_id: str) -> dict:
    task = json.loads((ROOT / "tasks" / task_id / "task.json").read_text(encoding="utf-8"))
    g = task["givens"]
    b = load(ROOT / task["source"]["boring_xml"], ROOT / task["source"]["soiltest_xml"])
    result = evaluate(
        b,
        Profile(water_table=g["water_table"], unit_weights=[(d, w) for d, w in g["unit_weights"]]),
        Seismic(kind=g["seismic_kind"], khg=g["khg"]),
    )
    return {
        "task": task_id,
        "boring_id": task["boring_id"],
        "standard": "道路橋示方書・同解説 V 耐震設計編 平成29年11月",
        "points": [dataclasses.asdict(p) for p in result.points],
        "pl": result.pl,
        "summary": {
            "n_spt": len(result.points),
            "n_target": len(result.targets),
            "n_liquefy": sum(1 for p in result.targets if p.liquefies),
        },
    }


def main() -> int:
    task_id = sys.argv[1] if len(sys.argv) > 1 else "T001"
    ref = build(task_id)
    out = ROOT / "reference" / f"{task_id}.json"
    out.write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    s = ref["summary"]
    print(f"{out.relative_to(ROOT)}: SPT {s['n_spt']}点 / 対象 {s['n_target']}点 / 液状化 {s['n_liquefy']}点 / PL={ref['pl']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
