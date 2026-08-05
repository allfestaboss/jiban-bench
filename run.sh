#!/usr/bin/env bash
# 使い方: ./run.sh [T001 T002 ...]   引数なしで全課題
#
# 採点の前に必ず (1)較正 (2)敵対テスト を通す。どちらかが落ちたら数字を出さない。
set -euo pipefail
cd "$(dirname "$0")"
PY=python3
TASKS=("$@"); [ ${#TASKS[@]} -eq 0 ] && TASKS=($(ls tasks))
mkdir -p out

for T in "${TASKS[@]}"; do
  REF="reference/${T}.json"
  TASK="tasks/$T/task.json"

  # (0) 参照解を作り直す。与件かデータが変わっていればここで反映される。
  $PY -m bench.build_ref "$T" >/dev/null

  # (1) 較正。手計算と一致しなければ、参照解そのものを信用してはいけない。
  $PY -m bench.selfcheck > "out/${T}_selfcheck.txt" || {
    echo "較正に失敗。out/${T}_selfcheck.txt を見ること。"; exit 1; }
  echo "較正OK: $(grep '較正:' "out/${T}_selfcheck.txt")"

  # (2) 敵対テスト。採点器が騙されないか。
  $PY checker/adversarial.py "$T" > "out/${T}_adversarial.txt" || {
    echo "敵対テストに失敗。out/${T}_adversarial.txt を見ること。"; exit 1; }
  echo "敵対OK: $(grep -c '^\[OK' "out/${T}_adversarial.txt") ケース"

  FILES=("out/_calib_$(echo "$T" | tr 'A-Z' 'a-z').json")
  for f in attempts/$T/*.json; do [ -e "$f" ] && FILES+=("$f"); done

  $PY bench/check.py "$TASK" "$REF" "${FILES[@]}" > "out/${T}.json"

  T="$T" $PY - <<'PY'
import json, os, pathlib
T = os.environ["T"]
rows = json.loads(pathlib.Path(f"out/{T}.json").read_text(encoding="utf-8"))
lv = ["Q1", "Q2", "Q3", "Q4", "Q5"]
label = {"Q1": "対象層", "Q2": "応力", "Q3": "補正N", "Q4": "強度比", "Q5": "判定/PL"}
w = 16
print(f"\n== {T} ==")
print(f"{'提出':<{w}}" + "".join(f"{label[l]:>10}" for l in lv) + f"{'合計':>12}{'%':>8}")
print("-" * (w + 10 * len(lv) + 20))
for r in rows:
    name = pathlib.Path(r["file"]).stem.replace(f"_calib_{T.lower()}", "参照解")
    got = {l: 0.0 for l in lv}; mx = {l: 0.0 for l in lv}
    for c in r["checks"]:
        if c["level"] in got:
            got[c["level"]] += c["points"]; mx[c["level"]] += c["max"]
    cells = "".join((f"{got[l]:.1f}/{mx[l]:.0f}" if mx[l] else "-").rjust(10) for l in lv)
    pct = 100 * r["score"] / r["max"] if r["max"] else 0
    print(f"{name:<{w}}{cells}{r['score']:>8.1f}/{r['max']:<3.0f}{pct:>7.1f}%"
          + ("   ★失格" if r.get("fatal") else ""))
print()
for r in rows:
    fails = [c for c in r["checks"] if not c["ok"]]
    if fails:
        print(f"■ {pathlib.Path(r['file']).stem} の失点:")
        if r.get("fatal"):
            print(f"   ★失格: {r['fatal']}")
        for c in fails:
            print(f"   [{c['level']}] -{c['max'] - c['points']:.1f}点  {c['name']}\n           {c['detail']}")
PY
done
echo
echo "詳細: out/<TASK>.json  敵対: out/<TASK>_adversarial.txt"
