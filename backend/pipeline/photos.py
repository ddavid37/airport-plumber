"""One-time fetch of one photo per airport. Run offline: python -m backend.pipeline.photos

Wikidata gives the photo for each airport code (exact IATA match), Wikimedia Commons its author and license.
Writes frontend/public/airports/<CODE>.jpg (500px wide) and frontend/app/components/airportPhotos.json.
The app only reads these files. Resumable: photos already on disk with a credit are kept.
"""

from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path
from urllib.parse import unquote

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "frontend/public/airports"
CREDITS = ROOT / "frontend/app/components/airportPhotos.json"
SKIP = re.compile(r"logo|\bmap\b|diagram|seal|chart|\.(svg|png|gif|tiff?)$", re.I)
FREE = re.compile(r"CC0|CC BY(-SA)? \d|Public domain", re.I)  # matched at the start, so no NC or ND
WIDTH = 500
OVERRIDES = {"DEN": "DenverAirport2023.jpg"}  # no usable photo on Wikidata, picked by hand on Commons
# Checked by eye: not a photo of the airport (a train, people, a military plane) or no known author.
REJECTED = {"CHS", "EWR", "MFE", "PIT", "SAV", "TYS", "VPS"}
session = requests.Session()
session.headers["User-Agent"] = "offline-photo-fetch/1.0 (python-requests)"


def get(url: str, **params: str | int) -> requests.Response:
    """GET, waiting as long as the server asks when it rate-limits us."""
    for _ in range(4):
        r = session.get(url, params=params or None, timeout=60)
        if r.status_code != 429:
            r.raise_for_status()
            return r
        wait = r.headers.get("Retry-After", "")
        time.sleep(min(int(wait), 120) if wait.isdigit() else 30)
    raise RuntimeError("rate limited")


def photo_files(codes: list[str]) -> dict[str, str]:
    """Airport code -> Commons file name, from Wikidata (P238 = IATA code, P18 = image)."""
    values = " ".join(f'"{c}"' for c in codes)
    query = f"SELECT ?code ?img WHERE {{ VALUES ?code {{ {values} }} ?a wdt:P238 ?code; wdt:P18 ?img; wdt:P17 ?c. }} ORDER BY ?code ?img"
    rows = get("https://query.wikidata.org/sparql", query=query, format="json").json()["results"]["bindings"]
    files: dict[str, str] = {}
    for row in rows:
        name = unquote(row["img"]["value"].rsplit("/", 1)[1]).replace("_", " ")
        if not SKIP.search(name):
            files.setdefault(row["code"]["value"], name)
    return files


def credits_for(names: list[str]) -> dict[str, dict[str, str]]:
    """Commons file name -> thumb url, author, license and source page (free licenses only)."""
    out: dict[str, dict[str, str]] = {}
    for i in range(0, len(names), 40):
        data = get("https://commons.wikimedia.org/w/api.php", action="query", format="json", prop="imageinfo",
                   iiprop="url|extmetadata", iiurlwidth=WIDTH, titles="|".join(f"File:{n}" for n in names[i:i + 40])).json()
        for page in data["query"]["pages"].values():
            if "imageinfo" not in page:
                continue
            info = page["imageinfo"][0]
            meta = info["extmetadata"]
            text = lambda k: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", meta.get(k, {}).get("value", ""))).split())
            if FREE.match(text("LicenseShortName")):
                out[page["title"].removeprefix("File:")] = {
                    "thumb": info["thumburl"].split("?")[0], "author": text("Artist")[:80] or "Unknown",
                    "license": text("LicenseShortName"), "source": info["descriptionurl"]}
    return out


def main() -> None:
    codes = [a["code"] for a in json.loads((ROOT / "data/airports.json").read_text())["airports"]]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    saved = json.loads(CREDITS.read_text()) if CREDITS.exists() else {}
    files = photo_files(codes) | OVERRIDES
    infos = credits_for(sorted(set(files.values())))
    for code in codes:
        info = infos.get(files.get(code, ""))
        path = OUT_DIR / f"{code}.jpg"
        if not info or code in REJECTED or (code in saved and path.exists()):
            continue
        try:
            path.write_bytes(get(info["thumb"]).content)
        except (requests.RequestException, RuntimeError) as e:
            print(code, e, flush=True)
            continue
        saved[code] = {k: info[k] for k in ("author", "license", "source")}
        CREDITS.write_text(json.dumps(dict(sorted(saved.items())), indent=2, ensure_ascii=False) + "\n")
        time.sleep(2)
    print(f"{len(saved)} photos; none for: {', '.join(c for c in codes if c not in saved)}")


if __name__ == "__main__":
    main()
