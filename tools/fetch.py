"""Robust HTTP fetching for the Shenzhen Port Office tables.

ka.sz.gov.cn negotiates a TLS key exchange that OpenSSL rejects with
`BAD_ECPOINT`, so every OpenSSL-backed client (Python's urllib, Linux curl,
wget/GnuTLS) fails against it.  The `curl.exe` that ships with Windows uses
schannel and speaks the server's dialect fine, so on Windows the system curl
is tried first; the other clients stay in the list as fallbacks.

The site is also flaky under load, so curl retries transient failures and the
Wayback Machine is the final resort when the live site cannot be reached.
"""
from __future__ import annotations

import gzip
import os
import pathlib
import shutil
import ssl
import subprocess
import sys
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

# Windows consoles default to a legacy code page (cp1252); printing Chinese
# would raise UnicodeEncodeError, so force UTF-8 on the streams.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# Wayback snapshot stamps to try, newest first.  `id_` is the most recent
# snapshot, `2id_` the one before it, the year-stamped forms are pinned.
ARCHIVE_STAMPS = ("2026id_", "2025id_", "2id_", "id_")

# Pages the archive serves instead of a real snapshot.
ARCHIVE_ERRORS = (
    "has not archived that URL",
    "Hrm. The Wayback Machine doesn't have that page archived",
    "Got an HTTP 302 response at crawl time",
    "This page has been excluded",
)

# How long one HTTP attempt may take.
MAX_TIME = 120


def _windows_system_curl() -> str | None:
    """Path of the schannel-based curl.exe that ships with Windows.

    MSYS2 / Git-Bash bundle their own curl linked against OpenSSL, which
    cannot talk to ka.sz.gov.cn, so the system one is picked explicitly
    rather than whatever happens to be first on PATH.
    """
    if sys.platform != "win32":
        return None
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = pathlib.Path(root) / "System32" / "curl.exe"
    return str(candidate) if candidate.exists() else None


def _curl_candidates() -> list[tuple[str, bool]]:
    """(executable, is_schannel) pairs, most capable first."""
    found: list[tuple[str, bool]] = []
    seen: set[str] = set()

    def add(exe: str, schannel: bool) -> None:
        key = os.path.normcase(os.path.abspath(exe))
        if key not in seen:
            seen.add(key)
            found.append((exe, schannel))

    system_curl = _windows_system_curl()
    if system_curl:
        add(system_curl, True)
    for name in ("curl", "curl.exe"):
        exe = shutil.which(name)
        if exe:
            add(exe, False)
    return found


def _with_curl(url: str, out: pathlib.Path, exe: str, schannel: bool, retries: int) -> bytes:
    tmp = out.with_suffix(out.suffix + ".part")
    args = [
        exe,
        "-sSL",
        "--max-time",
        str(MAX_TIME),
        "--retry",
        str(retries),
        "--retry-delay",
        "5",
        "--retry-max-time",
        str(MAX_TIME * (retries + 1) + 60),
        "--retry-all-errors",
        "--compressed",
        "-A",
        UA,
    ]
    if schannel:
        # schannel otherwise refuses some mainland CA bundles / revocation
        # states that the server presents.
        args.append("--ssl-no-revoke")
    args += ["-o", str(tmp), url]

    proc = subprocess.run(args, capture_output=True)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(
            f"curl exit {proc.returncode}: "
            + proc.stderr.decode("utf-8", "replace").strip()
        )
    body = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    if not body:
        raise RuntimeError("curl returned an empty body")
    return body


def _with_urllib(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=MAX_TIME, context=ssl.create_default_context()) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return body


def _with_wget(url: str, out: pathlib.Path) -> bytes:
    """wget uses GnuTLS, which tolerates some of the server's TLS quirks."""
    exe = shutil.which("wget") or shutil.which("wget.exe")
    if not exe:
        raise RuntimeError("wget is not available")
    tmp = out.with_suffix(out.suffix + ".part")
    subprocess.run(
        [exe, "-q", "-O", str(tmp), "--user-agent=" + UA, "--timeout=120", "--tries=2", url],
        check=True,
    )
    body = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return body


def _download(url: str, out: pathlib.Path, retries: int) -> bytes:
    """Try every HTTP client until one of them succeeds."""
    errors: list[str] = []
    for exe, schannel in _curl_candidates():
        try:
            return _with_curl(url, out, exe, schannel, retries)
        except Exception as exc:
            errors.append(f"curl[{exe}]: {exc}")
            print(f"  curl {exe} failed for {url}: {exc}", file=sys.stderr)

    for name, fn in (
        ("urllib", lambda: _with_urllib(url)),
        ("wget", lambda: _with_wget(url, out)),
    ):
        try:
            return fn()
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            print(f"  {name} failed for {url}: {exc}", file=sys.stderr)

    raise RuntimeError("no client could fetch " + url + "\n  " + "\n  ".join(errors))


def _is_archive_error(body: bytes) -> bool:
    head = body[:4000].decode("utf-8", "replace")
    return any(marker in head for marker in ARCHIVE_ERRORS)


def fetch(url: str, out: pathlib.Path, retries: int = 2) -> str:
    """Download `url` to `out` (cached on disk) and return the decoded text."""
    if out.exists() and out.stat().st_size:
        return out.read_text(encoding="utf-8", errors="replace")

    try:
        out.write_bytes(_download(url, out, retries))
        return out.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        print(f"  direct fetch failed for {url}: {exc}", file=sys.stderr)

    # last resort: the Wayback Machine's copy of the same page
    errors: list[str] = []
    for stamp in ARCHIVE_STAMPS:
        archived = f"https://web.archive.org/web/{stamp}/{url}"
        try:
            body = _download(archived, out, retries)
            if _is_archive_error(body):
                raise RuntimeError("archive has no snapshot")
            out.write_bytes(body)
            print(f"  fell back to the Wayback Machine ({stamp}) for {url}", file=sys.stderr)
            return out.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            errors.append(f"{stamp}: {exc}")
            print(f"  archive {stamp} failed for {url}: {exc}", file=sys.stderr)

    raise RuntimeError("could not fetch " + url + "\n  " + "\n  ".join(errors))
