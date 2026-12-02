"""Offline Taiwan Railway station lookup backed by APK station assets."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files


@dataclass(frozen=True)
class Station:
    """Represents a Taiwan Railway station entry."""

    code: str
    name_zh: str
    name_en: str
    city_zh: str
    city_en: str
    level: str
    bike: bool
    limited: bool


def normalize_station_text(text: str) -> str:
    """Normalize Taiwanese station name variants (台/臺, trailing 站, casing)."""
    cleaned = text.strip().replace("台", "臺")
    if cleaned.endswith("站") and len(cleaned) > 1:
        cleaned = cleaned[:-1]
    return cleaned.casefold()


@lru_cache(maxsize=1)
def load_stations() -> tuple[Station, ...]:
    """Load the bundled 240 Taiwan Railway stations from stations.json."""
    raw = files("tra_query").joinpath("stations.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    return tuple(Station(**item) for item in data)


def resolve_station(query: str) -> Station:
    """Resolve a station code (e.g. '1000') or name ('台北'/'Taipei') to a Station."""
    q = query.strip()
    if not q:
        raise ValueError("車站名稱或代碼不可為空")

    stations = load_stations()
    for st in stations:
        if st.code == q:
            return st

    nq = normalize_station_text(q)
    exact = [
        st
        for st in stations
        if normalize_station_text(st.name_zh) == nq
        or st.name_en.casefold() == nq
    ]
    if len(exact) == 1:
        return exact[0]

    partial = [
        st
        for st in stations
        if nq in normalize_station_text(st.name_zh)
        or nq in st.name_en.casefold()
    ]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        candidates = ", ".join(f"{s.name_zh}({s.code})" for s in partial[:6])
        raise ValueError(f"車站查詢 '{query}' 符合多個結果: {candidates}")

    raise ValueError(f"找不到車站: '{query}'")


def search_stations(keyword: str = "") -> list[Station]:
    """Return all stations matching keyword (code, Chinese/English name, or city)."""
    stations = load_stations()
    if not keyword.strip():
        return list(stations)

    nk = normalize_station_text(keyword)
    matches = [
        st
        for st in stations
        if keyword.strip() in st.code
        or nk in normalize_station_text(st.name_zh)
        or nk in st.name_en.casefold()
        or nk in normalize_station_text(st.city_zh)
        or nk in st.city_en.casefold()
    ]
    matches.sort(
        key=lambda st: (
            0 if (st.code == keyword.strip() or normalize_station_text(st.name_zh) == nk or st.name_en.casefold() == nk) else 1,
            st.code,
        )
    )
    return matches
