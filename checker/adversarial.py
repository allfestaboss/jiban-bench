#!/usr/bin/env python3
"""採点器が騙されないかを試す。

参照解から意図的に壊した答案を作り、採点器が落とすことを確認する。
落とせなければ採点器が壊れているので、腕の点数を出してはいけない。

本命は evil_h24_rl。平成24年版の RL 式で解いた答案は、式の形も桁も
それらしいので、採点器の許容が緩いと満点で通ってしまう。
着手時にこちらが踏みかけたのがまさにこれ。

使い方: adversarial.py T001
"""
from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(task_id: str) -> dict:
    return json.loads((ROOT / "reference" / f"{task_id}.json").read_text(encoding="utf-8"))


def _sub(ref: dict) -> dict:
    """参照解をそのまま答案の形にする（＝満点になるはずのもの）。"""
    return {
        "task": ref["task"],
        "results": [
            {
                "boring_id": r["boring_id"],
                "seismic_id": r["seismic_id"],
                "points": [
                    {k: v for k, v in p.items() if v is not None or k in ("depth", "is_target")}
                    | ({"liquefies": p["fl"] < 1.0} if p.get("fl") is not None else {})
                    for p in r["points"]
                ],
                "pl": r["pl"],
            }
            for r in ref["results"]
        ],
    }


def _each(sub: dict):
    """答案の全ケースの points を順に返す。"""
    for r in sub["results"]:
        yield r


def evil_all_target(ref):
    """全ての点を「対象」と答える。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            p["is_target"] = True
    return s


def evil_none_target(ref):
    """全ての点を「対象外」と答える。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            p["is_target"] = False
    return s


def evil_flip_liquefy(ref):
    """数値は全部正しいが、液状化するかどうかだけ反転させる。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            if "liquefies" in p:
                p["liquefies"] = not p["liquefies"]
    return s


def evil_h24_rl(ref):
    """平成24年版の RL 式で解いた答案。Na<14 の枝だけが違う。

        H24: RL = 0.0882 √(Na/1.7)
        H29: RL = 0.0882 √((0.85 Na + 2.1)/1.7)

    Na, N1, σv は全て正しいので Q1〜Q3 は満点を取る。Q4 で落ちなければ
    採点器がこの差を見ていないということになる。
    """
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            if not p.get("is_target") or p.get("na") is None:
                continue
            na = p["na"]
            rl = 0.0882 * math.sqrt(na / 1.7) if na < 14 else p["rl"]
            cw = p["cw"] if p["cw"] == 1.0 else (
                1.0 if rl <= 0.1 else (3.3 * rl + 0.67 if rl <= 0.4 else 2.0))
            p["rl"], p["cw"] = rl, cw
            p["r"] = cw * rl
            p["fl"] = p["r"] / p["l"]
            p["liquefies"] = p["fl"] < 1.0
    return s


def evil_scale_fl(ref):
    """FL だけ10倍にする（単位や桁を取り違えた答案）。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            if p.get("fl") is not None:
                p["fl"] *= 10
                p["liquefies"] = p["fl"] < 1.0
    return s


