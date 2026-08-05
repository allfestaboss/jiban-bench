"""参照解の較正。

液状化判定の計算モジュールを、独立に手で追った算術と突き合わせる。
手計算側はモジュールの関数を一切呼ばない——同じ関数を呼んで比べても
検査にならないので、リテラルの四則演算だけで書く。

    python -m bench.selfcheck [T001|T002]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from .build_ref import build

ROOT = Path(__file__).resolve().parent.parent
TOL = 1e-6

KEYS = ["sigma_v", "sigma_v_eff", "n1", "c_fc", "na", "rl", "cw", "r", "rd", "l", "fl"]


def hand_T001() -> dict:
    """T001 / boring 761324 / 深度4.30m。

    データ: N=10（開始深度4.15m）、Fc=3.7%（4.15-4.45m）
    与件:   hw=3.41m、γt=18.0(0-1.9m)/19.0(1.9-5.7m)、khgL=0.80、レベル2タイプII
    """
    z = 4.15 + 0.15
    sigma_v = 18.0 * 1.9 + 19.0 * (z - 1.9)
    u = 9.8 * (z - 3.41)
    sigma_v_eff = sigma_v - u
    n1 = 170.0 * 10 / (sigma_v_eff + 70.0)
    c = 1.0  # Fc=3.7 < 10
    na = c * (n1 + 2.47) - 2.47
    rl = 0.0882 * math.sqrt((0.85 * na + 2.1) / 1.7)  # Na < 14
    cw = 3.3 * rl + 0.67  # レベル2タイプII、0.1 < RL <= 0.4
    r = cw * rl
    rd = 1.0 - 0.015 * z
    l = rd * 0.80 * sigma_v / sigma_v_eff
    return {"case": (761324, "L2-II"), "depth": z, "sigma_v": sigma_v,
            "sigma_v_eff": sigma_v_eff, "n1": n1, "c_fc": c, "na": na, "rl": rl,
            "cw": cw, "r": r, "rd": rd, "l": l, "fl": r / l}


def hand_T002() -> dict:
    """T002 / boring 761323 / レベル2タイプI / 深度3.30m。

    T001 と別の枝を通す点を選んである:
      Na >= 14 なので RL は第2の枝（1.6e-6(Na-14)^4.5 の項が効く）
      レベル2タイプI なので cW = 1.0 固定

    データ: N=13（開始深度3.15m）、Fc=5.9%（3.15-3.45m）
    与件:   hw=3.01m、γt=18.0(0-1.0m)/18.0(1.0-3.7m)、khgL=0.60
    """
    z = 3.15 + 0.15
    sigma_v = 18.0 * 1.0 + 18.0 * (z - 1.0)
    u = 9.8 * (z - 3.01)
    sigma_v_eff = sigma_v - u
    n1 = 170.0 * 13 / (sigma_v_eff + 70.0)
    c = 1.0  # Fc=5.9 < 10
    na = c * (n1 + 2.47) - 2.47
    rl = 0.0882 * math.sqrt(na / 1.7) + 1.6e-6 * (na - 14.0) ** 4.5  # Na >= 14
    cw = 1.0  # レベル2タイプI
    r = cw * rl
    rd = 1.0 - 0.015 * z
    l = rd * 0.60 * sigma_v / sigma_v_eff
    return {"case": (761323, "L2-I"), "depth": z, "sigma_v": sigma_v,
            "sigma_v_eff": sigma_v_eff, "n1": n1, "c_fc": c, "na": na, "rl": rl,
            "cw": cw, "r": r, "rd": rd, "l": l, "fl": r / l}


HANDS = {"T001": hand_T001, "T002": hand_T002}


def main() -> int:
    task_id = sys.argv[1] if len(sys.argv) > 1 else "T001"
    ref = build(task_id)
    hand = HANDS[task_id]()
    bid, sid = hand["case"]

    case = next((r for r in ref["results"]
                 if r["boring_id"] == bid and r["seismic_id"] == sid), None)
    if case is None:
        print(f"NG: ケース {bid}/{sid} が参照解に無い")
        return 1
    got = next((p for p in case["points"] if abs(p["depth"] - hand["depth"]) < 1e-9), None)
    if got is None:
        print(f"NG: 深度 {hand['depth']}m の点が無い")
        return 1

    print(f"=== {task_id} / boring {bid} / {sid} / 深度 {hand['depth']:.2f}m ===")
    print(f"{'量':<10}{'手計算':>16}{'モジュール':>16}   {'差':>12}")
    print("-" * 58)
    ok = True
    for key in KEYS:
        h, m = hand[key], got[key]
        diff = abs(h - m)
        if diff > TOL:
            ok = False
        print(f"{key:<10}{h:>16.9f}{m:>16.9f}   {diff:>12.2e}" + ("" if diff <= TOL else "  <-- NG"))

    print()
    print(f"判定: FL = {got['fl']:.4f} → {'液状化する' if got['fl'] < 1.0 else '液状化しない'}")
    s = ref["summary"]
    print(f"参照解全体: {s['n_case']}ケース / SPT {s['n_spt']}点 / 対象 {s['n_target']}点 / 液状化 {s['n_liquefy']}点")
    print()
    print("較正:", "OK（手計算と一致）" if ok else "NG（不一致あり）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
