#!/usr/bin/env python3
"""Parse the Shenzhen Port Office bus tables into one normalised JSON dataset.

Two table shapes are published:

  A. 口岸直巴 (cross-border direct coaches) — 深圳湾 / 莲塘 / 文锦渡 / 皇岗
     序号 公司名称 查询公众号 对外咨询电话 始发→终点 班次表 票价 总班次 备注

  B. 罗湖汽车站班车时刻表 (domestic scheduled coaches)
     序号 线路名称 发车车位 公里 平时票价（元） 运行时间 发车时间 途经站点 终点站 备注

Both are normalised onto the same record shape so the site can search them
side by side.  皇岗口岸 publishes a second "五组六线" block with the same
column meanings but a different physical offset, so that table is parsed by
locating the route cell rather than by fixed column index.
"""
from __future__ import annotations

import html as htmllib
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

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch import fetch  # noqa: E402

# post id -> (port key, display name, schema) — newest revision of each table
SOURCES = {
    "13080440": ("shenzhen_bay", "深圳湾口岸", "cross_border"),
    "13080419": ("luohu_coach", "罗湖汽车站", "coach"),
    "13080428": ("liantang", "莲塘口岸", "cross_border"),
    "13080435": ("wenjindu", "文锦渡口岸", "cross_border"),
    "12985065": ("huanggang", "皇岗口岸", "huanggang"),
}

STRONG_ARROW = re.compile(r"\s*(?:→|->|—>|＞|>)\s*")


def strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmllib.unescape(s)
    s = s.replace("\xa0", " ").replace("\u3000", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def parse_tables(doc: str) -> list[list[list[dict]]]:
    tables = []
    for tmatch in re.finditer(r"<table\b[^>]*>(.*?)</table>", doc, re.S | re.I):
        rows = []
        for rmatch in re.finditer(r"<tr\b[^>]*>(.*?)</tr>", tmatch.group(1), re.S | re.I):
            cells = []
            for cmatch in re.finditer(
                r"<t[dh]\b([^>]*)>(.*?)</t[dh]>", rmatch.group(1), re.S | re.I
            ):
                attrs, inner = cmatch.group(1), cmatch.group(2)
                rs = re.search(r'rowspan="(\d+)"', attrs)
                cs = re.search(r'colspan="(\d+)"', attrs)
                cells.append(
                    {
                        "text": strip_tags(inner),
                        "rowspan": int(rs.group(1)) if rs else 1,
                        "colspan": int(cs.group(1)) if cs else 1,
                    }
                )
            if cells:
                rows.append(cells)
        if rows:
            tables.append(rows)
    return tables


def expand(rows: list[list[dict]]) -> list[list[str]]:
    grid: list[list[str | None]] = []
    for r_i, row in enumerate(rows):
        while len(grid) <= r_i:
            grid.append([])
        r = grid[r_i]
        c = 0
        for cell in row:
            while c < len(r) and r[c] is not None:
                c += 1
            for dc in range(cell["colspan"]):
                for dr in range(cell["rowspan"]):
                    rr = r_i + dr
                    while len(grid) <= rr:
                        grid.append([])
                    while len(grid[rr]) <= c + dc:
                        grid[rr].append(None)
                    if grid[rr][c + dc] is None:
                        grid[rr][c + dc] = cell["text"]
            c += cell["colspan"]
    width = max((len(r) for r in grid), default=0)
    return [[(cell or "") for cell in (r + [None] * (width - len(r)))] for r in grid]


# ---------------------------------------------------------------- normalisation

TIME_RANGE = re.compile(r"(\d{1,2})[:：.](\d{2})\s*[-—–~至]\s*(\d{1,2})[:：.](\d{2})")
HEADWAY = re.compile(r"间隔\s*(\d+)\s*分钟")
PER_HOUR = re.compile(r"约\s*(\d+)\s*分钟\s*/\s*班")
PRICE_NUM = re.compile(r"(\d+(?:\.\d+)?)")


def parse_service(text: str) -> dict:
    out: dict = {
        "raw": text,
        "segments": [],
        "first": None,
        "last": None,
        "headway": None,
        "explicit": [],
    }
    if not text:
        return out
    for m in TIME_RANGE.finditer(text):
        h1, m1, h2, m2 = (int(x) for x in m.groups())
        out["segments"].append({"from": f"{h1:02d}:{m1:02d}", "to": f"{h2:02d}:{m2:02d}"})
    if out["segments"]:
        out["first"] = out["segments"][0]["from"]
        out["last"] = out["segments"][-1]["to"]
    hw = HEADWAY.search(text) or PER_HOUR.search(text)
    if hw:
        out["headway"] = int(hw.group(1))
    masked = TIME_RANGE.sub(lambda m: " " * len(m.group(0)), text)
    out["explicit"] = [
        f"{int(a):02d}:{b}" for a, b in re.findall(r"(?<!\d)(\d{1,2})[:：](\d{2})", masked)
    ]
    return out


def parse_price(text: str) -> dict:
    """Extract the headline fare plus alternates from a 票价 cell.

    Times must be stripped first — cells such as "日间(06:00-23:59) $45"
    would otherwise yield 6 as the price.
    """
    out: dict = {
        "raw": text,
        "amount": None,
        "currency": None,
        "alts": [],
        "note": None,
    }
    if not text:
        return out

    # drop clock times (and ranges of them) before hunting for amounts
    cleaned = re.sub(r"\d{1,2}[:：.]\d{2}\s*(?:[-—–~至]\s*\d{1,2}[:：.]\d{2})?", " ", text)

    # dual currency, e.g. "HK$100/￥80"
    dual = re.search(r"HK\$\s*(\d+(?:\.\d+)?)\s*/\s*[￥¥]\s*(\d+(?:\.\d+)?)", cleaned)
    if dual:
        out["amount"] = int(float(dual.group(1)))
        out["currency"] = "HKD"
        out["alts"].append({"amount": int(float(dual.group(2))), "currency": "CNY"})
        return out

    # "HK$/￥70" — the source table omits the HKD figure; quote the RMB one
    dual_nohkd = re.search(r"HK\$\s*/\s*[￥¥]\s*(\d+(?:\.\d+)?)", cleaned)
    if dual_nohkd:
        out["amount"] = int(float(dual_nohkd.group(1)))
        out["currency"] = "CNY"
        out["note"] = "港币金额原表未列明"
        return out

    # 八达通 vs 现金 — the cash price is what most people pay
    octopus = re.search(r"八达通[^0-9]{0,12}\$?\s*(\d+(?:\.\d+)?)", cleaned)
    cash = re.search(r"(?:现金|微信|支付宝)[^0-9]{0,12}\$?\s*(\d+(?:\.\d+)?)", cleaned)
    if cash:
        out["amount"] = int(float(cash.group(1)))
        out["currency"] = "HKD"
        if octopus:
            out["alts"].append({"amount": int(float(octopus.group(1))), "currency": "HKD", "label": "八达通"})
        return out

    def num(x):
        v = float(x)
        return int(v) if v.is_integer() else v

    # currency-marked amounts, most specific first
    m = re.search(r"HK\$\s*(\d+(?:\.\d+)?)", cleaned)
    if m:
        out["amount"], out["currency"] = num(m.group(1)), "HKD"
        return out
    if "澳门币" in cleaned or "澳币" in cleaned or "MOP" in cleaned:
        m = re.search(r"(?:澳门币|澳币|MOP)?\s*(\d+(?:\.\d+)?)\s*元?", cleaned)
        if m:
            out["amount"], out["currency"] = num(m.group(1)), "MOP"
            return out
    if "港币" in cleaned:
        m = re.search(r"(\d+(?:\.\d+)?)\s*元", cleaned)
        if m:
            out["amount"], out["currency"] = num(m.group(1)), "HKD"
            return out
    m = re.search(r"[￥¥]\s*(\d+(?:\.\d+)?)", cleaned)
    if m:
        out["amount"], out["currency"] = num(m.group(1)), "CNY"
        return out
    m = re.search(r"(\d+(?:\.\d+)?)\s*元", cleaned)
    if m:
        out["amount"], out["currency"] = num(m.group(1)), "CNY"
        return out
    m = re.search(r"\$\s*(\d+(?:\.\d+)?)", cleaned)      # bare $ in these tables = HKD
    if m:
        out["amount"], out["currency"] = num(m.group(1)), "HKD"
        return out

    nums = PRICE_NUM.findall(cleaned)
    if nums:
        out["amount"] = num(nums[0])
        out["currency"] = "CNY"
    m = re.search(r"(\d+\s*班|每天\d+班|每日\d+班)", cleaned)
    if m:
        out["note"] = m.group(1)
    return out


def split_route(text: str) -> tuple[str | None, str | None]:
    """Split a 始发→终点 cell into (origin, destination)."""
    if not text:
        return None, None
    parts = [p.strip() for p in STRONG_ARROW.split(text) if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[-1]
    # 皇岗 24-hour lines use a plain dash, e.g. "皇岗口岸-油尖 / （童军中心过境巴士总站）"
    if text.startswith("皇岗") and re.search(r"[-—－]", text):
        m = re.split(r"[-—－]", text, maxsplit=1)
        if len(m) == 2 and m[0].strip() and m[1].strip():
            return m[0].strip(), m[1].strip()
    return None, None


def find_header(grid: list[list[str]], must_have: str) -> int:
    for i, row in enumerate(grid[:8]):
        joined = " ".join(row)
        if must_have in joined and "序号" in joined:
            return i
    for i, row in enumerate(grid[:8]):
        if "序号" in " ".join(row) and "线路名称" in " ".join(row):
            return i
    return 0


def make_record(ctx, no, operator, wechat, phone, route_raw, sched, fare, trips, remark):
    origin, dest = split_route(route_raw)
    if not origin or not dest:
        return None
    return {
        "source_id": ctx["source_id"],
        "port": ctx["port"],
        "port_name": ctx["port_name"],
        "kind": ctx["kind"],
        "kind_label": ctx["kind_label"],
        "as_of": ctx["as_of"],
        "no": int(no),
        "operator": operator,
        "wechat": wechat,
        "phone": phone,
        "route_raw": route_raw,
        "origin": origin,
        "destination": dest,
        "destination_detail": dest,
        "via": "",
        "service": parse_service(sched),
        "fare": parse_price(fare),
        "trips_raw": trips,
        "remark": remark,
        "distance_km": None,
        "duration_h": None,
        "bay": "",
    }


def parse_cross_border(grid, cols, ctx):
    out = []
    for row in grid[ctx["header_idx"] + 1 :]:
        idx_col = cols.get("no")
        no = row[idx_col].strip() if idx_col is not None and idx_col < len(row) else ""
        rc = cols.get("route")
        route_cell = row[rc] if rc is not None and rc < len(row) else ""
        if not route_cell or not no.isdigit():
            continue

        def cell(key):
            ci = cols.get(key)
            return row[ci].strip() if ci is not None and ci < len(row) else ""

        rec = make_record(
            ctx,
            no,
            cell("operator"),
            cell("wechat"),
            cell("phone"),
            route_cell,
            cell("schedule"),
            cell("fare"),
            cell("trips"),
            cell("remark"),
        )
        if rec:
            out.append(rec)
    return out


def parse_huanggang(grid, ctx):
    """皇岗口岸 publishes a second block offset by 9 columns; locate the route cell."""
    out = []
    seen = set()
    for row in grid:
        for r_i, cell_text in enumerate(row):
            if not cell_text or "→" not in cell_text and "->" not in cell_text and "—>" not in cell_text:
                if not (cell_text.startswith("皇岗") and re.search(r"[-—－]", cell_text)):
                    continue
            no_i = r_i - 4
            if no_i < 0:
                continue
            no = row[no_i].strip() if no_i < len(row) else ""
            if not (no.isdigit() or (no == "" and r_i - 4 >= 0)):
                if not no.isdigit():
                    continue
            if not split_route(cell_text)[0]:
                continue

            def at(off, default=""):
                j = r_i + off
                return row[j].strip() if 0 <= j < len(row) else default

            key = (ctx["port"], at(-3), cell_text, at(1), at(2))
            if key in seen:
                continue
            seen.add(key)
            rec = make_record(
                ctx,
                no or "0",
                at(-3),
                at(-2),
                at(-1),
                cell_text,
                at(1),
                at(2),
                at(3),
                at(4),
            )
            if rec:
                rec["no"] = len(out) + 1
                out.append(rec)
    return out


def parse_coach(grid, cols, ctx):
    out = []
    for row in grid[ctx["header_idx"] + 1 :]:
        idx_col = cols.get("no")
        no = row[idx_col].strip() if idx_col is not None and idx_col < len(row) else ""
        if not no.isdigit():
            continue
        lc = cols.get("line")
        name = row[lc].strip() if lc is not None and lc < len(row) else ""
        if not name:
            continue

        def cell(key):
            ci = cols.get(key)
            return row[ci].strip() if ci is not None and ci < len(row) else ""

        out.append(
            {
                "source_id": ctx["source_id"],
                "port": ctx["port"],
                "port_name": ctx["port_name"],
                "kind": "coach",
                "kind_label": "汽车站班车",
                "as_of": ctx["as_of"],
                "no": int(no),
                "operator": "罗湖汽车站",
                "wechat": "",
                "phone": "0755-88895000",
                "route_raw": f"罗湖汽车站→{name}",
                "origin": "罗湖汽车站",
                "destination": name,
                "destination_detail": cell("terminal"),
                "via": cell("via"),
                "service": parse_service(cell("schedule")),
                "fare": parse_price(cell("fare")),
                "trips_raw": "",
                "remark": cell("remark"),
                "distance_km": int(cell("km")) if cell("km").isdigit() else None,
                "duration_h": (
                    float(cell("hours")) if cell("hours").replace(".", "", 1).isdigit() else None
                ),
                "bay": cell("bay"),
            }
        )
    return out


def main() -> None:
    records: list[dict] = []
    fetched = 0
    failed: list[str] = []
    for pid, (port_key, port_name, schema) in SOURCES.items():
        path = RAW / f"post_{pid}.html"
        if not path.exists() or path.stat().st_size == 0:
            # not cached yet — fetch it with the same multi-client fetcher
            try:
                doc = fetch(
                    f"https://ka.sz.gov.cn/bmfw/kazb/content/post_{pid}.html", path
                )
            except Exception as exc:
                print(f"could not fetch post_{pid}.html: {exc}", file=sys.stderr)
                failed.append(port_name)
                continue
            fetched += 1
        else:
            doc = path.read_text(encoding="utf-8", errors="replace")
            fetched += 1
        m = re.search(r'<meta name="PubDate" content="([^"]*)"', doc)
        ctx = {
            "source_id": pid,
            "port": port_key,
            "port_name": port_name,
            "as_of": m.group(1) if m else "",
            "kind": "coach" if schema == "coach" else "cross_border",
            "kind_label": "汽车站班车" if schema == "coach" else "跨境直巴",
        }
        tables = parse_tables(doc)
        table = max(tables, key=len)
        grid = expand(table)

        if schema == "huanggang":
            records += parse_huanggang(grid, ctx)
            print(f"{port_name:8s} huanggang block parser", file=sys.stderr)
            continue

        cols: dict = {}
        if schema == "cross_border":
            ctx["header_idx"] = find_header(grid, "始发")
            header = grid[ctx["header_idx"]]
            for ci, h in enumerate(header):
                h = h.strip()
                if not h:
                    continue
                if "总班次" in h:      # must precede the 班次表 test
                    cols["trips"] = ci
                elif "班次" in h:
                    cols["schedule"] = ci
                elif "票价" in h or "车费" in h:
                    cols["fare"] = ci
                elif "公司" in h:
                    cols["operator"] = ci
                elif "公众号" in h:
                    cols["wechat"] = ci
                elif "电话" in h or "咨询" in h:
                    cols["phone"] = ci
                elif "始发" in h:
                    cols["route"] = ci
                elif "备注" in h:
                    cols["remark"] = ci
                elif "序号" in h:
                    cols["no"] = ci
            records += parse_cross_border(grid, cols, ctx)
        else:
            ctx["header_idx"] = find_header(grid, "线路名称")
            header = grid[ctx["header_idx"]]
            for ci, h in enumerate(header):
                h = h.strip()
                if not h:
                    continue
                if "线路名称" in h:
                    cols["line"] = ci
                elif "车位" in h:
                    cols["bay"] = ci
                elif "公里" in h:
                    cols["km"] = ci
                elif "票价" in h:
                    cols["fare"] = ci
                elif "运行时间" in h:
                    cols["hours"] = ci
                elif "发车时间" in h:
                    cols["schedule"] = ci
                elif "途经" in h:
                    cols["via"] = ci
                elif "终点" in h:
                    cols["terminal"] = ci
                elif "备注" in h:
                    cols["remark"] = ci
                elif "序号" in h:
                    cols["no"] = ci
            records += parse_coach(grid, cols, ctx)

        print(f"{port_name:8s} cols={cols}", file=sys.stderr)

    OUT.mkdir(parents=True, exist_ok=True)
    if not fetched:
        # every source is unreachable — refuse to write an empty dataset,
        # otherwise a transient outage would wipe the published timetable.
        raise SystemExit(
            "could not fetch any port-office table ("
            + ", ".join(failed)
            + "); keeping the previously published data"
        )
    (OUT / "routes.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"\nwrote {len(records)} records -> {OUT / 'routes.json'}", file=sys.stderr)


if __name__ == "__main__":
    main()
