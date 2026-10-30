"""Load data/airports.json into the database as the new current snapshot.

Seeds the DB without re-downloading the raw data. Run from the repo root:
    python -m backend.db.load_json
"""

from __future__ import annotations

import json

from backend import db
from backend.pipeline.build import OUTPUT


def main() -> None:
    snapshot = json.loads(OUTPUT.read_text())
    with db.connect() as conn:
        db.init_schema(conn)
        snapshot_id = db.save_snapshot(conn, snapshot)
    print(f"Loaded {OUTPUT} as snapshot {snapshot_id} ({len(snapshot['airports'])} airports), now current")


if __name__ == "__main__":
    main()
