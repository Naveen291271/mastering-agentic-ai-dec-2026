"""Download the official law texts used by the 'Ask the Law' RAG tool (public government sources only)."""
from __future__ import annotations

import sys

import httpx

from duespilot import config as C  # noqa: F401  (injects truststore for corporate proxies)

RAW = C.LAW_DIR / "raw"
RAW.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (DuesPilot course project; public law texts)"}


def fetch(url: str, name: str) -> None:
    try:
        r = httpx.get(url, headers=UA, timeout=60, follow_redirects=True)
        ok = r.status_code == 200 and len(r.content) > 2000
        (RAW / name).write_bytes(r.content) if ok else None
        print(f"{'OK ' if ok else 'BAD'} {r.status_code} {len(r.content):>9} {r.headers.get('content-type','')[:30]:30} {name}")
    except Exception as e:  # report and continue
        print(f"ERR {type(e).__name__}: {str(e)[:80]} {name}")


if __name__ == "__main__":
    for url, name in [a.split("|") for a in sys.argv[1:]]:
        fetch(url, name)
