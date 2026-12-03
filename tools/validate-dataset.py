"""Validate the generated site dataset and print samples for manual review."""
import json
import pathlib
import re
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

data = json.loads((ROOT / "data" / "bus.json").read_text(encoding="utf-8"))
routes = data["routes"]
places = data["places"]

print("=" * 70)
print("counts:", data["meta"]["counts"])
print("sources:")
for s in data["meta"]["sources"]:
    print(f"   {s['name']:10s} as-of {s['asOf']}  {s['url']}")

# --- integrity checks -------------------------------------------------------
problems = []
for r in routes:
    if not r["destination"]:
        problems.append(f"no destination: {r['id']}")
    if r["region"] == "unknown":
        problems.append(f"unclassified destination: {r['destination']!r}")
    if r["fare"] is None and r["fareRaw"] not in ("", "/"):
        problems.append(f"no fare parsed: {r['routeRaw']} raw={r['fareRaw']!r}")
    if not r["segments"] and not r["serviceRaw"]:
        problems.append(f"no schedule at all: {r['routeRaw']}")

print("\n" + "=" * 70)
print(f"integrity problems: {len(problems)}")
for p in problems[:25]:
    print("   -", p)

# --- duplicate ids ----------------------------------------------------------
ids = Counter(r["id"] for r in routes)
dupes = {k: v for k, v in ids.items() if v > 1}
print(f"\nduplicate ids: {len(dupes)} {list(dupes)[:8]}")

# --- pinyin spot checks -----------------------------------------------------
print("\n" + "=" * 70)
print("pinyin / initial spot checks:")
for name in ["深圳湾", "蓮塘口岸", "佛山", "尖沙咀", "澳门", "珠海拱北", "皇岗", "蓮塘口岸"]:
    p = places.get(name)
    if p:
        print(f"   {name:12s} py={p['py']:28s} init={p['init']:12s} -> {p['region']}/{p['city']}")
    else:
        print(f"   {name:12s} (not in index)")

# --- segment parsing samples ------------------------------------------------
print("\n" + "=" * 70)
print("segment samples:")
picks = [r for r in routes if r["port"] == "huanggang"][:5]
picks += [r for r in routes if "间隔30" in r["serviceRaw"]][:2]
picks += [r for r in routes if r["kind"] == "coach"][:2]
for r in picks:
    print(f"   {r['routeRaw'][:40]:42s} raw={r['serviceRaw'][:36]!r}")
    for s in r["segments"]:
        print(f"       days={s['days']:8s} {s['from']}-{s['to']} hw={s['headway']} seq={s['headways']} irr={s['irregular']} exp={s['explicit']}")

# --- fare samples -----------------------------------------------------------
print("\n" + "=" * 70)
print("fare samples (dual currency / octo / cash):")
shown = 0
for r in routes:
    if r["fareAlts"] or ("HK$" in r["fareRaw"] or "八达通" in r["fareRaw"]):
        print(f"   {r['routeRaw'][:34]:36s} raw={r['fareRaw'][:34]!r} -> {r['fare']} {r['currency']} alts={r['fareAlts']}")
        shown += 1
        if shown >= 8:
            break

# --- day-rule coverage ------------------------------------------------------
print("\n" + "=" * 70)
daycount = Counter()
for r in routes:
    for s in r["segments"]:
        daycount[s["days"]] += 1
print("segment day rules:", dict(daycount))

print("\n" + "=" * 70)
print("routes per port:", Counter(r["portName"] for r in routes))
print("routes per kind:", Counter(r["kindLabel"] for r in routes))
print("suspended:", sum(1 for r in routes if r["suspended"]))
print("direction (origin in Shenzhen):", Counter(
    "深圳出发" if r["originRegion"] == "shenzhen" else "抵深/其他"
    for r in routes
))
print("\nfare currency tally:", Counter(r["currency"] for r in routes))
print("routes with no fare number:", sum(1 for r in routes if r["fare"] is None))
