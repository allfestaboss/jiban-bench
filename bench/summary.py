#!/usr/bin/env python3
"""採点結果を点数とコストの両方で出す。

    python -m bench.summary T002

点数だけの表は、腕が揃って満点になった時点で軸を映さなくなる。
T002 では対象点を6→52に増やしても B・C・D が満点で並び、
差が出たのは単価のほうだった。だから常に両方出す。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import cost as costmod

ROOT = Path(__file__).resolve().parent.parent

LEVELS = ["Q1", "Q2", "Q3", "Q4", "Q5"]
LABEL = {"Q1": "対象層", "Q2": "応力", "Q3": "補正N", "Q4": "強度比", "Q5": "判定/PL"}


def _name(path: str, task_id: str) -> str:
    stem = Path(path).stem
    return "参照解" if stem == f"_calib_{task_id.lower()}" else stem


def render(task_id: str) -> int:
    rows = json.loads((ROOT / "out" / f"{task_id}.json").read_text(encoding="utf-8"))
    costs = costmod.load(task_id)
    meta = costmod.meta(task_id)
    work = costmod.workload(task_id)

    # コストを表に出すなら、何で測ったかが分かっていること。
    # 欠測（測っていない）と未記録（測ったが環境を書いていない）は別物で、
    # 後者を "-" で流すと、後から見て区別がつかなくなる。
    if costs:
        costmod.require_env(task_id)
    units = work["targets"]

    head = f"== {task_id} =="
    if work["cases"]:
        head += f"  {work['cases']}ケース / SPT {work['spt']}点 / 判定対象 {work['targets']}点"
    if meta.get("round"):
        head += f"  （第{meta['round']}回）"
    print()
    print(head)
    if meta.get("note"):
        print(f"   {meta['note']}")

    # 単価の基準は、この回で最も安く済んだ腕
    tokens = {_name(r["file"], task_id): costs.get(_name(r["file"], task_id)) for r in rows}
    valid = [c.tokens for c in tokens.values() if c and c.tokens]
    base = min(valid) if valid else None

    W, L, R = 12, costmod.ljust, costmod.rjust
    line_w = W + 9 * len(LEVELS) + 17 + 34
    print()
    print(L("提出", W) + "".join(R(LABEL[l], 9) for l in LEVELS)
          + R("合計", 10) + R("%", 7) + R("tok", 8) + R("時間", 10)
          + R("tok/点", 9) + R("倍率", 7))
    print("-" * line_w)

    for r in rows:
        name = _name(r["file"], task_id)
        got = {l: 0.0 for l in LEVELS}
        mx = {l: 0.0 for l in LEVELS}
        for c in r["checks"]:
            if c["level"] in got:
                got[c["level"]] += c["points"]
                mx[c["level"]] += c["max"]
        cells = "".join(
            R(f"{got[l]:.0f}/{mx[l]:.0f}" if mx[l] else "-", 9) for l in LEVELS
        )
        pct = 100 * r["score"] / r["max"] if r["max"] else 0
        c = costs.get(name)
        tok = costmod.fmt_tokens(c.tokens) if c else "-"
        sec = costmod.fmt_seconds(c.seconds) if c else "-"
        per = f"{c.per_unit(units):.0f}" if c and c.per_unit(units) else "-"
        ratio = f"{c.tokens / base:.1f}×" if c and c.tokens and base else "-"
        print(L(name, W) + cells + f"{r['score']:>7.1f}/{r['max']:<3.0f}{pct:>6.1f}%"
              + R(tok, 8) + R(sec, 10) + R(per, 9) + R(ratio, 7)
              + ("  ★失格" if r.get("fatal") else ""))

    _callout(rows, costs, task_id, units)

    print()
    for r in rows:
        fails = [c for c in r["checks"] if not c["ok"]]
        if not fails:
            continue
        print(f"■ {_name(r['file'], task_id)} の失点:")
        if r.get("fatal"):
            print(f"   ★失格: {r['fatal']}")
        for c in fails:
            print(f"   [{c['level']}] -{c['max'] - c['points']:.1f}点  {c['name']}")
            print(f"           {c['detail'][:400]}")
    return 0


def _callout(rows, costs, task_id, units) -> None:
    """満点が並んだのに単価が違う場合、それを名指しする。"""
    arms = [r for r in rows if _name(r["file"], task_id) != "参照解"]
    if not arms:
        return
    top = max(r["score"] for r in arms)
    tied = [r for r in arms if abs(r["score"] - top) < 1e-9]
    if len(tied) < 2:
        return
    priced = [(_name(r["file"], task_id), costs.get(_name(r["file"], task_id))) for r in tied]
    priced = [(n, c) for n, c in priced if c and c.tokens]
    if len(priced) < 2:
        return
    priced.sort(key=lambda x: x[1].tokens)
    cheap_n, cheap_c = priced[0]
    dear_n, dear_c = priced[-1]
    if dear_c.tokens < cheap_c.tokens * 1.2:
        return
    print()
    print(f"   ※ {len(tied)}本が {top:.1f}点で並んでいる。点数はもう軸を映していない。")
    print(f"      同じ点を取るのに {dear_n} は {cheap_n} の "
          f"{dear_c.tokens / cheap_c.tokens:.1f}倍のトークンと "
          f"{dear_c.seconds / cheap_c.seconds:.1f}倍の時間を使っている。")
    if units:
        print(f"      単価: {cheap_n} {cheap_c.per_unit(units):.0f} tok/対象点 → "
              f"{dear_n} {dear_c.per_unit(units):.0f} tok/対象点")


def main() -> int:
    return render(sys.argv[1] if len(sys.argv) > 1 else "T001")


if __name__ == "__main__":
    sys.exit(main())
