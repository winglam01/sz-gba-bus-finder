#!/usr/bin/env python3
"""Discover every article in the Shenzhen Port Office '口岸直巴短线交通' column."""
import gzip
import pathlib
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _with_urllib(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=120, context=ssl.create_default_context()) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return body


def _with_curl(url: str, out: pathlib.Path) -> bytes:
    """The government site rejects some TLS clients, so fall back to curl."""
    exe = shutil.which("curl") or shutil.which("curl.exe")
    if not exe:
        raise RuntimeError("neither urllib nor curl could fetch " + url)
    tmp = out.with_suffix(".part")
    subprocess.run(
        [exe, "-sSL", "--max-time", "120", "--compressed", "-A", UA, "-o", str(tmp), url],
        check=True,
    )
    body = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return body


def fetch(url: str, out: pathlib.Path) -> str:
    """Download to `out` (cached) and return the decoded text."""
    if not out.exists() or out.stat().st_size == 0:
        try:
            out.write_bytes(_with_urllib(url))
        except (urllib.error.URLError, OSError) as exc:
            print(f"  urllib failed ({exc}); retrying with curl", file=sys.stderr)
            out.write_bytes(_with_curl(url, out))
    return out.read_text(encoding="utf-8", errors="replace")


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
