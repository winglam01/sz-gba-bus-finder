#!/usr/bin/env python3
"""Discover every article in the Shenzhen Port Office '口岸直巴短线交通' column."""
import re
import subprocess
import sys
import pathlib

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def curl(url: str, out: pathlib.Path) -> str:
    if not out.exists() or out.stat().st_size == 0:
        subprocess.run(
            ["curl.exe", "-sS", "--max-time", "120", "--compressed", "-A", UA, "-o", str(out), url],
            check=True,
        )
    return out.read_text(encoding="utf-8", errors="replace")


def main() -> None:
    idx = curl("https://ka.sz.gov.cn/bmfw/kazb/index.html", RAW / "col-index.html")
    posts = sorted(set(re.findall(r"post_(\d+)\.html", idx)), key=int, reverse=True)
    print(f"column index -> {len(posts)} post ids\n")
    for pid in posts:
        url = f"https://ka.sz.gov.cn/bmfw/kazb/content/post_{pid}.html"
        html = curl(url, RAW / f"post_{pid}.html")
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
