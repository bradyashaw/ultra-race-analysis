"""Pull results and edition details from ITRA for every selected edition."""
import json
import time
from datetime import datetime, timezone

import pandas as pd
import requests

from itra_client import RAW_DIR, fetch_results, get, login

ROOT = RAW_DIR.parents[1]
SELECTED = ROOT / "data" / "interim" / "selected_editions.csv"
DETAILS_DIR = RAW_DIR / "itra_race_year"
INTERIM_DIR = ROOT / "data" / "interim"


def fetch_race_year(raceyear_id, tokens):
    """Download the full details for one edition and save the raw JSON."""
    DETAILS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = DETAILS_DIR / f"{raceyear_id}.json"
    if out_file.exists():
        return out_file

    data = get(f"/api/v1/races/raceyear/{raceyear_id}", tokens)
    record = {
        "raceyear_id": raceyear_id,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "response": data,
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(1.1)
    return out_file


def summarize_results(raceyear_id):
    """Count starters, finishers and DNFs from a saved results file."""
    path = RAW_DIR / "itra_results" / f"{raceyear_id}.json"
    record = json.loads(path.read_text())
    rows = [r for page in record["pages"] for r in page["data"]["results"]]
    n_dnf = sum(1 for r in rows if r["rank_general"] == "DNF")
    n_finishers = sum(1 for r in rows if r["finish_time"])
    return {
        "raceyear_id": raceyear_id,
        "retrieved_at": record["retrieved_at"],
        "n_rows": len(rows),
        "n_finishers": n_finishers,
        "n_dnf": n_dnf,
        "n_other": len(rows) - n_finishers - n_dnf,
    }


if __name__ == "__main__":
    selected = pd.read_csv(SELECTED)
    tokens = login()

    summaries, failures = [], []
    for i, row in enumerate(selected.itertuples(), start=1):
        raceyear_id = int(row.raceyear_id)
        print(f"[{i}/{len(selected)}] {row.event_name} {row.race_date}")
        try:
            fetch_results(raceyear_id, tokens)
            fetch_race_year(raceyear_id, tokens)
            summary = summarize_results(raceyear_id)
            summary.update(
                event_name=row.event_name,
                race_id=row.race_id,
                race_date=row.race_date,
            )
            summaries.append(summary)
        except (requests.HTTPError, KeyError) as error:
            print("  FAILED:", error)
            failures.append({"raceyear_id": raceyear_id, "error": str(error)})
        time.sleep(0.5)

    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(summaries)
    table.to_csv(INTERIM_DIR / "results_summary.csv", index=False)
    if failures:
        pd.DataFrame(failures).to_csv(INTERIM_DIR / "pull_failures.csv", index=False)

    print()
    print(table[["event_name", "race_date", "n_rows", "n_finishers",
                 "n_dnf", "n_other"]].to_string(index=False))
    print(f"\n{len(summaries)} pulled, {len(failures)} failed")