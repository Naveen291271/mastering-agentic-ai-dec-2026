"""Step 1: download the 30 policy documents from Open Terms Archive, with their archive date.

Run: uv run python -m fpd.ingest
"""
from __future__ import annotations

import json
import re
import time
from urllib.parse import quote

import httpx

from fpd import config as C

RAW_URL = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"
COMMITS_URL = "https://api.github.com/repos/{repo}/commits"
VIEW_URL = "https://github.com/{repo}/blob/{branch}/{path}"


def _last_commit_date(client: httpx.Client, path: str) -> str | None:
    """Date the archive last recorded a change to this document (freshness signal)."""
    try:
        r = client.get(COMMITS_URL.format(repo=C.OTA_REPO), params={"path": path, "per_page": 1})
        if r.status_code == 200 and r.json():
            return r.json()[0]["commit"]["committer"]["date"][:10]
    except httpx.HTTPError:
        pass
    return None


MIN_CHARS = 8_000
LOGIN_WALL_MARKERS = ("log in or sign up", "country/region", "enter your password")


EN_STOPWORDS = set("the and of to you your we our in for is are that with this or by may on not as be".split())
MIN_EN_RATIO = 0.15  # English legal text scores ~0.23-0.36; French/German ~0.0


def english_ratio(text: str) -> float:
    words = re.findall(r"[^\W\d_]+", text.lower())[:5000]
    return sum(w in EN_STOPWORDS for w in words) / max(len(words), 1)


def quality_problems(text: str) -> list[str]:
    """Reject captures that are not the actual policy (login walls, stubs, other languages)."""
    problems = []
    if (r := english_ratio(text)) < MIN_EN_RATIO:
        problems.append(f"not English (stopword ratio {r:.2f} < {MIN_EN_RATIO})")
    if len(text) < MIN_CHARS:
        problems.append(f"too short ({len(text):,} chars < {MIN_CHARS:,})")
    head = text[:2000].lower()
    problems += [f"login-wall marker '{m}'" for m in LOGIN_WALL_MARKERS if m in head]
    return problems


def main() -> None:
    C.RAW_DIR.mkdir(parents=True, exist_ok=True)
    previous = {d["file"]: d for d in json.loads(C.MANIFEST.read_text())} if C.MANIFEST.exists() else {}
    manifest = []
    with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "fine-print-decoder"}) as client:
        for folder, app in C.APPS.items():
            for doc_type in C.DOC_TYPES:
                path = f"{folder}/{doc_type}.md"
                url = RAW_URL.format(repo=C.OTA_REPO, branch=C.OTA_BRANCH, path=quote(path))
                for attempt in range(3):
                    try:
                        r = client.get(url)
                        r.raise_for_status()
                        break
                    except httpx.HTTPError as e:
                        if attempt == 2:
                            raise RuntimeError(f"Failed to fetch {path}: {e}") from e
                        time.sleep(2 * (attempt + 1))
                problems = quality_problems(r.text)
                if problems:
                    raise RuntimeError(f"{path} failed quality gate: {'; '.join(problems)}")
                fname = f"{app.split(' ')[0].lower()}__{doc_type.lower().replace(' ', '_')}.md"
                (C.RAW_DIR / fname).write_text(r.text, encoding="utf-8")
                manifest.append({
                    "file": fname,
                    "app": app,
                    "doc_type": doc_type,
                    "source_url": VIEW_URL.format(repo=C.OTA_REPO, branch=C.OTA_BRANCH, path=quote(path)),
                    # GitHub's anonymous API allows 60 calls/hour: keep the last known date if the lookup fails
                    "version_date": _last_commit_date(client, path) or previous.get(fname, {}).get("version_date"),
                    "chars": len(r.text),
                })
                print(f"  ✓ {app:12} {doc_type:17} {len(r.text):>7,} chars")
    C.MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved {len(manifest)} documents → {C.RAW_DIR}")


if __name__ == "__main__":
    main()
