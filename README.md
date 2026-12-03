# 深圳 ⇄ 大湾区·澳门 直通巴士时刻表
# Shenzhen ⇄ Greater Bay Area & Macau Coach Timetable

> A searchable daily timetable for every private coach leaving **Shenzhen** for
> the Greater Bay Area and Macau — the 私營跨境直通巴士 that start at a port,
> plus the 跨市快線 that board at Shenzhen metro stations.
>
> Search by **date**, **origin** and **destination** — in Chinese, full pinyin
> (`shenzhenwan`) or initials (`szw`) — and see the **fare** for every service.

🔗 **Live site:** <https://winglam01.github.io/sz-gba-bus-finder/>

---

## Scope

Only coaches that **depart from Shenzhen** and head to the mainland Greater
Bay Area or to a Macau border crossing are indexed.

* **391 routes · 410 places · 17 operators**
* Destinations: 中山 149 · 广州 49 · 江门 49 · 佛山 35 · 深圳（区内接驳）25 ·
  惠州 17 · 东莞 15 · 珠海 15 · 肇庆 8 · 云浮 6 · 其他周边城市
* **14 routes serve a Macau border crossing** (拱北口岸 / 珠海口岸 / 港珠澳大桥)
  and are tagged `经澳门` — the `澳门` chip filters exactly those.

Hong Kong routes are deliberately **not** included.

## What it does

| Feature | Detail |
| --- | --- |
| **Date picker** | Services are filtered by the selected date. Where the source publishes weekday-only (`周一-五`), weekend-only (`周六日`) or public-holiday timetables, they are applied; Hong Kong general holidays for 2026–2027 are flagged. The date also drives the `下一班` badge. |
| **Origin / destination search** | Chinese, full pinyin and pinyin initials all work — `深圳湾` / `shenzhenwan` / `szw`, `佛山` / `foshan` / `fs`. Traditional input is folded to Simplified automatically, so `澳門` finds `澳门` and `廣州` finds `广州`. An autocomplete dropdown lists every match with its pinyin and initials. |
| **Fares** | Shown per service, including dual-currency quoting (`HK$100 / ¥80`), Octopus-vs-cash pricing, and `19.9起` "from" prices. |
| **Departure times** | Published headways are expanded into real departure times for the selected date. Where the source only publishes a first/last-bus window, that is shown honestly as `首末班` instead of inventing times. |
| **City grouping** | Every stop is classified as 深圳 / one of the nine GBA cities / 澳门 / 周边城市, and the city chips filter by them. |
| **Operator filter** | Type any operator name (or part of one) — `样样巴士`, `永东`, `中旅` — with a dropdown of every operator in the data. |
| **Boarding stops** | Cross-city coaches publish their Shenzhen stops as a list (`宝安地铁口、高新园地铁站、岗厦北地铁站、大剧院地铁口`). Searching any one of those stops finds the whole line. |
| **Shareable URLs** | Every search is reflected in the query string, so a result can be bookmarked or shared. |

## Where the data comes from

| Source | What it covers | Reference |
| --- | --- | --- |
| 深圳市人民政府口岸办公室 — 口岸直巴短线交通 | The official tables for **深圳湾口岸** (184 in-scope routes), **莲塘口岸** (17) and **罗湖汽车站班车时刻表** (48) | <https://ka.sz.gov.cn/bmfw/kazb/index.html> |
| GBA-BUS (community dataset) | The **跨市快线** network — 深中 / 深莞 / 深珠 coaches that board at Shenzhen metro stations (大剧院, 岗厦北, 高新园, 宝安地铁站, 龙胜, 前海湾 …) and drop off across the bay. 142 in-scope lines including **样样巴士**, 中旅巴士, 永东巴士, 环岛中港通, 深中跨市公交 | <https://github.com/msbecky5354/GBA-BUS> |

The port-office tables also publish 文锦渡口岸 and 皇岗口岸, but every route
in those tables is Hong Kong-bound, so they fall outside the scope and are not
listed.

## How it works

There is no build step and no runtime dependency — the site is plain HTML, CSS
and JavaScript that reads one pre-built JSON payload.

```
data/bus.json   ->  meta (sources, counts, HK holidays, GBA cities, script map)
                    places (name -> pinyin, initials, traditional variant, region, city)
                    routes (operator, origin, stops, destination, segments, fare, …)
```

* `assets/app.js` expands each route's `segments` into concrete departure
  times for the selected date, applying the day rule of every segment.
* `tools/build-dataset.py` generates the pinyin and initial indexes with
  `pypinyin`, and folds Traditional Chinese to Simplified with OpenCC so that
  both scripts are searchable.
* The scope filter (`originRegion == shenzhen` and destination is not Hong
  Kong) lives in `tools/build-dataset.py`, so re-running the pipeline keeps
  the same boundaries.

### Rebuilding the data

```bash
pip install pypinyin opencc-python-reimplemented

python tools/discover-sources.py     # find the newest official tables
python tools/build-port-data.py      # parse the port-office tables
python tools/build-crosscity-data.py # fetch + parse the cross-city coaches
python tools/build-dataset.py        # merge, scope, classify, index
python tools/validate-dataset.py     # sanity checks
```

`tools/serve-web.mjs` starts a tiny static server if you want to preview the
result locally (`node tools/serve-web.mjs`, then open <http://localhost:8899>).

A GitHub Actions workflow refreshes the dataset on a schedule and commits the
result, so the live site stays current without manual work.

> **Note on the runner:** `ka.sz.gov.cn` negotiates a TLS key exchange that
> OpenSSL rejects with `BAD_ECPOINT`, so every OpenSSL-backed client
> (Python's `urllib`, Linux `curl`, `wget`/GnuTLS) fails against it. The
> schannel-based `curl.exe` that ships with Windows works, so the workflow runs
> on `windows-latest` and `tools/fetch.py` tries the Windows system curl first,
> then the other clients, then the Wayback Machine as a last resort.
>
> The workflow rebuilds the dataset, compares it with the committed one
> (`tools/check-data-changed.py`, which ignores the build timestamp) and only
> commits when the timetable itself has moved — so a week in which nothing was
> republished leaves the repository untouched.

## Data notes

* Timetables and fares follow the official tables as published — **always
  confirm with the operator or the port office before travelling.**
* Rows marked `停运` are routes the official table has suspended.
* Some lines publish their Shenzhen boarding stops only in the return
  direction. Those stop lists are matched back onto the outbound leg, and the
  full list is shown as `深圳上车` on every affected route.
* The published `班次表` cell sometimes only gives a window (`06:30-21:00`);
  the exact departures are taken from the `出境总班次` column where it lists
  them, and otherwise the window is shown as `首末班`.
* `香港新界 → 东莞寮步` and similar charter services have no published fare and
  are shown as such.

## Licence

Code and generated data in this repository are provided for personal,
non-commercial use. The underlying timetables belong to the Shenzhen Port
Office and to the respective operators.
