"""参照解の較正。

液状化判定の計算モジュールを、独立に手で追った算術と突き合わせる。
手計算側はモジュールの関数を一切呼ばない——同じ関数を呼んで比べても
検査にならないので、リテラルの四則演算だけで書く。

    python -m bench.selfcheck
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from .boring import load
from .liquefaction import Profile, Seismic, evaluate

ROOT = Path(__file__).resolve().parent.parent
TOL = 1e-6


def hand_calculation() -> dict[str, float]:
    """T001 の深度4.30m を手で追う。

    データ（corpus/kunijiban/761324_*.xml より）:
        N = 10          標準貫入試験 開始深度 4.15m → 区間中央 4.30m
        Fc = 3.7 %      土質試験 4.15-4.45m
    与件（tasks/T001/task.json より）:
        hw = 3.41 m
        γt = 18.0 (0-1.9m), 19.0 (1.9-5.7m)
        khgL = 0.80, レベル2地震動 タイプII
    """
    z = 4.15 + 0.15  # 4.30

    # --- 全上載圧 σv ---
    sigma_v = 18.0 * 1.9 + 19.0 * (z - 1.9)
    #        = 34.2 + 19.0 * 2.40 = 34.2 + 45.6 = 79.8

    # --- 間隙水圧と有効上載圧 σv' ---
    u = 9.8 * (z - 3.41)  # 9.8 * 0.89 = 8.722
    sigma_v_eff = sigma_v - u  # 79.8 - 8.722 = 71.078

    # --- N1 = 170N/(σv'+70) ---
    n1 = 170.0 * 10 / (sigma_v_eff + 70.0)  # 1700 / 141.078

    # --- cFC: Fc = 3.7 < 10 なので 1.0 ---
    c = 1.0

    # --- Na = cFC(N1+2.47) - 2.47 ---
    na = c * (n1 + 2.47) - 2.47

    # --- RL: Na < 14 の枝（平成29年版）---
    rl = 0.0882 * math.sqrt((0.85 * na + 2.1) / 1.7)

    # --- cW: レベル2タイプII、0.1 < RL <= 0.4 ---
    cw = 3.3 * rl + 0.67

    r = cw * rl
    rd = 1.0 - 0.015 * z  # 1.0 - 0.0645 = 0.9355
    l = rd * 0.80 * sigma_v / sigma_v_eff
    fl = r / l

    return {
        "depth": z,
        "sigma_v": sigma_v,
        "sigma_v_eff": sigma_v_eff,
        "n1": n1,
        "c_fc": c,
        "na": na,
        "rl": rl,
        "cw": cw,
        "r": r,
        "rd": rd,
        "l": l,
        "fl": fl,
    }


def main() -> int:
    task = json.loads((ROOT / "tasks" / "T001" / "task.json").read_text(encoding="utf-8"))
    g = task["givens"]
    b = load(
        ROOT / task["source"]["boring_xml"],
        ROOT / task["source"]["soiltest_xml"],
    )
    profile = Profile(
        water_table=g["water_table"],
        unit_weights=[(d, w) for d, w in g["unit_weights"]],
    )
    seismic = Seismic(kind=g["seismic_kind"], khg=g["khg"])
    result = evaluate(b, profile, seismic)

    hand = hand_calculation()
    got = next((p for p in result.points if abs(p.depth - hand["depth"]) < 1e-9), None)
    if got is None:
        print(f"NG: 深度 {hand['depth']}m の点がモジュール側に無い")
        return 1

    print(f"=== T001 / boring {task['boring_id']} / 深度 {hand['depth']:.2f}m ===")
    print(f"{'量':<10}{'手計算':>16}{'モジュール':>16}   {'差':>12}")
    print("-" * 58)
    ok = True
    for key in ("sigma_v", "sigma_v_eff", "n1", "c_fc", "na", "rl", "cw", "r", "rd", "l", "fl"):
        h = hand[key]
        m = getattr(got, key)
        diff = abs(h - m)
        flag = "" if diff <= TOL else "  <-- NG"
        if diff > TOL:
            ok = False
        print(f"{key:<10}{h:>16.9f}{m:>16.9f}   {diff:>12.2e}{flag}")

    print()
    print(f"判定: FL = {got.fl:.4f} → {'液状化する' if got.fl < 1.0 else '液状化しない'}")
    print(f"PL   = {result.pl:.3f}")
    print()
    print("--- 全点 ---")
    for p in result.points:
        if p.is_target:
            print(
                f"  {p.depth:>5.2f}m  N={p.n_value:>3}  Fc={p.fc:>5.1f}%  "
                f"Na={p.na:>6.2f}  RL={p.rl:.4f}  R={p.r:.4f}  L={p.l:.4f}  "
                f"FL={p.fl:.3f}  {'液状化' if p.fl < 1.0 else '－'}"
            )
        else:
            print(f"  {p.depth:>5.2f}m  N={p.n_value:>3}  対象外: {p.reason}")

    print()
    print("較正:", "OK（手計算と一致）" if ok else "NG（不一致あり）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
