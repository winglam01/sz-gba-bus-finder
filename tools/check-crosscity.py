import json
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parent.parent
data = json.loads((ROOT / "data" / "bus.json").read_text(encoding="utf-8"))
routes, places = data["routes"], data["places"]

print("total routes:", len(routes), " places:", len(places))
print("kinds:", {k: sum(1 for r in routes if r["kind"] == k) for k in {r["kind"] for r in routes}})

print("\n=== operators present ===")
ops = {}
for r in routes:
    ops[r["operator"]] = ops.get(r["operator"], 0) + 1
for k, v in sorted(ops.items(), key=lambda kv: -kv[1]):
    print(f"  {v:4d}  {k}")

print("\n=== 样样巴士 rows (Shenzhen origin) ===")
yy = [r for r in routes if "样样巴士" in r["operator"] and r["originRegion"] == "shenzhen"]
print("count:", len(yy))
for r in yy[:14]:
    print(f"  {r['origin'][:34]:36s} -> {r['destination'][:30]:32s} | {r['serviceRaw'][:24]:26s} | {r['fare']} {r['currency']} | {r['city']}")

print("\n=== search '大剧院' by place ===")
hits = [p for n, p in places.items() if "大剧院" in n or "大剧院" in (p.get("alt") or "")]
for p in hits:
    print("  ", p)

print("\n=== routes whose origin contains 大剧院 ===")
for r in routes:
    if "大剧院" in r["origin"]:
        print(f"  {r['origin'][:36]:38s} -> {r['destination'][:28]:30s} | op={r['operator'][:16]:18s} | {r['serviceRaw'][:24]:26s} | {r['fare']} {r['currency']}")

print("\n=== routes whose origin contains 岗厦北 or 高新园 ===")
n = 0
for r in routes:
    if any(k in r["origin"] for k in ("岗厦北", "高新园")):
        n += 1
        if n <= 6:
            print(f"  {r['origin'][:40]:42s} -> {r['destination'][:26]:28s} | {r['fare']} {r['currency']}")
print("  total:", n)

print("\n=== 深圳 -> 中山 summary ===")
sz_zs = [r for r in routes if r["originRegion"] == "shenzhen" and r["city"] == "中山"]
print("count:", len(sz_zs))
print("distinct origins:", len({r["origin"] for r in sz_zs}))
print("distinct operators:", len({r["operator"] for r in sz_zs}))
