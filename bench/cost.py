"""腕のコストを扱う。

点数と並べてトークン数と所要時間を出す。T002 で分かったとおり、
決定論的な計算課題では腕が揃って満点になることがあり、
そのとき点数はもう軸を映していない。実務に効く差は単価のほうに出る。

測定値は attempts/<TASK>/cost.json に置く。形は:

    {
      "_env":  {"model": "claude-opus-5", "sampling": "default",
                "harness": "Agent subagent (model inherited)",
                "run_date": "2026-08-09", "source": "recorded"},
      "_meta": {"round": 2, "note": "..."},
      "armA": {"tokens": 205973, "duration_ms": 882162, "tool_uses": 16}
    }

この数字は腕を走らせた側が記録する。ベンチが自分で測れるものではないので、
無ければ表では "-" になるだけで、採点は通る。

**`_env` は後から復元できない。** 最初の3ラウンドはこれを書かずに走らせたため、
どのモデルで測ったのかがリポジトリのどこにも残らなかった。106回ぶんは
セッション記録から事後復元できたが、それより古い回は特定できていない。
トークン数や所要時間は測って `_env` を測らないのは、単位を書かずに数値を出すのと同じである。

`require_env()` は `_env` が無ければ例外を投げる。コストを表に出す経路は
これを通すこと。数字だけ出せてしまう作りにしない。
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Cost:
    tokens: int | None = None
    duration_ms: int | None = None
    tool_uses: int | None = None

    @property
    def seconds(self) -> float | None:
        return None if self.duration_ms is None else self.duration_ms / 1000

    def per_unit(self, units: int) -> float | None:
        """仕事量1単位あたりのトークン。units は判定対象点の数。"""
        if self.tokens is None or not units:
            return None
        return self.tokens / units


def load(task_id: str) -> dict[str, Cost]:
    path = ROOT / "attempts" / task_id / "cost.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        k: Cost(**{f: v.get(f) for f in ("tokens", "duration_ms", "tool_uses")})
        for k, v in raw.items()
        if not k.startswith("_")
    }


def meta(task_id: str) -> dict:
    path = ROOT / "attempts" / task_id / "cost.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("_meta", {})


# _env に必ず入っていてほしい項目。source は recorded / reconstructed のどちらか。
ENV_FIELDS = ("model", "sampling", "harness", "run_date", "source")


def env(task_id: str) -> dict:
    path = ROOT / "attempts" / task_id / "cost.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("_env", {})


def require_env(task_id: str) -> dict:
    """コストを報告してよいかを判定する。

    測定環境が書かれていないコストは、単位の無い数値と同じで比較に使えない。
    足りない項目を並べて落とす。黙って "-" にはしない —— 欠測と未記録は別物で、
    後者は測り直せば直るのに、表の上では見分けがつかなくなる。
    """
    e = env(task_id)
    if not e:
        raise ValueError(
            f"{task_id}: cost.json に _env が無い。どのモデルで測ったか記録されていない。\n"
            f"  必要な項目: {', '.join(ENV_FIELDS)}\n"
            f"  事後に思い出して書くなら source を 'reconstructed' にすること。"
        )
    missing = [f for f in ENV_FIELDS if not e.get(f)]
    if missing:
        raise ValueError(f"{task_id}: _env に不足がある: {', '.join(missing)}")
    if e["source"] not in ("recorded", "reconstructed"):
        raise ValueError(
            f"{task_id}: _env.source は recorded か reconstructed。"
            f"実際の値: {e['source']!r}"
        )
    return e


def workload(task_id: str) -> dict[str, int]:
    """課題の仕事量。参照解から数える。"""
    ref_path = ROOT / "reference" / f"{task_id}.json"
    if not ref_path.exists():
        return {"cases": 0, "spt": 0, "targets": 0}
    ref = json.loads(ref_path.read_text(encoding="utf-8"))
    s = ref.get("summary", {})
    return {
        "cases": s.get("n_case", len(ref.get("results", []))),
        "spt": s.get("n_spt", 0),
        "targets": s.get("n_target", 0),
    }


def fmt_seconds(sec: float | None) -> str:
    if sec is None:
        return "-"
    m, s = divmod(int(round(sec)), 60)
    return f"{m}分{s:02d}秒" if m else f"{s}秒"


def fmt_tokens(tok: int | None) -> str:
    if tok is None:
        return "-"
    if tok >= 10000:
        return f"{tok / 1000:.0f}k"
    return f"{tok / 1000:.1f}k"


def width(s: str) -> int:
    """端末上の表示幅。全角は2で数える。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def ljust(s: str, w: int) -> str:
    return s + " " * max(0, w - width(s))


def rjust(s: str, w: int) -> str:
    return " " * max(0, w - width(s)) + s
