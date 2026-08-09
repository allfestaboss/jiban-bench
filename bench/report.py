#!/usr/bin/env python3
"""課題をまたいでコストの伸び方を出す。

    python3 -m bench.report

腕の差が点数に出ないとき、実務に効くのは「仕事量を増やしたときに
どれだけ膨らむか」の傾きである。1件あたりの単価がそのまま
「何分の一で回せるか」になる。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import cost as costmod

ROOT = Path(__file__).resolve().parent.parent
ARMS = ["armA", "armB", "armC", "armD"]
DESC = {
    "armA": "知識なし",
    "armB": "知識のみ",
    "armC": "知識+コード実行",
    "armD": "知識+実行+検査器",
}


def _score(task_id: str, arm: str) -> float | None:
    p = ROOT / "out" / f"{task_id}.json"
    if not p.exists():
        return None
    for r in json.loads(p.read_text(encoding="utf-8")):
        if Path(r["file"]).stem == arm:
            return r["score"]
    return None


def main() -> int:
    tasks = sorted(d.name for d in (ROOT / "tasks").iterdir() if d.is_dir())
    tasks = [t for t in tasks if (ROOT / "attempts" / t / "cost.json").exists()]
    if len(tasks) < 2:
        print("課題が2つ以上ないと伸びが出せない。")
        return 1

    work = {t: costmod.workload(t) for t in tasks}
    costs = {t: costmod.load(t) for t in tasks}
    for t in tasks:
        if costs[t]:
            costmod.require_env(t)

    print("== 仕事量とコストの伸び ==")
    print()
    print("課題ごとの仕事量:")
    for t in tasks:
        w = work[t]
        print(f"  {t}: {w['cases']}ケース / SPT {w['spt']}点 / 判定対象 {w['targets']}点")
    lo, hi = tasks[0], tasks[-1]
    scale = work[hi]["targets"] / work[lo]["targets"] if work[lo]["targets"] else 0
    print(f"  → {lo} から {hi} で仕事量 {scale:.1f}倍")

    L, R = costmod.ljust, costmod.rjust
    print()
    hdr = L("腕", 22)
    for t in tasks:
        hdr += R(t + " 点", 10) + R(t + " tok", 11) + R("tok/点", 9)
    hdr += R("tok伸び", 9)
    print(hdr)
    print("-" * costmod.width(hdr))

    for arm in ARMS:
        line = L(arm + " " + DESC[arm], 22)
        first = last = None
        for t in tasks:
            s = _score(t, arm)
            c = costs[t].get(arm)
            u = work[t]["targets"]
            line += R(f"{s:.1f}" if s is not None else "-", 10)
            line += R(costmod.fmt_tokens(c.tokens) if c else "-", 11)
            line += R(f"{c.per_unit(u):.0f}" if c and c.per_unit(u) else "-", 9)
            if c and c.tokens:
                if first is None:
                    first = c.tokens
                last = c.tokens
        growth = f"{last / first:.1f}×" if first and last else "-"
        print(line + R(growth, 9))

    print()
    print(f"※ 仕事量が {scale:.1f}倍になったとき、トークンが何倍になったかが右端。")
    print("   比例（≒仕事量倍率）に近いほど、その腕は1件ずつ手で処理している。")

    # 単価の比を出す
    ref = costs[hi]
    pri = [(a, ref[a]) for a in ARMS if a in ref and ref[a].tokens]
    if len(pri) >= 2:
        pri.sort(key=lambda x: x[1].tokens)
        cheap, dear = pri[0], pri[-1]
        u = work[hi]["targets"]
        print()
        print(f"   {hi} での単価: {cheap[0]} {cheap[1].per_unit(u):.0f} tok/点 "
              f"←→ {dear[0]} {dear[1].per_unit(u):.0f} tok/点 "
              f"（{dear[1].tokens / cheap[1].tokens:.1f}倍）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
