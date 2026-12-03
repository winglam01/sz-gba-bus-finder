"""Robust HTTP fetching for the Shenzhen Port Office tables.

ka.sz.gov.cn serves a certificate / key exchange that OpenSSL rejects with
`BAD_ECPOINT`, and Windows' schannel-based curl accepts it.  So several
clients are tried in turn, and the Wayback Machine is the final fallback.
"""
from __future__ import annotations

import gzip
import pathlib
import shutil
import ssl
import subprocess
import sys
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _with_urllib(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=120, context=ssl.create_default_context()) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return body


def _with_wget(url: str, out: pathlib.Path) -> bytes:
    """wget uses GnuTLS, which tolerates the server's legacy TLS quirks."""
    exe = shutil.which("wget") or shutil.which("wget.exe")
    if not exe:
        raise RuntimeError("wget is not available")
    tmp = out.with_suffix(".part")
    subprocess.run(
        [exe, "-q", "-O", str(tmp), "--user-agent=" + UA, "--timeout=120", "--tries=2", url],
        check=True,
    )
    body = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return body


def _with_curl(url: str, out: pathlib.Path) -> bytes:
    exe = shutil.which("curl") or shutil.which("curl.exe")
    if not exe:
        raise RuntimeError("curl is not available")
    tmp = out.with_suffix(".part")
    subprocess.run(
        [exe, "-sSL", "--max-time", "120", "--compressed", "-A", UA, "-o", str(tmp), url],
        check=True,
    )
    body = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return body


def fetch(url: str, out: pathlib.Path) -> str:
    """Download `url` to `out` (cached on disk) and return the decoded text."""
    if out.exists() and out.stat().st_size:
        return out.read_text(encoding="utf-8", errors="replace")

    errors = []
    for name, fn in (
        ("urllib", lambda: _with_urllib(url)),
        ("wget", lambda: _with_wget(url, out)),
        ("curl", lambda: _with_curl(url, out)),
    ):
        try:
            out.write_bytes(fn())
            return out.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            print(f"  {name} failed for {url}: {exc}", file=sys.stderr)

    # last resort: the Wayback Machine's copy of the same page
    archived = f"https://web.archive.org/web/2026id_/{url}"
    try:
        out.write_bytes(_with_urllib(archived))
        print(f"  fell back to the Wayback Machine for {url}", file=sys.stderr)
        return out.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        errors.append(f"archive: {exc}")

    raise RuntimeError("could not fetch " + url + "\n  " + "\n  ".join(errors))
