"""Search ITRA for each race on our list and screen the editions by distance."""
# Standard library
import json
import re
import time
from datetime import datetime, timezone

# Third-party
import pandas as pd

# Local helper module: API login, authenticated GET, and the raw-data folder path
from itra_client import RAW_DIR, get, login

# ---- Paths ----
# Project root is two folders above the raw-data folder
ROOT = RAW_DIR.parents[1]
# Manual list of race names to search for (one name per line)
RACE_LIST = ROOT / "data" / "manual" / "race_names.txt"
# Raw search responses are cached here as JSON, one file per race name
SEARCH_DIR = RAW_DIR / "itra_search"
# Screening and selection tables are written here
INTERIM_DIR = ROOT / "data" / "interim"

# ---- Screening rule ----
# Keep only editions between 158 and 165 km, which are the 100-mile races
MIN_KM, MAX_KM = 158, 165


def safe_name(text):
    """Turn a race name into a string that is safe to use as a file name."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def search_race(name, tokens):
    """Search ITRA for one race name and save every page of the raw response."""
    SEARCH_DIR.mkdir(parents=True, exist_ok=True)
    out_file = SEARCH_DIR / f"{safe_name(name)}.json"
    # If this race was already downloaded, reuse the saved file instead of calling the API again
    if out_file.exists():
        return out_file

    # The API returns results in pages of 50, so keep requesting until there are no more
    pages = []
    offset = 0
    while True:
        page = get("/api/v1/races", tokens,
                   params={"name": name, "limit": 50, "offset": offset})
        pages.append(page)
        if not page["data"]["pagination"]["has_more"]:
            break
        offset += 50
        time.sleep(1.1)  # pause between requests to stay under the rate limit

    # Save the raw responses with the search term and a timestamp so the pull can be traced
    record = {
        "search_name": name,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages,
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(1.1)  # pause before the next race search
    return out_file


def load_editions(search_file):
    """Flatten one saved search into one row per race edition."""
    record = json.loads(search_file.read_text())
    # Responses are nested: event -> race -> historical occurrences (editions by year)
    rows = []
    for page in record["pages"]:
        for event in page["data"]["events"]:
            for race in event["races"]:
                for occ in race["historical_occurrences"]:
                    # One row per edition (one running of a race in one year)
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
    # Read the race names, skipping blank lines
    names = [line.strip() for line in RACE_LIST.read_text().splitlines() if line.strip()]
    # Log in once and reuse the tokens for every search
    tokens = login()

    # Search every race name and collect all editions found
    rows = []
    for name in names:
        file = search_race(name, tokens)
        found = load_editions(file)
        print(f"{name}: {len(found)} editions found")
        rows += found

    # Combine into one table; the same edition can appear under several searches, so drop repeats
    editions = pd.DataFrame(rows).drop_duplicates("raceyear_id")
    # Flag editions whose distance falls in the 100-mile range
    editions["in_range"] = editions["distance_km"].between(MIN_KM, MAX_KM)

    # Save the full screening table, including editions that were rejected
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    editions.to_csv(INTERIM_DIR / "race_screening.csv", index=False)
    
    # Selection rule: right distance AND results available, then the 5 most recent editions per race
    candidates = editions[editions["in_range"] & editions["result_status"]]
    newest_first = candidates.sort_values("race_date", ascending=False)
    selected = newest_first.groupby("race_id").head(5)
    selected.to_csv(INTERIM_DIR / "selected_editions.csv", index=False)
    # Print the selected editions so they can be checked by eye
    print("\nSelected editions:")
    print(selected[["event_name", "race_id", "race_date", "distance_km"]]
          .sort_values(["race_id", "race_date"]).to_string(index=False))
    
    # Summary of every in-range race with results: how many editions and the date span
    kept = editions[editions["in_range"] & editions["result_status"]]
    summary = kept.groupby(["event_name", "race_id"]).agg(
        editions=("raceyear_id", "count"),
        first_date=("race_date", "min"),
        last_date=("race_date", "max"),
    )
    print("\nIn range, with results:")
    print(summary.to_string())

    # Check for near misses: editions just outside the distance range that were left out
    near = editions[~editions["in_range"] & editions["distance_km"].between(150, 175)]
    print("\nNear misses (150-175 km, outside your range):")
    print(near[["event_name", "race_alias", "race_date", "distance_km"]]
          .sort_values(["event_name", "race_date"]).to_string(index=False))