#!/usr/bin/env python3
"""答案の自己整合を検査する。armD に渡す検査器。

**参照解は一切見ない。** 見ているのは答案の中だけで、
「示方書の式どうしが噛み合っているか」しか判定しない。

したがってこれを通しても正解とは限らない。
σv が与件と合っているか、判定対象土層の選定が妥当か、は検査できない。
捕まえられるのは算術のずれと式の取り違えだけである。

使い方: validate.py <answer.json>
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

TOL = 0.01  # 相対許容 1%

REQUIRED = ["depth", "is_target"]
TARGET_KEYS = ["sigma_v", "sigma_v_eff", "n1", "c_fc", "na", "rl", "cw", "r", "rd", "l", "fl"]


def near(a, b, tol=TOL) -> bool:
    if a is None or b is None:
        return False
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(a) and math.isfinite(b)):
        return False
    return abs(a - b) <= max(abs(b), 1e-9) * tol


def expected_c_fc(fc: float) -> float:
    if fc < 10.0:
        return 1.0
    if fc < 40.0:
        return (fc + 20.0) / 30.0
    return (fc - 16.0) / 12.0


def expected_rl(na: float) -> float:
    if na < 14.0:
        return 0.0882 * math.sqrt(max(0.0, 0.85 * na + 2.1) / 1.7)
    return 0.0882 * math.sqrt(na / 1.7) + 1.6e-6 * (na - 14.0) ** 4.5


def check(ans: dict) -> list[str]:
    problems: list[str] = []
    points = ans.get("points")
    if not isinstance(points, list) or not points:
        return ["points が無いか空"]

    for i, p in enumerate(points):
        for k in REQUIRED:
            if k not in p:
                problems.append(f"[{i}] {k} が無い")
        if not p.get("is_target"):
            continue
        z = p.get("depth")
        missing = [k for k in TARGET_KEYS if p.get(k) is None]
        if missing:
            problems.append(f"[{z}m] 対象なのに {', '.join(missing)} が無い")
            continue

        if p["sigma_v_eff"] > p["sigma_v"] + 1e-9:
            problems.append(f"[{z}m] σv' が σv を超えている")
        if not near(p["rd"], 1.0 - 0.015 * z):
            problems.append(f"[{z}m] rd が 1.0-0.015x と合わない（答={p['rd']}）")
        if not near(p["n1"], 170.0 * p["n_value"] / (p["sigma_v_eff"] + 70.0)) and "n_value" in p:
            problems.append(f"[{z}m] N1 が 170N/(σv'+70) と合わない（答={p['n1']}）")
        if p.get("fc") is not None and not near(p["c_fc"], expected_c_fc(p["fc"])):
            problems.append(f"[{z}m] cFC が FC={p['fc']}% に対する値と合わない（答={p['c_fc']}）")
        if not near(p["na"], p["c_fc"] * (p["n1"] + 2.47) - 2.47):
            problems.append(f"[{z}m] Na が cFC(N1+2.47)-2.47 と合わない（答={p['na']}）")
        if not near(p["rl"], expected_rl(p["na"])):
            problems.append(f"[{z}m] RL が Na={p['na']:.3f} に対する値と合わない（答={p['rl']}）")
        if not near(p["r"], p["cw"] * p["rl"]):
            problems.append(f"[{z}m] R が cW·RL と合わない（答={p['r']}）")
        if not near(p["l"], p["rd"] * ans.get("khg", 0) * p["sigma_v"] / p["sigma_v_eff"]) and ans.get("khg"):
            problems.append(f"[{z}m] L が rd·khgL·σv/σv' と合わない（答={p['l']}）")
        if not near(p["fl"], p["r"] / p["l"]):
            problems.append(f"[{z}m] FL が R/L と合わない（答={p['fl']}）")
        if p.get("liquefies") is not None and bool(p["liquefies"]) != (p["fl"] < 1.0):
            problems.append(f"[{z}m] liquefies が FL<1.0 と合わない")

    if ans.get("pl") is None:
        problems.append("pl が無い")
    elif ans["pl"] < 0:
        problems.append(f"PL が負（{ans['pl']}）。積分の向きを確認すること")
    return problems


def main() -> int:
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    # 単一ケース形（トップレベルに points）も多ケース形（results[]）も受ける
    cases = ans.get("results") or [ans]
    total = 0
    for c in cases:
        label = (f"{c.get('boring_id')} {c.get('seismic_id')}: "
                 if c.get("boring_id") is not None else "")
        c = {**c, "khg": c.get("khg", ans.get("khg"))}
        problems = check(c)
        total += len(problems)
        if problems:
            print(f"{label}自己整合 NG（{len(problems)}件）")
            for x in problems:
                print("    -", x)
        else:
            print(f"{label}自己整合 OK")
    print()
    if total:
        print(f"自己整合: NG（全{len(cases)}ケース中 {total}件の指摘）")
        return 1
    print(f"自己整合: OK（全{len(cases)}ケース、式どうしは噛み合っている）")
    print("※ 与件との整合と判定対象土層の選定は検査していない。正解の保証ではない。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
