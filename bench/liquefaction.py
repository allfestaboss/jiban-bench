"""道路橋示方書・同解説 V 耐震設計編（平成29年11月）による液状化判定。

式は全て一次資料から確定させた。出典は docs/SOURCES.md。
特に補正係数 c1(=cFC) と繰返し三軸強度比 RL は平成24年版から平成29年版で
変わっており、旧版の c1・c2 を使うと参照解が静かに間違う。

    土木研究所資料 第4352号「細粒分を含む砂の液状化強度の評価法に関する再検討」
    式(3.6) (3.7) (3.8) —— 示方書H29改訂の技術的根拠

このモジュールが自分で決めている値は無い。γt・地下水位・khgL は
ボーリングデータから導けないので、すべて呼び出し側が与件として渡す。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .boring import Boring, SPT

GAMMA_W = 9.8  # 水の単位体積重量 kN/m3

# 液状化判定を行う深度の上限（示方書：地表面から20m以内）
MAX_DEPTH = 20.0
# 地下水位の上限（示方書：地表面から10m以内）
MAX_WATER_TABLE = 10.0
# 細粒分含有率の上限（示方書：FC 35%以下、超える場合は Ip 15以下）
MAX_FC = 35.0
# 判定対象土層の条件3（示方書：D50 10mm以下 かつ D10 1mm以下）
MAX_D50 = 10.0
MAX_D10 = 1.0


@dataclass
class Seismic:
    """地震動の与件。khg は khgL = CZ・khgL0 を計算済みの値で渡す。"""

    kind: str  # "L1" | "L2-I" | "L2-II"
    khg: float

    def cw(self, rl: float) -> float:
        """地震動特性による補正係数 cW。"""
        if self.kind in ("L1", "L2-I"):
            return 1.0
        if self.kind == "L2-II":
            if rl <= 0.1:
                return 1.0
            if rl <= 0.4:
                return 3.3 * rl + 0.67
            return 2.0
        raise ValueError(f"unknown seismic kind: {self.kind}")


@dataclass
class Profile:
    """土質の与件。ボーリングデータから導けないものだけを持つ。"""

    water_table: float  # 地下水位 GL-m
    unit_weights: list[tuple[float, float]]  # [(層下端深度 m, γt kN/m3), ...]
    rock_symbols: tuple[str, ...] = ("Ss", "Ms", "Cs", "Gr", "Tf")

    def gamma(self, depth: float) -> float:
        for bottom, g in self.unit_weights:
            if depth <= bottom:
                return g
        return self.unit_weights[-1][1]

    def sigma_v(self, depth: float) -> float:
        """全上載圧 σv (kN/m2)。層境界で区切って積み上げる。"""
        total = 0.0
        prev = 0.0
        for bottom, g in self.unit_weights:
            top = prev
            bot = min(bottom, depth)
            if bot > top:
                total += g * (bot - top)
            prev = bottom
            if bottom >= depth:
                return total
        total += self.unit_weights[-1][1] * (depth - prev)
        return total

    def sigma_v_eff(self, depth: float) -> float:
        """有効上載圧 σv' (kN/m2)。"""
        u = GAMMA_W * max(0.0, depth - self.water_table)
        return self.sigma_v(depth) - u


def c_fc(fc: float) -> float:
    """細粒分含有率による補正係数 c1（示方書H29の cFC）。PWRI 4352 式(3.8)。"""
    if fc < 10.0:
        return 1.0
    if fc < 40.0:
        return (fc + 20.0) / 30.0
    return (fc - 16.0) / 12.0


def n1(n: float, sigma_v_eff: float) -> float:
    """有効上載圧100kN/m2相当に換算したN値。N1 = 170N/(σv'+70)。"""
    return 170.0 * n / (sigma_v_eff + 70.0)


def na(n1_value: float, fc: float) -> float:
    """粒度の影響を考慮した補正N値。PWRI 4352 式(3.7)。

    Na + 2.47 = c1・(N1 + 2.47)
    """
    return c_fc(fc) * (n1_value + 2.47) - 2.47


def rl(na_value: float) -> float:
    """繰返し三軸強度比 RL。PWRI 4352 式(3.6)。

    Na < 14 の枝は平成29年版で変わっている（平成24年版は 0.0882*sqrt(Na/1.7)）。
    """
    if na_value < 14.0:
        return 0.0882 * math.sqrt(max(0.0, 0.85 * na_value + 2.1) / 1.7)
    return 0.0882 * math.sqrt(na_value / 1.7) + 1.6e-6 * (na_value - 14.0) ** 4.5


def rd(depth: float) -> float:
    """地震時せん断応力比の深さ方向の低減係数。rd = 1.0 - 0.015x。"""
    return 1.0 - 0.015 * depth


@dataclass
class PointResult:
    """1つの標準貫入試験点についての判定結果。"""

    depth: float
    n_value: int
    is_target: bool
    reason: str = ""
    fc: float | None = None
    sigma_v: float | None = None
    sigma_v_eff: float | None = None
    n1: float | None = None
    c_fc: float | None = None
    na: float | None = None
    rl: float | None = None
    cw: float | None = None
    r: float | None = None
    rd: float | None = None
    l: float | None = None
    fl: float | None = None

    @property
    def liquefies(self) -> bool | None:
        if self.fl is None:
            return None
        return self.fl < 1.0


