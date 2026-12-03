#!/usr/bin/env python3
"""Discover every article in the Shenzhen Port Office '口岸直巴短线交通' column.

Only the most recent posts are swept — the column lists two dozen articles and
the ancient ones are slow to fetch and no longer relevant.  The sweep runs
concurrently because the server is slow and flaky under rapid sequential
requests.

    python tools/discover-sources.py [limit]
"""
import concurrent.futures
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

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

COLUMN = "https://ka.sz.gov.cn/bmfw/kazb/index.html"
DEFAULT_LIMIT = 10


def probe(pid: str) -> tuple[str, str, int, str, str | None]:
    """Fetch one post and pull out its title, date and row count."""
    url = f"https://ka.sz.gov.cn/bmfw/kazb/content/post_{pid}.html"
    try:
        html = fetch(url, RAW / f"post_{pid}.html", retries=1)
    except Exception as exc:
        return pid, "", 0, "", str(exc)

    title = ""
    m = re.search(r'<meta name="ArticleTitle" content="([^"]*)"', html)
    if m:
        title = m.group(1)
    date = ""
    m = re.search(r'<meta name="PubDate" content="([^"]*)"', html)
    if m:
        date = m.group(1)
    rows = len(re.findall(r"<tr", html))
    return pid, date, rows, title, None


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LIMIT
    idx = fetch(COLUMN, RAW / "col-index.html")
    posts = sorted(set(re.findall(r"post_(\d+)\.html", idx)), key=int, reverse=True)
    print(f"column index -> {len(posts)} post ids, sweeping the newest {limit}\n")

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for res in pool.map(probe, posts[:limit]):
            results.append(res)

    failed = []
    for pid, date, rows, title, error in results:
        if error:
            print(f"{pid}  SKIPPED ({error})")
            failed.append(pid)
            continue
        print(f"{pid}  {date:12s}  rows={rows:<5d}  {title}")

    if failed:
        print(f"\n{len(failed)} post(s) unreachable: {', '.join(failed)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
