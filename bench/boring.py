"""ボーリング交換用データ(JIS A 0205 / BED*.DTD)と土質試験結果を読む。

要領は「地質・土質調査成果電子納品要領」。実データで確認した範囲だけを実装している。
仕様書からの推測では書かない——推測で埋めた箇所を正解データにするのは、
このインデックスが AI の失敗の型として名指ししているものと同じである。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

_DOCTYPE = re.compile(r"<!DOCTYPE[^>]*>")


def _parse(path: Path) -> ET.Element:
    text = path.read_text(encoding="utf-8")
    # 外部DTDは引かない（ネットワークを踏むし、要素名は素直なので不要）
    return ET.fromstring(_DOCTYPE.sub("", text, count=1))


def _text(node: ET.Element | None, path: str) -> str:
    if node is None:
        return ""
    return (node.findtext(path) or "").strip()


def _num(node: ET.Element | None, path: str) -> float | None:
    raw = _text(node, path)
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass
class SPT:
    """標準貫入試験1点。"""

    top_depth: float  # 開始深度 m
    n_value: int  # 合計打撃回数
    penetration: float  # 合計貫入量 mm

    @property
    def mid_depth(self) -> float:
        """試験区間の中央深度。開始深度から 300mm 貫入する区間の中心。"""
        return self.top_depth + 0.15

    @property
    def is_refusal(self) -> bool:
        """打ち切り（300mm 未満で規定打撃数に達した）か。"""
        return self.penetration < 300.0


@dataclass
class Layer:
    """工学的地質区分/現場土質名の1層。"""

    bottom_depth: float
    name: str
    symbol: str


@dataclass
class WaterLevel:
    date: str
    depth: float  # 孔内水位 m（孔口からの深さ）


@dataclass
class FinesContent:
    """土質試験の細粒分含有率 Fc と粒径。

    Fc は2つの入り方がある。実データで両方確認した。
      (a) その他/項目名 = "細粒分含有率 Fc (%)" に直接
      (b) 粒度要素の粒度組成から導く（シルト分+粘土分、または 100-礫分-砂分）
    (b) しか無い試料があるので、(a) だけ見ていると Fc を取りこぼす。
    """

    top_depth: float
    bottom_depth: float
    fc: float  # %
    source: str = "その他"  # "その他" | "粒度"
    d50: float | None = None  # mm
    d10: float | None = None  # mm

    @property
    def mid_depth(self) -> float:
        return (self.top_depth + self.bottom_depth) / 2


@dataclass
class Boring:
    survey_name: str
    client_name: str
    elevation: float | None  # 孔口標高 m
    total_length: float | None  # 総削孔長 m
    latitude: float | None
    longitude: float | None
    spts: list[SPT]
    layers: list[Layer]
    water_levels: list[WaterLevel]
    fines: list[FinesContent]

    def soil_at(self, depth: float) -> Layer | None:
        """深度が属する層を返す。"""
        for layer in self.layers:
            if depth <= layer.bottom_depth:
                return layer
        return None

    def fines_at(self, depth: float, tolerance: float = 0.3) -> FinesContent | None:
        """深度に対応する土質試験の粒度データ。

        土質試験の試料は標準貫入試験のサンプラーから採るので、
        試験区間と深度はほぼ一致する。tolerance はその許容差。
        """
        for f in self.fines:
            if f.top_depth - tolerance <= depth <= f.bottom_depth + tolerance:
                return f
        return None

    def fc_at(self, depth: float, tolerance: float = 0.3) -> float | None:
        f = self.fines_at(depth, tolerance)
        return None if f is None else f.fc


def _dms(node: ET.Element, prefix: str) -> float | None:
    d = _num(node, f"{prefix}_度")
    m = _num(node, f"{prefix}_分")
    s = _num(node, f"{prefix}_秒")
    if d is None or m is None or s is None:
        return None
    return d + m / 60 + s / 3600


def load(boring_path: Path, soiltest_path: Path | None = None) -> Boring:
    root = _parse(boring_path)

    spts: list[SPT] = []
    for node in root.findall(".//標準貫入試験"):
        top = _num(node, "標準貫入試験_開始深度")
        n = _num(node, "標準貫入試験_合計打撃回数")
        pen = _num(node, "標準貫入試験_合計貫入量")
        if top is None or n is None:
            continue
        spts.append(SPT(top_depth=top, n_value=int(n), penetration=pen or 300.0))

    layers = [
        Layer(
            bottom_depth=_num(node, "工学的地質区分名現場土質名_下端深度") or 0.0,
            name=_text(node, "工学的地質区分名現場土質名_工学的地質区分名現場土質名"),
            symbol=_text(node, "工学的地質区分名現場土質名_工学的地質区分名現場土質名記号"),
        )
        for node in root.findall(".//工学的地質区分名現場土質名")
    ]

    water_levels = []
    for node in root.findall(".//孔内水位"):
        depth = _num(node, "孔内水位_孔内水位")
        if depth is None:
            continue
        water_levels.append(
            WaterLevel(date=_text(node, "孔内水位_測定年月日"), depth=depth)
        )

    coord = root.find(".//経度緯度情報")
    fines: list[FinesContent] = []
    if soiltest_path is not None and soiltest_path.exists():
        st = _parse(soiltest_path)
        for info in st.findall(".//試験情報"):
            sample = info.find("試料情報")
            top = _num(sample, "上端深度")
            bottom = _num(sample, "下端深度")
            if top is None or bottom is None:
                continue

            # (a) その他 の自由記述
            fc = None
            for other in info.findall("その他"):
                name = (other.findtext("項目名") or "").strip()
                if "細粒分含有率" not in name:
                    continue
                try:
                    fc = float((other.findtext("試験値") or "").strip())
                except ValueError:
                    pass

            # (b) 粒度要素。-1 は欠測マーカー。
            grain = info.find("粒度")
            d50 = d10 = None
            if grain is not None:
                def g(tag):
                    v = _num(grain, tag)
                    return None if v is None or v < 0 else v

                d50, d10 = g("D50"), g("D10")
                if fc is None:
                    silt, clay = g("シルト分"), g("粘土分")
                    gravel, sand = g("礫分"), g("砂分")
                    if silt is not None and clay is not None:
                        fc = silt + clay
                    elif gravel is not None and sand is not None:
                        fc = 100.0 - gravel - sand

            if fc is None:
                continue
            fines.append(
                FinesContent(
                    top_depth=top, bottom_depth=bottom, fc=fc,
                    source="その他" if info.findall("その他") and any(
                        "細粒分含有率" in (o.findtext("項目名") or "") for o in info.findall("その他")
                    ) else "粒度",
                    d50=d50, d10=d10,
                )
            )

    return Boring(
        survey_name=_text(root, ".//調査名"),
        client_name=_text(root, ".//発注機関_発注機関名称") or _text(root, ".//発注機関名称"),
        elevation=_num(root, ".//孔口標高"),
        total_length=_num(root, ".//総削孔長"),
        latitude=_dms(coord, "緯度") if coord is not None else None,
        longitude=_dms(coord, "経度") if coord is not None else None,
        spts=spts,
        layers=layers,
        water_levels=water_levels,
        fines=fines,
    )
