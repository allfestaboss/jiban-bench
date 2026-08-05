"""KuniJiban（国土地盤情報検索サイト）からボーリング交換用データを取得する。

エンドポイントは公開ビューア(https://www.kunijiban.pwri.go.jp/viewer/)が使っている
ものをそのまま使う。ビューアのJSから確定させた:

    viewer/server/search.php ? bbox=N,W,S,E & soiltest_result=0|1
    viewer/refer/ ? data=boring|soiltest & type=xml & id=<id>

利用規約(https://www.kunijiban.pwri.go.jp/jp/terms.html)第3条で
「非独占的に閲覧、複製、頒布、貸与及び販売することを許諾」。
第4条2項により出典表示が必須。スクレイピングの禁止規定は無いが、
公的サイトなので REQUEST_INTERVAL 秒の間隔を空けて低頻度で叩く。
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

BASE = "https://www.kunijiban.pwri.go.jp/viewer"
UA = "jiban-bench/0.1 (research benchmark; contact: boss@allfesta.com)"
REQUEST_INTERVAL = 1.5  # 秒。公的サイトなので余裕を持たせる

CORPUS = Path(__file__).resolve().parent.parent / "corpus" / "kunijiban"

_last_request = 0.0


def _get(url: str) -> bytes:
    """間隔を空けて GET する。"""
    global _last_request
    wait = REQUEST_INTERVAL - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Referer": f"{BASE}/",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        body = res.read()
    _last_request = time.monotonic()
    return body


@dataclass
class Hit:
    """検索結果1件。"""

    id: int
    code: str
    latitude: float
    longitude: float
    survey_name: str
    client_name: str
    has_boring_xml: bool
    has_soiltest_xml: bool

    @classmethod
    def from_row(cls, row: dict) -> "Hit":
        return cls(
            id=int(row["id"]),
            code=row.get("code", ""),
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            survey_name=row.get("survey_name", ""),
            client_name=row.get("client_name", ""),
            has_boring_xml=bool(row.get("boring_xml_url")),
            has_soiltest_xml=bool(row.get("soiltest_xml_url")),
        )


def search(
    north: float,
    west: float,
    south: float,
    east: float,
    *,
    require_soiltest: bool = True,
    max_pages: int = 10,
) -> list[Hit]:
    """緯度経度の矩形で検索する。bbox の順序は N,W,S,E（ビューアの実装に合わせる）。"""
    hits: list[Hit] = []
    page = 1
    while page <= max_pages:
        params = {
            "bbox": f"{north},{west},{south},{east}",
            "soiltest_result": 1 if require_soiltest else 0,
            "page": page,
        }
        url = f"{BASE}/server/search.php?" + urllib.parse.urlencode(params)
        payload = json.loads(_get(url))
        if not payload["header"].get("success"):
            break
        rows = payload["data"]["values"]
        if not rows:
            break
        hits.extend(Hit.from_row(r) for r in rows)
        meta = payload["data"].get("meta") or {}
        if page >= int(meta.get("pages", 1)):
            break
        page += 1
    return hits


def fetch_xml(boring_id: int, kind: str) -> str:
    """kind は 'boring' か 'soiltest'。Shift_JIS を UTF-8 の str にして返す。"""
    assert kind in ("boring", "soiltest"), kind
    url = f"{BASE}/refer/?" + urllib.parse.urlencode(
        {"data": kind, "type": "xml", "id": boring_id}
    )
    return _get(url).decode("shift_jis", errors="replace")


def cache(boring_id: int, kind: str) -> Path:
    """取得済みならローカルを返す。無ければ取ってから返す。"""
    CORPUS.mkdir(parents=True, exist_ok=True)
    path = CORPUS / f"{boring_id}_{kind}.xml"
    if not path.exists():
        path.write_text(fetch_xml(boring_id, kind), encoding="utf-8")
    return path
