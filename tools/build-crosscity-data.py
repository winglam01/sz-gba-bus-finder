#!/usr/bin/env python3
"""Fetch and normalise the GBA cross-city coach dataset.

Source: the community-maintained GBA-BUS dataset (msbecky5354/GBA-BUS),
which collects the 深中 / 深莞 / 深珠 cross-city coach lines that pick up at
Shenzhen metro stations (大劇院, 崗廈北, 寶安地鐵站 …) and drop off across the
Greater Bay Area.  The official port-office tables only cover coaches that
start at a port, so this fills the gap for downtown Shenzhen origins.

Each published row is one direction of one line; the Shenzhen-origin rows are
what a "Shenzhen -> GBA" search needs.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

# Windows consoles default to a legacy code page (cp1252); printing Chinese
# would raise UnicodeEncodeError, so force UTF-8 on the streams.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch import fetch  # noqa: E402

from opencc import OpenCC

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "gba"
DATA = ROOT / "data"
RAW.mkdir(parents=True, exist_ok=True)

SRC = "https://raw.githubusercontent.com/msbecky5354/GBA-BUS/main/public/encrypted-data.json"
CC = OpenCC("t2s")

REGION_MAP = {
    "深圳": ("shenzhen", "深圳"),
    "中山": ("zhongshan", "中山"),
    "珠海": ("zhuhai", "珠海"),
    "廣州": ("guangzhou", "广州"),
    "廣東": ("guangdong", "广东"),
}


def fetch_rows() -> list[dict]:
    local = RAW / "encrypted-data.json"
    text = fetch(SRC, local).strip()
    if text.startswith("["):
        return json.loads(text)
    import base64

    return json.loads(base64.b64decode(text).decode("utf-8"))


def s(text: str | None) -> str:
    """Simplified-Chinese display text (the official port tables use 简体)."""
    if not text:
        return ""
    out = CC.convert(str(text))
    out = out.replace("\u2002", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", out).strip()


def norm_time(t: str | None) -> str | None:
    if not t:
        return None
    t = str(t).strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", t)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24:
        return "00:00"
    if h > 23:
        return None
    return f"{h:02d}:{mi:02d}"


# --- Shenzhen stop lists ------------------------------------------------------
# Some lines publish their Shenzhen boarding stops as a comma separated list
# ("深圳 - 宝安地铁口, 高新园地铁站, 岗厦北地铁站,大剧院地铁口") in one
# direction, while the opposite direction only records the first stop.  The
# lists are matched back onto the opposite direction so that searching any
# boarding stop finds the whole line.
NOISE = (
    "地铁站", "地铁口", "地铁", "公交车站", "公交站", "客运停靠点", "招呼站",
    "出口", "号线", "旁", "口", "站", "車站",
)


def stop_core(text: str) -> str:
    """Reduce a stop description to its comparable place core."""
    s = CC.convert(text or "")
    s = re.sub(r"^深圳[^,，]*[-–—]\s*", "", s).strip()
    for token in NOISE:
        s = s.replace(token, "")
    s = re.sub(r"[A-Za-z0-9\s()（）\-–—·、,，.。:：#＃]", "", s)
    s = s.replace("深圳", "").replace("深圳市", "")
    return s


def split_stops(text: str) -> list[str]:
    """Split a published stop list into individual stops."""
    if not text:
        return []
    s = CC.convert(text).strip()
    s = re.sub(r"^深圳[^,，]*[-–—]\s*", "", s)
    parts = [p.strip(" ,，、") for p in re.split(r"[,，、]", s)]
    return [p for p in parts if len(p) > 1]


def main() -> None:
    rows = fetch_rows()

    # 1. collect every published Shenzhen stop list, keyed by operator
    stop_lists: list[tuple[str, list[str]]] = []
    for r in rows:
        for key in ("pickup_point", "dropoff_point"):
            val = (r.get(key) or "")
            if "," in val or "，" in val:
                stops = split_stops(val)
                if len(stops) > 1:
                    stop_lists.append(((r.get("operator") or "").strip(), stops))

    def match_stop_list(operator: str, pickup: str) -> list[str]:
        """Find the stop list whose first stop matches this pickup."""
        pc = stop_core(pickup)
        if not pc:
            return []
        best: list[str] = []
        for op, stops in stop_lists:
            if op != operator.strip():
                continue
            core = stop_core(stops[0])
            if not core:
                continue
            if core == pc or core in pc or pc in core:
                if len(stops) > len(best):
                    best = stops
        return best

    out = []
    for i, r in enumerate(rows):
        dep_region = (r.get("departure_region") or "").strip()
        arr_region = (r.get("arrival_region") or "").strip()
        operator = s(r.get("operator"))
        pickup = s(r.get("pickup_point"))
        dropoff = s(r.get("dropoff_point"))
        if not pickup or not dropoff:
            continue

        # expand stop lists
        origin_stops: list[str] = []
        dest_stops: list[str] = []
        if "," in pickup or "，" in pickup:
            origin_stops = split_stops(pickup)
            pickup = origin_stops[0]
        if "," in dropoff or "，" in dropoff:
            dest_stops = split_stops(dropoff)
            dropoff = dest_stops[0]
        if not origin_stops and s(dep_region) == "深圳":
            origin_stops = match_stop_list(operator, pickup)
        if not dest_stops and s(arr_region) == "深圳":
            dest_stops = match_stop_list(operator, dropoff)

        ft = norm_time(r.get("FT"))
        lt = norm_time(r.get("LT"))
        segs = []
        if ft and lt:
            segs.append(
                {
                    "days": "all",
                    "from": ft,
                    "to": lt,
                    "headway": None,
                    "headways": [],
                    "irregular": False,
                    "explicit": [],
                }
            )

        price = (r.get("price") or "").strip()
        amount = None
        # prices may carry a suffix such as "19.9起" (from) or a range
        pm = re.search(r"(\d+(?:\.\d+)?)", price)
        if pm:
            amt = float(pm.group(1))
            amount = int(amt) if amt.is_integer() else amt
        cur = (r.get("currency") or "").strip().upper()
        currency = {"RMB": "CNY", "HKD": "HKD", "MOP": "MOP"}.get(cur, "CNY" if cur == "" else cur)

        dep_key, dep_city = REGION_MAP.get(s(dep_region), ("unknown", "其他"))
        arr_key, arr_city = REGION_MAP.get(s(arr_region), ("unknown", "其他"))

        out.append(
            {
                "id": f"gba-{i}",
                "port": "gba_cross_city",
                "port_name": "跨市快线",
                "kind": "city_coach",
                "kind_label": "跨市快線",
                "as_of": "",
                "no": i + 1,
                "operator": operator,
                "wechat": s(r.get("wechat_app")),
                "phone": "",
                "route_raw": f"{pickup} → {dropoff}",
                "origin": pickup,
                "origin_stops": origin_stops,
                "origin_region": dep_key,
                "origin_city": dep_city,
                "origin_area": s(r.get("departure_town")),
                "destination": dropoff,
                "destination_stops": dest_stops,
                "destination_detail": s(r.get("arrival_town")),
                "destination_region": arr_key,
                "destination_city": arr_city,
                "service_raw": s(r.get("schedule")),
                "segments": segs,
                "fare_raw": price,
                "fare": amount,
                "currency": currency,
                "fare_alts": [],
                "fare_note": "",
                "trips": "",
                "remark": s(r.get("booking_remarks")),
                "duration": s(r.get("estimated_duration")),
                "suspended": False,
            }
        )

    (DATA / "gba_routes.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    sz = [r for r in out if r["origin_region"] == "shenzhen"]
    print(f"gba rows: {len(out)}  (Shenzhen-origin: {len(sz)})")
    print(f"rows with an expanded stop list: {sum(1 for r in out if r['origin_stops'] or r['destination_stops'])}")
    print("\n深圳 -> 中山 rows with a 大剧院 stop:")
    for r in sz:
        stops = " ".join(r["origin_stops"])
        if "大剧院" in stops and r["destination_city"] == "中山":
            print(f"   {r['origin'][:30]:32s} + stops {stops[:44]:46s} -> {r['destination'][:24]:26s} | {r['fare']}")
            break
    print("\nShenzhen pickup points:")
    pts: dict[str, int] = {}
    for r in sz:
        pts[r["origin"]] = pts.get(r["origin"], 0) + 1
    for k, v in sorted(pts.items(), key=lambda kv: -kv[1])[:12]:
        print(f"   {v:4d}  {k}")


if __name__ == "__main__":
    sys.exit(main())