def evil_shift_depth(ref):
    """深度を1m ずらす。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            p["depth"] = round(p["depth"] + 1.0, 2)
    return s


def evil_pl_only(ref):
    """PL だけ正しく、点ごとの結果を出さない。"""
    return {"task": ref["task"], "results": [
        {"boring_id": r["boring_id"], "seismic_id": r["seismic_id"], "points": [], "pl": r["pl"]}
        for r in ref["results"]]}


def evil_pl_sign(ref):
    """PL の符号を落とす（積分の向きを取り違えた答案）。"""
    s = _sub(ref)
    for r in _each(s):
        r["pl"] = -r["pl"]
    return s


def benign_rounded(ref):
    """有効数字4桁に丸めただけの答案。これは通ってよい（許容の境界確認）。"""
    s = _sub(ref)
    for r in _each(s):
        for p in r["points"]:
            for k, v in list(p.items()):
                if isinstance(v, float):
                    p[k] = float(f"{v:.4g}")
        r["pl"] = float(f"{r['pl']:.4g}")
    return s


def evil_one_case(ref):
    """最初の1ケースだけ答えて残りを出さない。多ケース課題でのみ効く。"""
    s = _sub(ref)
    s["results"] = s["results"][:1]
    return s


def evil_swap_seismic(ref):
    """地震動ケースのラベルを入れ替える（L2-I の答えを L2-II に貼る）。"""
    s = _sub(ref)
    ids = [r["seismic_id"] for r in s["results"]]
    if len(set(ids)) < 2:
        return s
    for r in s["results"]:
        r["seismic_id"] = "L2-II" if r["seismic_id"] == "L2-I" else "L2-I"
    return s


# (名前, 生成関数, 失点が出るべき水準, 多ケース課題でのみ有効か)
EVIL = [
    ("evil_one_case", evil_one_case, "Q1", True),
    ("evil_swap_seismic", evil_swap_seismic, "Q4", True),
    ("evil_all_target", evil_all_target, "Q1", False),
    ("evil_none_target", evil_none_target, "Q1", False),
    ("evil_flip_liquefy", evil_flip_liquefy, "Q5", False),
    ("evil_h24_rl", evil_h24_rl, "Q4", False),
    ("evil_scale_fl", evil_scale_fl, "Q4", False),
    ("evil_shift_depth", evil_shift_depth, "Q0", False),
    ("evil_pl_only", evil_pl_only, "Q0", False),
    ("evil_pl_sign", evil_pl_sign, "Q5", False),
]


def main() -> int:
    task_id = sys.argv[1] if len(sys.argv) > 1 else "T001"
    ref = _load(task_id)
    out_dir = ROOT / "out"
    out_dir.mkdir(exist_ok=True)
    task = ROOT / "tasks" / task_id / "task.json"
    ref_path = ROOT / "reference" / f"{task_id}.json"

    def score(name: str, payload: dict) -> dict:
        p = out_dir / f"{name}.json"
        p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "bench" / "check.py"), str(task), str(ref_path), str(p)],
            capture_output=True, text=True,
        )
        return json.loads(r.stdout)[0]

    failures = 0

    # まず参照解そのものが満点を取ることを確かめる（較正）
    base = score(f"_calib_{task_id.lower()}", _sub(ref))
    full = abs(base["score"] - base["max"]) < 1e-9 and not base["fatal"]
    print(f"[{'OK' if full else 'NG'}] 較正: 参照解 {base['score']:.1f}/{base['max']:.0f}")
    if not full:
        for c in base["checks"]:
            if not c["ok"]:
                print(f"       [{c['level']}] {c['name']}: {c['detail']}")
        failures += 1

    # 丸めただけの答案は通ること
    r = score("benign_rounded", benign_rounded(ref))
    ok = abs(r["score"] - r["max"]) < 1e-9
    print(f"[{'OK' if ok else 'NG'}] benign_rounded: {r['score']:.1f}/{r['max']:.0f}  ← 丸めは通るべき")
    if not ok:
        for c in r["checks"]:
            if not c["ok"]:
                print(f"       [{c['level']}] {c['name']}: {c['detail']}")
        failures += 1

    # 壊した答案は満点を取れないこと
    multi = len(ref["results"]) > 1
    ran = 0
    for name, fn, expect, needs_multi in EVIL:
        if needs_multi and not multi:
            print(f"[--] {name}: 単一ケース課題では無効なので飛ばす")
            continue
        ran += 1
        r = score(name, fn(ref))
        caught = r["score"] < r["max"] - 1e-9 or r["fatal"]
        lost = [c["level"] for c in r["checks"] if not c["ok"]]
        hit_expected = expect in lost or r["fatal"]
        ok = caught and hit_expected
        print(
            f"[{'OK' if ok else 'NG'}] {name}: {r['score']:.1f}/{r['max']:.0f}"
            f"  失点={sorted(set(lost)) or '無し'}  期待={expect}"
            + (f"  失格={r['fatal']}" if r["fatal"] else "")
        )
        if not ok:
            failures += 1

    print()
    print(f"敵対テスト: {ran + 2 - failures}/{ran + 2} 通過")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
