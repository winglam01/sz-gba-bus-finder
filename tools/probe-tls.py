"""Probe which TLS settings ka.sz.gov.cn will accept."""
import ssl
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
URL = "https://ka.sz.gov.cn/bmfw/kazb/index.html"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def attempt(label, fn):
    try:
        body = fn()
        print(f"OK   {label}: {len(body)} bytes")
        return True
    except Exception as exc:
        print(f"FAIL {label}: {type(exc).__name__}: {exc}")
        return False


def urllib_with(min_v=None, max_v=None, ciphers=None):
    ctx = ssl.create_default_context()
    if ciphers:
        ctx.set_ciphers(ciphers)
    if min_v:
        ctx.minimum_version = min_v
    if max_v:
        ctx.maximum_version = max_v
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
        return r.read()


T = ssl.TLSVersion

attempt("default", lambda: urllib_with())
attempt("max TLS1.2", lambda: urllib_with(max_v=T.TLSv1_2))
attempt("min+max TLS1.2", lambda: urllib_with(min_v=T.TLSv1_2, max_v=T.TLSv1_2))
attempt("TLS1.2 + SECLEVEL=1", lambda: urllib_with(min_v=T.TLSv1_2, max_v=T.TLSv1_2, ciphers="DEFAULT:@SECLEVEL=1"))
attempt("TLS1.2 + SECLEVEL=0", lambda: urllib_with(min_v=T.TLSv1_2, max_v=T.TLSv1_2, ciphers="ALL:@SECLEVEL=0"))
