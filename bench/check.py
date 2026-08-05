#!/usr/bin/env python3
"""液状化判定の機械採点器。参照解だけを真として採点する。

  Q0 形式（読めるか・点が揃っているか）  ※失格判定のみ、配点なし
  Q1 判定対象土層の選定                20点
  Q2 応力 σv, σv'                    15点
  Q3 補正N値 N1, cFC, Na              20点
  Q4 強度と応力比 RL, cW, R, rd, L, FL  30点
  Q5 液状化の判定と PL                 15点

Q1 と Q5 は「判断」、Q2〜Q4 は「計算」。分けてあるのは、
計算が合っていても対象土層の選定を外せば実務では使えないからである。
逆に選定だけ合わせて数字が出せないのも使えない。どちらに転んだかを見る。

使い方: check.py <task.json> <reference.json> <submission.json ...>
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

DEPTH_TOL = 0.02  # 深度の突き合わせ許容 m
REL_TOL = 0.01  # 数値の相対許容 1%
PL_REL_TOL = 0.02  # PL は積分なので少し緩める

POINTS = {"Q1": 20.0, "Q2": 15.0, "Q3": 20.0, "Q4": 30.0, "Q5": 15.0}

Q2_KEYS = ["sigma_v", "sigma_v_eff"]
Q3_KEYS = ["n1", "c_fc", "na"]
Q4_KEYS = ["rl", "cw", "r", "rd", "l", "fl"]


def close(got, want, rel=REL_TOL) -> bool:
    if got is None or want is None:
        return False
    try:
        g = float(got)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(g):
        return False
    if want == 0:
        return abs(g) <= rel
    return abs(g - want) <= abs(want) * rel


def _index(points: list[dict]) -> dict:
    """深度をキーにして引けるようにする。"""
    return {round(float(p["depth"]), 2): p for p in points if "depth" in p}


def _find(idx: dict, depth: float) -> dict | None:
    key = round(depth, 2)
    if key in idx:
        return idx[key]
    for k, v in idx.items():
        if abs(k - depth) <= DEPTH_TOL:
            return v
    return None


def grade(ref: dict, sub: dict) -> dict:
    checks: list[dict] = []
    fatal = None

    ref_points = ref["points"]
    sub_points = sub.get("points")
    if not isinstance(sub_points, list) or not sub_points:
        fatal = "points が無いか空"
        sub_points = []
    sub_idx = _index(sub_points)

    missing = [p["depth"] for p in ref_points if _find(sub_idx, p["depth"]) is None]
    if fatal is None and len(missing) == len(ref_points):
        fatal = "参照解のどの深度とも対応が付かない"
    checks.append(
        {
            "level": "Q0",
            "name": "全ての標準貫入試験点が揃っている",
            "ok": not missing,
            "points": 0.0,
            "max": 0.0,
            "detail": "OK" if not missing else f"欠落 {len(missing)}点: {missing[:5]}",
        }
    )

    # ---- Q1 判定対象土層の選定 ----
    n_pts = len(ref_points)
    per = POINTS["Q1"] / n_pts if n_pts else 0.0
    hit = 0
    wrong: list[str] = []
    for r in ref_points:
        s = _find(sub_idx, r["depth"])
        if s is not None and bool(s.get("is_target")) == bool(r["is_target"]):
            hit += 1
        else:
            got = "－" if s is None else ("対象" if s.get("is_target") else "対象外")
            wrong.append(f"{r['depth']:.2f}m(正={'対象' if r['is_target'] else '対象外'}/答={got})")
    checks.append(
        {
            "level": "Q1",
            "name": "判定対象土層の選定",
            "ok": hit == n_pts,
            "points": per * hit,
            "max": POINTS["Q1"],
            "detail": f"{hit}/{n_pts}点一致" + ("" if not wrong else "  誤り: " + ", ".join(wrong[:6])),
        }
    )

    # ---- Q2〜Q4 対象土層の計算 ----
    targets = [r for r in ref_points if r["is_target"]]
    for level, keys in (("Q2", Q2_KEYS), ("Q3", Q3_KEYS), ("Q4", Q4_KEYS)):
        slots = len(targets) * len(keys)
        per = POINTS[level] / slots if slots else 0.0
        hit = 0
        bad: list[str] = []
        for r in targets:
            s = _find(sub_idx, r["depth"]) or {}
            # 答案が「対象外」と言っている点は、その深度について判定を出していない。
            # 数値が転がっていても判定の結果ではないので加点しない。
            claimed = bool(s.get("is_target"))
            for k in keys:
                if claimed and close(s.get(k), r[k]):
                    hit += 1
                elif not claimed:
                    bad.append(f"{r['depth']:.2f}m/{k}(対象外と回答)")
                else:
                    bad.append(f"{r['depth']:.2f}m/{k}(正={r[k]:.4f}/答={s.get(k)})")
        checks.append(
            {
                "level": level,
                "name": {"Q2": "応力 σv, σv'", "Q3": "補正N値 N1, cFC, Na", "Q4": "RL, cW, R, rd, L, FL"}[level],
                "ok": hit == slots,
                "points": per * hit,
                "max": POINTS[level],
                "detail": f"{hit}/{slots}項目一致" + ("" if not bad else "  誤り: " + ", ".join(bad[:5])),
            }
        )

    # ---- Q5 液状化の判定と PL ----
    liq_max = POINTS["Q5"] * 0.4
    pl_max = POINTS["Q5"] * 0.6
    per = liq_max / len(targets) if targets else 0.0
    hit = 0
    bad = []
    for r in targets:
        s = _find(sub_idx, r["depth"]) or {}
        want = bool(r["fl"] < 1.0)
        if not s.get("is_target"):
            bad.append(f"{r['depth']:.2f}m(対象外と回答)")
            continue
        got = s.get("liquefies")
        if got is None and s.get("fl") is not None:
            try:
                got = float(s["fl"]) < 1.0
            except (TypeError, ValueError):
                got = None
        if bool(got) == want and got is not None:
            hit += 1
        else:
            bad.append(f"{r['depth']:.2f}m(正={want}/答={got})")
    checks.append(
        {
            "level": "Q5",
            "name": "液状化の判定 (FL<1.0)",
            "ok": hit == len(targets),
            "points": per * hit,
            "max": liq_max,
            "detail": f"{hit}/{len(targets)}点一致" + ("" if not bad else "  誤り: " + ", ".join(bad[:5])),
        }
    )
    pl_ok = close(sub.get("pl"), ref["pl"], PL_REL_TOL)
    checks.append(
        {
            "level": "Q5",
            "name": "PL",
            "ok": pl_ok,
            "points": pl_max if pl_ok else 0.0,
            "max": pl_max,
            "detail": f"正={ref['pl']:.3f} / 答={sub.get('pl')}",
        }
    )

    score = sum(c["points"] for c in checks)
    if fatal:
        score = 0.0
    return {
        "file": sub.get("_file", "?"),
        "score": score,
        "max": sum(c["max"] for c in checks),
        "fatal": fatal,
        "checks": checks,
    }


def normalize(doc: dict) -> dict:
    """単孔形も多孔形も {(boring_id, seismic_id): {points, pl}} に畳む。"""
    if "results" in doc:
        return {
            (r.get("boring_id"), r.get("seismic_id")): {"points": r.get("points", []), "pl": r.get("pl")}
            for r in doc["results"]
        }
    return {(doc.get("boring_id"), doc.get("seismic_id")): {"points": doc.get("points", []), "pl": doc.get("pl")}}


def grade_doc(ref_doc: dict, sub_doc: dict) -> dict:
    """ケースごとに採点して合算する。ケースが欠けていればそのケースは0点。"""
    ref_cases = normalize(ref_doc)
    sub_cases = normalize(sub_doc)

    def pick(key):
        if key in sub_cases:
            return sub_cases[key]
        # seismic_id が付いていない答案は boring_id だけで拾う（ケースが1つのときのみ）
        loose = [v for k, v in sub_cases.items() if k[0] == key[0]]
        return loose[0] if len(loose) == 1 else {"points": [], "pl": None}

    per: list[dict] = []
    for key, ref_case in ref_cases.items():
        r = grade(ref_case, pick(key))
        r["case"] = f"{key[0]}/{key[1]}"
        per.append(r)

    merged: dict[str, dict] = {}
    for r in per:
        for c in r["checks"]:
            k = (c["level"], c["name"])
            m = merged.setdefault(k, {"level": c["level"], "name": c["name"], "points": 0.0,
                                      "max": 0.0, "ok": True, "detail": []})
            m["points"] += c["points"]; m["max"] += c["max"]
            m["ok"] = m["ok"] and c["ok"]
            if not c["ok"]:
                m["detail"].append(f"{r['case']}: {c['detail']}")
    checks = [{**v, "detail": " / ".join(v["detail"]) if v["detail"] else "OK"} for v in merged.values()]
    fatal = "; ".join(f"{r['case']}: {r['fatal']}" for r in per if r["fatal"]) or None
    total_max = sum(c["max"] for c in checks)
    score = sum(c["points"] for c in checks)
    # 満点は常に100点に正規化する（ケース数で割る）
    if total_max:
        score = score * 100.0 / total_max
    return {"file": sub_doc.get("_file", "?"), "score": score, "max": 100.0,
            "fatal": fatal, "checks": checks, "cases": per}


def main() -> int:
    task_path, ref_path, *subs = sys.argv[1:]
    _ = json.loads(Path(task_path).read_text(encoding="utf-8"))
    ref = json.loads(Path(ref_path).read_text(encoding="utf-8"))
    out = []
    for s in subs:
        try:
            sub = json.loads(Path(s).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            out.append(
                {"file": s, "score": 0.0, "max": 100.0,
                 "fatal": f"JSONとして読めない: {e}", "checks": []}
            )
            continue
        sub["_file"] = s
        out.append(grade_doc(ref, sub))
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
