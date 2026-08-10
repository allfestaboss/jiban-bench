"""課題文に、その課題の答え（FL値）が書いていないかを機械照合する。

    python3 -m bench.leak          # 全課題
    python3 -m bench.leak T001

シリーズの別のベンチ（bim-bench）で、課題文の説明文に設問の答えを印字したまま
腕を走らせる事故を起こした。腕の3走すべてが独立に申告して分かった。
較正も敵対テストも参照解の関数なので、**原理的に課題文を見ていない。**
シリーズ8本すべてに同じ検査を当てた。

**本ベンチは出なかった。**FL値は課題文に1つも出ていない。
課題文が持つ数値は与件（地下水位・単位体積重量・地震動の区分）と出典の座標だけで、
**答えは全てボーリングデータから計算する側にある。**設計としてそうなっている。

**null も検査で出す。**「見つからなかった」は、検査が走っていて初めて意味を持つ。

## 判定力について

FL値は小数第3位まで（`0.327`）なので偶然一致することはまず無い。
**ただし数値は語の区切りで照合する。**部分文字列でやると `0.32` が `0.327` に、
小さい整数が桁の中に当たる。sekisan-bench で実際に誤検出を出した罠である。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def texts(o) -> str:
    if isinstance(o, dict):
        return "\n".join(texts(v) for v in o.values())
    if isinstance(o, list):
        return "\n".join(texts(v) for v in o)
    return str(o)


def occurs(needle: str, hay: str) -> bool:
    """数値は語の区切りで照合する。部分文字列でやると桁の中に当たる。"""
    return re.search(r"(?<![\d.])" + re.escape(needle) + r"(?![\d.])", hay) is not None


def check(task_id: str) -> int:
    tp = ROOT / "tasks" / task_id / "task.json"
    rp = ROOT / "reference" / f"{task_id}.json"
    if not tp.exists() or not rp.exists():
        return 0
    task = json.loads(tp.read_text(encoding="utf-8"))
    ref = json.loads(rp.read_text(encoding="utf-8"))
    body = texts(task)

    answers = []
    for r in ref.get("results", []):
        for pt in r.get("points", []):
            if pt.get("fl") is not None:
                answers.append((r.get("boring_id"), pt.get("depth"), f"{float(pt['fl']):.3f}"))

    hits = [(b, d, a) for b, d, a in answers if occurs(a, body)]
    print(f"=== {task_id} 課題文に FL値 が書いていないか ===")
    print(f"  FL値 {len(answers)}件（小数第3位まであるので全件が判定可）")
    for b, d, a in hits:
        print(f"  [漏れ] ボーリング{b} 深度{d}m: FL={a}")
    print()
    if hits:
        print(f"**漏れ {len(hits)}件。**課題文を読むだけで答えられる。")
        return 1
    print("漏れなし。課題文の数値は与件（地下水位・単位体積重量・地震動の区分）と"
          "出典の座標だけで、答えは全てボーリングデータから計算する側にある。")
    return 0


def main() -> int:
    tasks = sys.argv[1:] or [d.name for d in sorted((ROOT / "tasks").iterdir()) if d.is_dir()]
    bad = 0
    for i, t in enumerate(tasks):
        if i:
            print()
        bad += check(t)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
