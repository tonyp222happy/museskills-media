#!/usr/bin/env python3
"""Random lunch draw from Hong Kong FEHD licensed restaurants.

Method, same as the 搖lunch筒 bot (restaurant_recommender.py):
1. Geocode the address with OpenStreetMap Nominatim.
2. Query the FEHD licensed-food-premises layer through the CSDI WFS API.
3. Keep current licences within 960 m, draw up to 5, preferring within 800 m.
4. Print JSON. Never invent a restaurant: on any fetch failure, exit non-zero
   with a plain error message.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
FEHD_WFS_URL = (
    "https://portal.csdi.gov.hk/server/services/common/"
    "fehd_rcd_1630036390312_58893/MapServer/WFSServer"
)
FEHD_WFS_TYPE_NAME = "csdi:FEHD_RL"
FOODPANDA_SEARCH_URL = (
    "https://www.foodpanda.hk/zh/restaurants-near-me/hong-kong?search="
)
USER_AGENT = "muse-lunch-draw/1.0"
PRIMARY_RADIUS_M = 800
FALLBACK_RADIUS_M = 960
WALKING_M_PER_MINUTE = 80
TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}


class LunchDrawError(Exception):
    """A plain, user-facing failure. Never a fabricated restaurant."""


def _fetch_json(url, *, params=None, timeout=25, retries=1):
    if params:
        url = f"{url}?{urlencode(params)}"
    for attempt in range(max(0, retries) + 1):
        request = Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code not in TRANSIENT_CODES or attempt >= retries:
                raise LunchDrawError("公開地點資料暫時無法取得，請稍後再試。") from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            if attempt >= retries:
                raise LunchDrawError("公開地點資料暫時無法取得，請稍後再試。") from exc
        time.sleep(0.8 * (attempt + 1))
    raise LunchDrawError("公開地點資料暫時無法取得，請稍後再試。")


def _address_variants(address):
    """Equivalent Nominatim queries, from least to most normalized.

    Hong Kong addresses commonly put ``號`` after a house number, and
    Nominatim token matching can miss an otherwise searchable OSM feature
    when that suffix is included, so the house number is dropped and the
    spaces are removed as extra variants. Bare estate names can also
    collide with same-named places elsewhere, for example 黃埔花園 in
    Singapore, so a ", 香港" variant is tried as well. The bot this skill
    mirrors does not add the ", 香港" variant, and fails on such names.
    """
    cleaned = re.sub(r"\s+", " ", address or "").strip()
    bases = []

    def _add(value):
        value = (value or "").strip()
        if value and value not in bases:
            bases.append(value)

    _add(cleaned)
    _add(re.sub(r"\s+", "", cleaned))
    _add(re.sub(r"\s*\d+\s*號\s*$", "", cleaned))
    _add(re.sub(r"號.*$", "", cleaned))
    for base in list(bases):
        _add(f"{base}, 香港")
    return bases


_ROAD_SUFFIXES = ("道", "路", "街", "巷", "里", "坊", "徑", "臺")


def _expected_road_fragments(address):
    """Short road-name fragments a geocode result must contain.

    For an input like 中環德輔道中 100 號, the district and the road are
    concatenated, so the full run never appears in the result's display
    name. Instead, take the 2-4 character fragments ending at each road
    suffix (輔道 / 德輔道 / 環德輔道) and require at least one of them.
    """
    fragments = []
    for run in re.findall(r"[\u4e00-\u9fff]+", address or ""):
        for match in re.finditer(f"[{''.join(_ROAD_SUFFIXES)}]", run):
            pos = match.start()
            for length in (2, 3, 4):
                start = max(0, pos - length + 1)
                fragments.append(run[start : pos + 1])
    return fragments


def _geocode_matches(address, display_name):
    """Sanity check: the result must be the street or place asked for.

    Nominatim can return a same-district, wrong-street feature, for
    example 100 Queen's Road Central for 中環德輔道中 100 號. A result
    that fails this check is skipped, not used. Non-Chinese input has
    nothing to check against, so it passes.
    """
    if not re.search(r"[\u4e00-\u9fff]", address or ""):
        return True
    folded = display_name.casefold()
    fragments = _expected_road_fragments(address)
    if fragments:
        return any(fragment in folded for fragment in fragments)
    runs = re.findall(r"[\u4e00-\u9fff]+", address or "")
    place = re.sub(r"站$", "", runs[0]) if runs else ""
    return bool(place) and place in folded


def geocode_address(address):
    if len(re.sub(r"\s+", " ", address or "").strip()) < 2:
        raise LunchDrawError("請提供較完整的香港地址。")
    for query in _address_variants(address):
        params = {
            "q": query,
            "format": "jsonv2",
            "limit": "1",
            "countrycodes": "hk",
            "accept-language": "zh-Hant,en",
        }
        payload = _fetch_json(NOMINATIM_URL, params=params)
        if not isinstance(payload, list) or not payload:
            # Nominatim sometimes labels Hong Kong results as CN, not HK.
            params = {k: v for k, v in params.items() if k != "countrycodes"}
            payload = _fetch_json(NOMINATIM_URL, params=params)
        time.sleep(1)  # Nominatim usage policy: at most one request per second.
        if not isinstance(payload, list) or not payload:
            continue
        item = payload[0]
        display_name = " ".join(str(item.get("display_name") or address).split())
        if not any(m in display_name.casefold() for m in ("香港", "hong kong")):
            continue  # Same-named place outside Hong Kong, try the next variant.
        if not _geocode_matches(address, display_name):
            continue  # Wrong street or place in the right district, try the next variant.
        try:
            return {
                "latitude": float(item["lat"]),
                "longitude": float(item["lon"]),
                "display_name": display_name,
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise LunchDrawError("地址定位結果不完整，請換一個更具體的地址。") from exc
    raise LunchDrawError(f"搵唔到「{address}」的位置，請提供大廈、街道或地區名稱。")


def _fehd_query_params(point):
    lat_delta = FALLBACK_RADIUS_M / 111_320
    lon_delta = FALLBACK_RADIUS_M / (
        111_320 * max(math.cos(math.radians(point["latitude"])), 0.1)
    )
    return {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": FEHD_WFS_TYPE_NAME,
        "outputFormat": "GeoJSON",
        "srsName": "EPSG:4326",
        # CSDI EPSG:4326 WFS uses latitude-first axis order.
        "bbox": (
            f"{point['latitude'] - lat_delta},"
            f"{point['longitude'] - lon_delta},"
            f"{point['latitude'] + lat_delta},"
            f"{point['longitude'] + lon_delta}"
        ),
        "count": "10000",
        "resultType": "results",
        "startIndex": "0",
    }


def _clean(value):
    return " ".join(str(value).split()) if value is not None else ""


def _attr_text(attributes, *fields):
    for field in fields:
        text = _clean(attributes.get(field))
        if text:
            return text
    return ""


def _distance_meters(a_lat, a_lon, b_lat, b_lon):
    radius = 6_371_000
    lat1, lat2 = math.radians(a_lat), math.radians(b_lat)
    d_lat = math.radians(b_lat - a_lat)
    d_lon = math.radians(b_lon - a_lon)
    haversine = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(haversine))


def search_nearby(point):
    payload = _fetch_json(FEHD_WFS_URL, params=_fehd_query_params(point), retries=1)
    if not isinstance(payload, dict) or payload.get("error"):
        raise LunchDrawError("FEHD 官方餐飲資料暫時無法取得，請稍後再試。")
    features = payload.get("features", [])
    if not isinstance(features, list):
        raise LunchDrawError("FEHD 官方餐飲資料格式不完整，請稍後再試。")

    candidates = []
    seen = set()
    for feature in features:
        if not isinstance(feature, dict):
            continue
        attributes = feature.get("properties") or feature.get("attributes") or {}
        if not isinstance(attributes, dict):
            continue
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        try:
            if isinstance(coordinates, (list, tuple)) and len(coordinates) >= 2:
                longitude = float(coordinates[0])
                latitude = float(coordinates[1])
            else:
                latitude = float(geometry["y"])
                longitude = float(geometry["x"])
        except (KeyError, TypeError, ValueError):
            try:
                latitude = float(attributes["LATITUDE"])
                longitude = float(attributes["LONGITUDE"])
            except (KeyError, TypeError, ValueError):
                continue
        name_tc = _attr_text(attributes, "NSEARCH03_TC")
        name_en = _attr_text(attributes, "NSEARCH03_EN")
        if name_tc and name_en and name_tc.casefold() != name_en.casefold():
            name = f"{name_tc} / {name_en}"
        else:
            name = name_tc or name_en
        if len(name) < 2:
            continue
        expiry = _attr_text(attributes, "NSEARCH05_TC", "NSEARCH05_EN", "EXPDATE")
        try:
            if expiry and date.fromisoformat(expiry) < date.today():
                continue
        except ValueError:
            pass  # Keep the record when FEHD changes the display format.
        distance = _distance_meters(
            point["latitude"], point["longitude"], latitude, longitude
        )
        if distance > FALLBACK_RADIUS_M:
            continue
        key = (name.casefold(), round(latitude, 5), round(longitude, 5))
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            {
                "name": name,
                "latitude": latitude,
                "longitude": longitude,
                "distance_m": round(distance),
                "walk_minutes": max(1, int(round(distance / WALKING_M_PER_MINUTE))),
                "licence_type": _attr_text(attributes, "NAME_TC", "NAME_EN")
                or "licensed food premises",
            }
        )
    candidates.sort(key=lambda item: (item["distance_m"], item["name"].casefold()))
    return candidates


def draw(candidates, *, limit, exclude_names):
    excluded = {name.strip().casefold() for name in exclude_names if name.strip()}
    pool = [c for c in candidates if c["name"].casefold() not in excluded]
    primary = [c for c in pool if c["distance_m"] <= PRIMARY_RADIUS_M]
    fallback = [c for c in pool if PRIMARY_RADIUS_M < c["distance_m"] <= FALLBACK_RADIUS_M]
    selected = random.sample(primary, min(limit, len(primary)))
    remaining = limit - len(selected)
    if remaining > 0:
        selected.extend(random.sample(fallback, min(remaining, len(fallback))))
    random.shuffle(selected)
    for item in selected:
        item["foodpanda_url"] = FOODPANDA_SEARCH_URL + quote(item["name"])
    return selected


def main(argv=None):
    parser = argparse.ArgumentParser(description="Draw random licensed restaurants near a Hong Kong address.")
    parser.add_argument("address", help="Hong Kong address, building or street, for example 黃埔花園")
    parser.add_argument("--limit", type=int, default=5, help="How many picks to draw (default 5)")
    parser.add_argument("--exclude", default="", help="Comma-separated restaurant names to leave out")
    args = parser.parse_args(argv)
    try:
        point = geocode_address(args.address)
        candidates = search_nearby(point)
        exclude_names = [name for name in args.exclude.split(",")] if args.exclude else []
        result = {
            "address": point["display_name"],
            "latitude": point["latitude"],
            "longitude": point["longitude"],
            "candidates_within_960m": len(candidates),
            "drawn": draw(candidates, limit=max(1, args.limit), exclude_names=exclude_names),
        }
    except LunchDrawError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
