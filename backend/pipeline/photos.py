"""One-time fetch of a representative photo per airport from Wikipedia / Wikimedia Commons.

Run once, offline: python -m backend.pipeline.photos
Writes frontend/public/airports/<CODE>.jpg (500px wide) and
frontend/app/components/airportPhotos.json (author, license, source page).
The live app only reads these files; nothing is fetched at runtime.
Only freely licensed files (CC0, CC BY, CC BY-SA, public domain) are kept;
logos, maps, diagrams and SVGs are skipped.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "frontend/public/airports"
CREDITS = ROOT / "frontend/app/components/airportPhotos.json"
UA = {"User-Agent": "airport-plumber/0.1 (one-time photo fetch for a research project)"}
SKIP = re.compile(r"logo|map|diagram|seal|locat|chart|\.svg$|\.png$|\.gif$|\.tif", re.I)
FREE = re.compile(r"^(CC0|CC BY(-SA)? [0-9.]+|Public domain)", re.I)
WIDTH = 500


def fetch(url: str) -> bytes:
    """GET with a polite retry: Wikimedia answers 429 when we go too fast."""
    for wait in (5, 15, 45, 90):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(wait)
    raise RuntimeError("rate limited")


def get_json(url: str, params: dict) -> dict:
    return json.loads(fetch(f"{url}?{urllib.parse.urlencode(params)}"))


def page_image(name: str, city: str) -> str | None:
    """File name of the lead image of the best-matching Wikipedia article."""
    d = get_json("https://en.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrlimit": 1,
        "gsrsearch": f"{name} airport {city}", "prop": "pageimages", "piprop": "name"})
    pages = list(d.get("query", {}).get("pages", {}).values())
    return pages[0].get("pageimage") if pages else None


def commons_info(file: str) -> dict | None:
    d = get_json("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "titles": f"File:{file}",
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": WIDTH})
    page = next(iter(d["query"]["pages"].values()))
    if "imageinfo" not in page:  # not on Commons (e.g. a non-free local file)
        return None
    info = page["imageinfo"][0]
    meta = info["extmetadata"]
    author = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip() or "Unknown"
    return {"thumb": info["thumburl"], "source": info["descriptionurl"],
            "author": author[:80], "license": meta.get("LicenseShortName", {}).get("value", "")}


def main() -> None:
    airports = json.loads((ROOT / "data/airports.json").read_text())["airports"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Resumable: keep photos already fetched.
    credits = json.loads(CREDITS.read_text()) if CREDITS.exists() else {}
    skipped = {}
    for a in airports:
        code = a["code"]
        if code in credits and (OUT_DIR / f"{code}.jpg").exists():
            continue
        try:
            file = page_image(a["name"], a["city"])
            if not file or SKIP.search(file):
                skipped[code] = f"no photo ({file})"
                continue
            info = commons_info(file)
            if not info or not FREE.match(info["license"]):
                skipped[code] = f"not free on Commons ({file})"
                continue
            (OUT_DIR / f"{code}.jpg").write_bytes(fetch(info["thumb"]))
            credits[code] = {k: info[k] for k in ("author", "license", "source")}
        except Exception as e:  # keep going; a missing photo just shows none
            skipped[code] = f"error: {e}"
        time.sleep(1.5)
    CREDITS.write_text(json.dumps(dict(sorted(credits.items())), indent=2) + "\n")
    print(f"{len(credits)} photos, {len(skipped)} skipped")
    for code, why in sorted(skipped.items()):
        print(f"  {code}: {why}")


if __name__ == "__main__":
    main()