@dataclass
class Result:
    points: list[PointResult]
    pl: float
    sublayers: list[tuple[float, float, float]] = field(default_factory=list)
    pl_depth_limit: float = MAX_DEPTH
    pl_is_partial: bool = False

    @property
    def targets(self) -> list[PointResult]:
        return [p for p in self.points if p.is_target]


def _screen(
    spt: SPT, boring: Boring, profile: Profile, fc: float | None
) -> tuple[bool, str]:
    """判定対象土層の3条件。示方書 V。"""
    depth = spt.mid_depth
    grain = boring.fines_at(depth)
    if profile.water_table > MAX_WATER_TABLE:
        return False, f"地下水位 {profile.water_table}m が地表面から10mを超える"
    if depth > MAX_DEPTH:
        return False, f"深度 {depth:.2f}m が20mを超える"
    if depth < profile.water_table:
        return False, f"地下水位 {profile.water_table}m より浅く不飽和"
    layer = boring.soil_at(depth)
    if layer is not None and layer.symbol in profile.rock_symbols:
        return False, f"岩盤（{layer.name}）"
    if fc is None:
        return False, "細粒分含有率の試験値が無い"
    if fc > MAX_FC:
        # Ip があれば Ip<=15 で救済されるが、この要領のデータには Ip が無い
        return False, f"FC={fc}% が35%を超える（Ip未取得のため対象外）"
    # 条件3。粒度試験がある試料だけ検査できる。無い場合は満たすものとして通す。
    if grain is not None:
        if grain.d50 is not None and grain.d50 > MAX_D50:
            return False, f"D50={grain.d50}mm が10mmを超える"
        if grain.d10 is not None and grain.d10 > MAX_D10:
            return False, f"D10={grain.d10}mm が1mmを超える"
    return True, ""


def evaluate(boring: Boring, profile: Profile, seismic: Seismic) -> Result:
    """全ての標準貫入試験点について FL を求め、PL を積分する。"""
    points: list[PointResult] = []
    for spt in boring.spts:
        depth = spt.mid_depth
        fc = boring.fc_at(depth)
        ok, reason = _screen(spt, boring, profile, fc)
        if not ok:
            points.append(
                PointResult(
                    depth=depth, n_value=spt.n_value, is_target=False, reason=reason, fc=fc
                )
            )
            continue

        sv = profile.sigma_v(depth)
        sve = profile.sigma_v_eff(depth)
        _n1 = n1(spt.n_value, sve)
        _c = c_fc(fc)
        _na = na(_n1, fc)
        _rl = rl(_na)
        _cw = seismic.cw(_rl)
        _r = _cw * _rl
        _rd = rd(depth)
        _l = _rd * seismic.khg * sv / sve
        points.append(
            PointResult(
                depth=depth,
                n_value=spt.n_value,
                is_target=True,
                fc=fc,
                sigma_v=sv,
                sigma_v_eff=sve,
                n1=_n1,
                c_fc=_c,
                na=_na,
                rl=_rl,
                cw=_cw,
                r=_r,
                rd=_rd,
                l=_l,
                fl=_r / _l,
            )
        )

    # PL の積分はボーリングの届いている深さまで。孔底より下はデータが無いので
    # 外挿しない。孔長が20mに満たない孔の PL は部分値になる。
    limit = MAX_DEPTH
    partial = False
    if boring.total_length is not None and boring.total_length < MAX_DEPTH:
        limit = boring.total_length
        partial = True
    sublayers = _sublayers(points, limit)
    return Result(points=points, pl=_pl(sublayers), sublayers=sublayers,
                  pl_depth_limit=limit, pl_is_partial=partial)


def _sublayers(points: list[PointResult], limit: float = MAX_DEPTH) -> list[tuple[float, float, float]]:
    """FL を深さ方向に持つ小層に割り付ける。境界は隣り合う試験深度の中点。

    limit より深い区間は切り捨てる。孔底より下を外挿すると、
    ボーリングしていない深さから PL が出てしまう。
    戻り値は (上端, 下端, FL) の並び。FL>=1 は 1 に丸める（PL の定義）。
    """
    if not points:
        return []
    depths = [p.depth for p in points]
    out: list[tuple[float, float, float]] = []
    for i, p in enumerate(points):
        top = 0.0 if i == 0 else (depths[i - 1] + depths[i]) / 2
        bottom = limit if i == len(points) - 1 else (depths[i] + depths[i + 1]) / 2
        top = max(0.0, min(top, limit))
        bottom = max(0.0, min(bottom, limit))
        if bottom <= top:
            continue
        fl = 1.0 if (p.fl is None or p.fl >= 1.0) else p.fl
        out.append((top, bottom, fl))
    return out


def _pl(sublayers: list[tuple[float, float, float]]) -> float:
    """PL = ∫[0,20] (1 - FL)(10 - 0.5x) dx。岩崎ら(1980)、示方書が採用。

    FL は小層内で一定なので解析的に積める。
        ∫(1-FL)(10-0.5x)dx = (1-FL)[10x - 0.25x^2]
    """
    total = 0.0
    for top, bottom, fl in sublayers:
        w = (10 * bottom - 0.25 * bottom**2) - (10 * top - 0.25 * top**2)
        total += (1.0 - fl) * w
    return total
