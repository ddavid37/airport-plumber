"""Where each source lives and how to download it into data/raw/.

Downloads are cached: a file that already exists is not fetched again.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import requests

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
USER_AGENT = "Mozilla/5.0 (airport-plumber data pipeline)"

FAA = "https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/passenger_allcargo_stats/passenger"
ENPLANEMENT_URLS = {
    2019: f"{FAA}/cy19-commercial-service-enplanements.xlsx",
    2025: "https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/arp-cy2025-commercial-service-enplanements.xlsx",
}
TAF_URL = "https://taf.faa.gov/Downloads/APO100_TAF_Final_2025.zip"
OURAIRPORTS_AIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
OURAIRPORTS_RUNWAYS_URL = "https://davidmegginson.github.io/ourairports-data/runways.csv"

TRANSTATS_FORM = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ={table}&QO_fu146_anzr={database}"
T100_TABLE = "FMG"  # T-100 Segment (All Carriers)
ONTIME_TABLE = "FGJ"  # Reporting Carrier On-Time Performance (1987-present)
# The form only renders with its database id (as linked from the TranStats table pages).
TRANSTATS_DATABASE = {T100_TABLE: "Nv4%20Pn44vr45", ONTIME_TABLE: "b0-gvzr"}
T100_FIELDS = ["YEAR", "MONTH", "ORIGIN", "CLASS", "DEPARTURES_PERFORMED", "SEATS", "PASSENGERS", "FREIGHT", "DISTANCE"]
ONTIME_FIELDS = ["YEAR", "MONTH", "ORIGIN", "DEP_DEL15", "CANCELLED", "TAXI_OUT", "REPORTING_AIRLINE"]

SOURCES = {
    "faa_enplanements": {"name": "FAA CY passenger boardings (enplanements)", "url": "https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger"},
    "faa_taf": {"name": "FAA Terminal Area Forecast 2025", "url": "https://taf.faa.gov"},
    "ourairports": {"name": "OurAirports airports and runways", "url": "https://ourairports.com/data/"},
    "faa_ac_150_5060_5": {"name": "FAA AC 150/5060-5, Figure 2-1 (Annual Service Volume)", "url": "https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5060_5.pdf"},
    "bts_t100": {"name": "BTS T-100 Segment (All Carriers)", "url": "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FMG"},
    "bts_ontime": {"name": "BTS Reporting Carrier On-Time Performance", "url": "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGJ"},
}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def download(url: str, name: str) -> Path:
    """Download a file once into data/raw/."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / name
    if not path.exists():
        r = _session().get(url, timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def _form_state(html: str) -> dict[str, str]:
    return dict(re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', html))


def transtats_latest(table: str) -> tuple[int, int]:
    """Latest (year, month) TranStats says is available for a table."""
    html = _session().get(TRANSTATS_FORM.format(table=table, database=TRANSTATS_DATABASE[table]), timeout=60).text
    m = re.search(r"Latest Available Data: (\w+) (\d{4})", html)
    if not m:
        raise RuntimeError(f"Could not read latest period for TranStats table {table}")
    month = time.strptime(m.group(1), "%B").tm_mon
    return int(m.group(2)), month


def transtats_month(table: str, fields: list[str], year: int, month: int) -> Path:
    """Download one month of a TranStats table (selected fields only) as a zip."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{table}_{year}_{month:02d}.zip"
    if path.exists():
        return path
    url = TRANSTATS_FORM.format(table=table, database=TRANSTATS_DATABASE[table])
    s = _session()
    data = _form_state(s.get(url, timeout=60).text)
    data.update({"cboGeography": "All", "cboYear": str(year), "cboPeriod": str(month),
                 "btnDownload": "Download", "chkDownloadZip": "on"})
    data.update({f: "on" for f in fields})
    r = s.post(url, data=data, timeout=600)
    r.raise_for_status()
    if not r.content.startswith(b"PK"):
        raise RuntimeError(f"TranStats {table} {year}-{month:02d}: expected a zip, got {r.headers.get('content-type')}")
    path.write_bytes(r.content)
    return path


def last_12_months(year: int, month: int) -> list[tuple[int, int]]:
    """The 12 (year, month) pairs ending at and including (year, month)."""
    out = []
    for _ in range(12):
        out.append((year, month))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return sorted(out)
