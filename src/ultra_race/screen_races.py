"""Search ITRA for each race on our list and screen the editions by distance."""
import json
import re
import time
from datetime import datetime, timezone

import pandas as pd

from itra_client import RAW_DIR, get, login

ROOT = RAW_DIR.parents[1]
RACE_LIST = ROOT / "data" / "manual" / "race_names.txt"
SEARCH_DIR = RAW_DIR / "itra_search"
INTERIM_DIR = ROOT / "data" / "interim"

MIN_KM, MAX_KM = 158, 165


def safe_name(text):
    """Turn a race name into a string that is safe to use as a file name."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def search_race(name, tokens):
    """Search ITRA for one race name and save every page of the raw response."""
    SEARCH_DIR.mkdir(parents=True, exist_ok=True)
    out_file = SEARCH_DIR / f"{safe_name(name)}.json"
    if out_file.exists():
        return out_file

    pages = []
    offset = 0
    while True:
        page = get("/api/v1/races", tokens,
                   params={"name": name, "limit": 50, "offset": offset})
        pages.append(page)
        if not page["data"]["pagination"]["has_more"]:
            break
        offset += 50
        time.sleep(1.1)

    record = {
        "search_name": name,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages,
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(1.1)
    return out_file


def load_editions(search_file):
    """Flatten one saved search into one row per race edition."""
    record = json.loads(search_file.read_text())
    rows = []
    for page in record["pages"]:
        for event in page["data"]["events"]:
            for race in event["races"]:
                for occ in race["historical_occurrences"]:
                    rows.append({
                        "search_name": record["search_name"],
                        "event_id": event["event_id"],
                        "event_name": event["event_name"],
                        "race_id": race["race_id"],
                        "race_alias": race["race_alias"],
                        "raceyear_id": occ["raceyear_id"],
                        "race_date": occ["race_date"][:10],
                        "distance_km": occ["distance"],
                        "elevation_m": occ["elevation"],
                        "result_status": occ["result_status"],
                    })
    return rows


if __name__ == "__main__":
    names = [line.strip() for line in RACE_LIST.read_text().splitlines() if line.strip()]
    tokens = login()

    rows = []
    for name in names:
        file = search_race(name, tokens)
        found = load_editions(file)
        print(f"{name}: {len(found)} editions found")
        rows += found

    editions = pd.DataFrame(rows).drop_duplicates("raceyear_id")
    editions["in_range"] = editions["distance_km"].between(MIN_KM, MAX_KM)

    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    editions.to_csv(INTERIM_DIR / "race_screening.csv", index=False)
    
    candidates = editions[editions["in_range"] & editions["result_status"]]
    newest_first = candidates.sort_values("race_date", ascending=False)
    selected = newest_first.groupby("race_id").head(5)
    selected.to_csv(INTERIM_DIR / "selected_editions.csv", index=False)
    print("\nSelected editions:")
    print(selected[["event_name", "race_id", "race_date", "distance_km"]]
          .sort_values(["race_id", "race_date"]).to_string(index=False))
    
    kept = editions[editions["in_range"] & editions["result_status"]]
    summary = kept.groupby(["event_name", "race_id"]).agg(
        editions=("raceyear_id", "count"),
        first_date=("race_date", "min"),
        last_date=("race_date", "max"),
    )
    print("\nIn range, with results:")
    print(summary.to_string())

    near = editions[~editions["in_range"] & editions["distance_km"].between(150, 175)]
    print("\nNear misses (150-175 km, outside your range):")
    print(near[["event_name", "race_alias", "race_date", "distance_km"]]
          .sort_values(["event_name", "race_date"]).to_string(index=False))