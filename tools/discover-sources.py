#!/usr/bin/env python3
"""Discover every article in the Shenzhen Port Office '口岸直巴短线交通' column."""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch import fetch  # noqa: E402

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)


def main() -> None:
    idx = fetch("https://ka.sz.gov.cn/bmfw/kazb/index.html", RAW / "col-index.html")
    posts = sorted(set(re.findall(r"post_(\d+)\.html", idx)), key=int, reverse=True)
    print(f"column index -> {len(posts)} post ids\n")
    for pid in posts:
        url = f"https://ka.sz.gov.cn/bmfw/kazb/content/post_{pid}.html"
        html = fetch(url, RAW / f"post_{pid}.html")
        title = ""
        m = re.search(r'<meta name="ArticleTitle" content="([^"]*)"', html)
        if m:
            title = m.group(1)
        date = ""
        m = re.search(r'<meta name="PubDate" content="([^"]*)"', html)
        if m:
            date = m.group(1)
        rows = len(re.findall(r"<tr", html))
        print(f"{pid}  {date:12s}  rows={rows:<5d}  {title}")


if __name__ == "__main__":
    sys.exit(main())
