"""Join the hand-gathered race data onto the ITRA edition and runner tables."""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MANUAL_FILE = ROOT / "data" / "manual" / "Race Time Data Hand Gathered - Sheet1.csv"
INTERIM_DIR = ROOT / "data" / "interim"
MAX_TIME_LIMIT_HOURS = 50

# If a hand-gathered title still doesn't match ITRA's event name after cleaning,
# map it here. Keys and values are in cleaned form (lowercase, single spaces).
# Example: {"tunnel hill 100 50 mile runs": "tunnel hill 100"}
NAME_FIXES = {}

RENAME = {
    "Title": "manual_title",
    "Date": "manual_date",
    "Start Time": "start_time",
    "Time limit": "time_limit",
    "Number of Aid Stations": "n_aid_stations",
    "Number of Participants": "manual_n_participants",
    "Elevation Loss m": "elevation_loss_m",
    "Time Zone": "time_zone",
}


def match_key(name):
    """Lowercase a race name and strip punctuation so the two sources can match."""
    key = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return NAME_FIXES.get(key, key)


def load_manual():
    manual = pd.read_csv(MANUAL_FILE).rename(columns=RENAME)
    manual["race_day"] = pd.to_datetime(manual["manual_date"], format="%Y/%m/%d")
    manual["name_key"] = manual["manual_title"].map(match_key)
    return manual


def load_editions():
    editions = pd.read_csv(INTERIM_DIR / "editions.csv")
    editions["race_day"] = pd.to_datetime(editions["race_date"]).dt.normalize()
    editions["name_key"] = editions["event_name"].map(match_key)
    return editions


if __name__ == "__main__":
    manual = load_manual()
    editions = load_editions()
    keys = ["name_key", "race_day"]
    manual_cols = list(RENAME.values())

    # Left join: keep every ITRA edition, add the hand-gathered columns where found
    joined = editions.merge(manual[keys + manual_cols], on=keys, how="left",
                            validate="one_to_one", indicator=True)
    
    # Drop races with a time limit over the cutoff (the check is False for blank limits)
    limit_hours = pd.to_timedelta(joined["time_limit"]).dt.total_seconds() / 3600
    too_long = limit_hours > MAX_TIME_LIMIT_HOURS
    print(f"Dropped for time limit over {MAX_TIME_LIMIT_HOURS} h:")
    print(joined.loc[too_long, ["event_name", "race_date", "time_limit"]].to_string(index=False))
    joined = joined[~too_long]

    # Same join for the runner table, via raceyear_id (many runners, one edition)
    runners = pd.read_csv(INTERIM_DIR / "runner_results.csv")
    runners = runners[runners["raceyear_id"].isin(joined["raceyear_id"])]
    runners = runners.merge(joined[["raceyear_id"] + manual_cols],
                            on="raceyear_id", how="left", validate="many_to_one")

    joined.drop(columns=keys + ["_merge"]).to_csv(
        INTERIM_DIR / "editions_joined.csv", index=False)
    runners.to_csv(INTERIM_DIR / "runner_results_joined.csv", index=False)

    # Match report
    no_manual = joined[joined["_merge"] == "left_only"]
    check = manual.merge(editions[keys + ["raceyear_id"]], on=keys, how="left")
    no_itra = check[check["raceyear_id"].isna()]

    print(f"{len(joined)} ITRA editions, {len(joined) - len(no_manual)} matched a hand-gathered row")
    print("\nITRA editions with NO hand-gathered row:")
    print(no_manual[["event_name", "race_date"]].to_string(index=False))
    print("\nHand-gathered rows with NO ITRA edition:")
    print(no_itra[["manual_title", "manual_date"]].to_string(index=False))