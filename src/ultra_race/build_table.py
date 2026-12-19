"""Join the saved ITRA JSON files into tables. No API calls and no cleaning."""
# Standard library and third-party
import json

import pandas as pd
from pathlib import Path

# ---- Paths ----
# Project root is two folders above this script
ROOT = Path(__file__).resolve().parents[2]
# Raw JSON saved by the download scripts
RAW_DIR = ROOT / "data" / "raw"
# The merged tables are written here
INTERIM_DIR = ROOT / "data" / "interim"


def load_race_info():
    """One row per race edition, taken from the saved search files."""
    # Go through every saved search file; each holds events, which hold races, which hold editions
    rows = []
    for path in sorted((RAW_DIR / "itra_search").glob("*.json")):
        record = json.loads(path.read_text())
        for page in record["pages"]:
            for event in page["data"]["events"]:
                # Everything about the event except its list of races
                event_info = {k: v for k, v in event.items() if k != "races"}
                # Same idea for each race: keep its details but not the list of editions
                for race in event["races"]:
                    race_info = {k: v for k, v in race.items()
                                 if k != "historical_occurrences"}
                    # One row per edition, combining the event, race and edition details
                    for edition in race["historical_occurrences"]:
                        rows.append({**event_info, **race_info, **edition})
    # The same edition can turn up under two search names
    return pd.DataFrame(rows).drop_duplicates("raceyear_id")


def load_results(raceyear_ids):
    """One row per runner, for the editions we selected."""
    # Go through the selected editions and read each saved results file
    rows = []
    for raceyear_id in raceyear_ids:
        path = RAW_DIR / "itra_results" / f"{raceyear_id}.json"
        # Warn and skip if an edition has no downloaded results
        if not path.exists():
            print("No results file for", raceyear_id)
            continue
        record = json.loads(path.read_text())
        # Results come in pages; add one row per runner, tagged with the edition and download time
        for page in record["pages"]:
            for runner in page["data"]["results"]:
                rows.append({"raceyear_id": raceyear_id,
                             "results_retrieved_at": record["retrieved_at"],
                             **runner})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    # The editions chosen by the screening script, then their runner results and race info
    selected = pd.read_csv(INTERIM_DIR / "selected_editions.csv")
    results = load_results(selected["raceyear_id"].astype(int))
    info = load_race_info()

    # Attach race info to every runner. Many runners share one edition, so this is a many-to-one join
    # (validate stops the script if the race info has duplicate editions)
    runners = results.merge(info, on="raceyear_id", how="left",
                            validate="many_to_one")
    # Save the runner-level table (one row per runner)
    runners.to_csv(INTERIM_DIR / "runner_results.csv", index=False)

    # One row per edition, for manual collection and weather calls
    # Count runner rows, and rows with a finish time, for each edition
    counts = results.groupby("raceyear_id").agg(
        n_rows=("itra_id", "size"),
        n_with_time=("finish_time", "count"),
    ).reset_index()
    # Attach race info to the counts
    editions = counts.merge(info, on="raceyear_id", how="left")
    editions.to_csv(INTERIM_DIR / "editions.csv", index=False)

    # Quick checks: table sizes, and runners that found no matching race info (should be 0)
    print(f"{len(runners)} runner rows, {len(editions)} editions")
    print("Rows with no race info:", runners["event_name"].isna().sum())