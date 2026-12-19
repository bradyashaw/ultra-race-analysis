"""Pull results and edition details from ITRA for every selected edition."""
# Standard library
import json
import time
from datetime import datetime, timezone

# Third-party
import pandas as pd
import requests

# Local helper module: API login, authenticated GET, results download, and raw-data folder path
from itra_client import RAW_DIR, fetch_results, get, login

# ---- Paths ----
# Project root is two folders above the raw-data folder
ROOT = RAW_DIR.parents[1]
# The editions chosen by the screening script (5 most recent per race)
SELECTED = ROOT / "data" / "interim" / "selected_editions.csv"
# Raw race-year detail JSON is saved here, one file per edition
DETAILS_DIR = RAW_DIR / "itra_race_year"
# Summary table and failure log are written here
INTERIM_DIR = ROOT / "data" / "interim"


def fetch_race_year(raceyear_id, tokens):
    """Download the full details for one edition and save the raw JSON."""
    DETAILS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = DETAILS_DIR / f"{raceyear_id}.json"
    # If this edition was already downloaded, reuse the saved file instead of calling the API again
    if out_file.exists():
        return out_file

    # Request the edition details (race info, coordinates, elevation and so on)
    data = get(f"/api/v1/races/raceyear/{raceyear_id}", tokens)
    # Save the raw response with a timestamp so the pull can be traced
    record = {
        "raceyear_id": raceyear_id,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "response": data,
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(1.1)  # pause between requests to stay under the rate limit
    return out_file


def summarize_results(raceyear_id):
    """Count starters, finishers and DNFs from a saved results file."""
    # Read the saved results for this edition
    path = RAW_DIR / "itra_results" / f"{raceyear_id}.json"
    record = json.loads(path.read_text())
    # Results come in pages; flatten them into one list of runner rows
    rows = [r for page in record["pages"] for r in page["data"]["results"]]
    # A DNF (did not finish) has "DNF" as its rank; a finisher has a finish time
    n_dnf = sum(1 for r in rows if r["rank_general"] == "DNF")
    n_finishers = sum(1 for r in rows if r["finish_time"])
    # n_other covers rows that are neither finishers nor DNFs (for example DNS or disqualified)
    return {
        "raceyear_id": raceyear_id,
        "retrieved_at": record["retrieved_at"],
        "n_rows": len(rows),
        "n_finishers": n_finishers,
        "n_dnf": n_dnf,
        "n_other": len(rows) - n_finishers - n_dnf,
    }


if __name__ == "__main__":
    # Load the selected editions and log in once for all requests
    selected = pd.read_csv(SELECTED)
    tokens = login()

    # Download every edition; keep going if one fails and record it
    summaries, failures = [], []
    for i, row in enumerate(selected.itertuples(), start=1):
        raceyear_id = int(row.raceyear_id)
        print(f"[{i}/{len(selected)}] {row.event_name} {row.race_date}")
        try:
            # Pull the runner results, then the edition details, then summarize the saved results
            fetch_results(raceyear_id, tokens)
            fetch_race_year(raceyear_id, tokens)
            summary = summarize_results(raceyear_id)
            # Add the race identifiers so each summary row can be traced to its edition
            summary.update(
                event_name=row.event_name,
                race_id=row.race_id,
                race_date=row.race_date,
            )
            summaries.append(summary)
        except (requests.HTTPError, KeyError) as error:
            print("  FAILED:", error)
            failures.append({"raceyear_id": raceyear_id, "error": str(error)})
        time.sleep(0.5)  # short pause between editions

    # Save the per-edition summary (rows, finishers, DNFs) as a quick check on data quality
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(summaries)
    table.to_csv(INTERIM_DIR / "results_summary.csv", index=False)
    # Write a log of any failed editions so they can be checked and re-run
    if failures:
        pd.DataFrame(failures).to_csv(INTERIM_DIR / "pull_failures.csv", index=False)

    # Print the summary table for a quick visual check
    print()
    print(table[["event_name", "race_date", "n_rows", "n_finishers",
                 "n_dnf", "n_other"]].to_string(index=False))
    print(f"\n{len(summaries)} pulled, {len(failures)} failed")