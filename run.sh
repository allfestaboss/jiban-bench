#!/usr/bin/env bash
# 使い方: ./run.sh [T001 T002 ...]   引数なしで全課題
#
# 採点の前に必ず (1)較正 (2)敵対テスト を通す。どちらかが落ちたら数字を出さない。
# 出力は点数とコストの両方。腕が揃って満点になると点数は軸を映さなくなるので、
# トークン数と所要時間を常に並べる。
set -euo pipefail
cd "$(dirname "$0")"
PY=python3
TASKS=("$@")
if [ ${#TASKS[@]} -eq 0 ]; then
  TASKS=()
  for d in tasks/*/; do TASKS+=("$(basename "$d")"); done
fi
mkdir -p out

# 凍結／事後記録の検算。課題文・参照解・腕への文面が答案の後に動いていたら止める。
$PY -m bench.freeze > out/_freeze.txt 2>&1 || {
  echo "凍結が破れている。out/_freeze.txt を見ること。"; cat out/_freeze.txt; exit 1; }
echo "凍結OK: $(grep -c '^\[OK' out/_freeze.txt) 課題"


for T in "${TASKS[@]}"; do
  REF="reference/${T}.json"
  TASK="tasks/$T/task.json"

  # (0) 参照解を作り直す。与件かデータが変わっていればここで反映される。
  $PY -m bench.build_ref "$T" >/dev/null

  # (1) 較正。手計算と一致しなければ、参照解そのものを信用してはいけない。
  $PY -m bench.selfcheck "$T" > "out/${T}_selfcheck.txt" || {
    echo "較正に失敗。out/${T}_selfcheck.txt を見ること。"; exit 1; }
  echo "較正OK: $(grep '較正:' "out/${T}_selfcheck.txt")"

  # (2) 敵対テスト。採点器が騙されないか。
  $PY -m bench.leak "$T" > "out/${T}_leak.txt" || {
    echo "課題文の照合に失敗。out/${T}_leak.txt を見ること。"; exit 1; }
  echo "課題文OK: $(grep -c '^  \[漏れ\]' "out/${T}_leak.txt") 件"

  $PY checker/adversarial.py "$T" > "out/${T}_adversarial.txt" || {
    echo "敵対テストに失敗。out/${T}_adversarial.txt を見ること。"; exit 1; }
  echo "敵対OK: $(grep -c '^\[OK' "out/${T}_adversarial.txt") ケース"

  FILES=("out/_calib_$(echo "$T" | tr 'A-Z' 'a-z').json")
  for f in attempts/$T/*.json; do
    case "$(basename "$f")" in
      cost.json) continue ;;
    esac
    [ -e "$f" ] && FILES+=("$f")
  done

  $PY bench/check.py "$TASK" "$REF" "${FILES[@]}" > "out/${T}.json"
  $PY -m bench.summary "$T"
done

echo
echo "詳細: out/<TASK>.json  敵対: out/<TASK>_adversarial.txt"
echo "課題をまたいだコストの伸び: python3 -m bench.report"

# 公開メタデータの版ズレ（Zenodo は .zenodo.json を権威として読む）
$PY bench/release_check.py || exit 1
