"""Join the hand-gathered race data onto the ITRA edition and runner tables."""
# Standard library
import re
from pathlib import Path

# Third-party
import pandas as pd

# ---- Paths and settings ----
# Project root is two folders above this script
ROOT = Path(__file__).resolve().parents[2]
# CSV of course details gathered by hand (one row per edition)
MANUAL_FILE = ROOT / "data" / "manual" / "Race Time Data Hand Gathered - Sheet1.csv"
# Folder with the ITRA tables, and where the joined tables are saved
INTERIM_DIR = ROOT / "data" / "interim"
# Races with a time limit longer than this are excluded (this removes Cocodona)
MAX_TIME_LIMIT_HOURS = 50

# If a hand-gathered title still doesn't match ITRA's event name after cleaning,
# map it here. Keys and values are in cleaned form (lowercase, single spaces).
# Example: {"tunnel hill 100 50 mile runs": "tunnel hill 100"}
NAME_FIXES = {}

# Give the hand-gathered columns clear names; "manual_" marks columns kept only for matching or checking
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
    # Replace anything that is not a letter or digit with a space, then trim
    key = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    # Apply a manual name fix if one exists for this key
    return NAME_FIXES.get(key, key)


def load_manual():
    # Read the hand-gathered CSV and rename its columns
    manual = pd.read_csv(MANUAL_FILE).rename(columns=RENAME)
    # Matching keys: the race date and a cleaned version of the race title
    manual["race_day"] = pd.to_datetime(manual["manual_date"], format="%Y/%m/%d")
    manual["name_key"] = manual["manual_title"].map(match_key)
    return manual


def load_editions():
    # Read the ITRA edition table
    editions = pd.read_csv(INTERIM_DIR / "editions.csv")
    # Same two matching keys as the hand-gathered table: date and cleaned event name
    editions["race_day"] = pd.to_datetime(editions["race_date"]).dt.normalize()
    editions["name_key"] = editions["event_name"].map(match_key)
    return editions


if __name__ == "__main__":
    # Load both tables
    manual = load_manual()
    editions = load_editions()
    # An edition matches a hand-gathered row when both the name key and the date agree
    keys = ["name_key", "race_day"]
    manual_cols = list(RENAME.values())

    # Left join: keep every ITRA edition, add the hand-gathered columns where found
    joined = editions.merge(manual[keys + manual_cols], on=keys, how="left",
                            # validate stops the script if any edition matches more than one row;
                            # indicator adds a _merge column showing which editions found a match
                            validate="one_to_one", indicator=True)
    
    # Drop races with a time limit over the cutoff (the check is False for blank limits)
    limit_hours = pd.to_timedelta(joined["time_limit"]).dt.total_seconds() / 3600
    too_long = limit_hours > MAX_TIME_LIMIT_HOURS
    print(f"Dropped for time limit over {MAX_TIME_LIMIT_HOURS} h:")
    print(joined.loc[too_long, ["event_name", "race_date", "time_limit"]].to_string(index=False))
    joined = joined[~too_long]

    # Same join for the runner table, via raceyear_id (many runners, one edition)
    # Load the runner table and keep only runners from editions that were not dropped
    runners = pd.read_csv(INTERIM_DIR / "runner_results.csv")
    runners = runners[runners["raceyear_id"].isin(joined["raceyear_id"])]
    # Attach the hand-gathered columns to every runner in each edition
    runners = runners.merge(joined[["raceyear_id"] + manual_cols],
                            on="raceyear_id", how="left", validate="many_to_one")

    # Save both joined tables (the helper matching columns are not needed afterwards)
    joined.drop(columns=keys + ["_merge"]).to_csv(
        INTERIM_DIR / "editions_joined.csv", index=False)
    runners.to_csv(INTERIM_DIR / "runner_results_joined.csv", index=False)

    # Match report
    # Editions that found no hand-gathered row
    no_manual = joined[joined["_merge"] == "left_only"]
    # Reverse check: hand-gathered rows that found no ITRA edition
    check = manual.merge(editions[keys + ["raceyear_id"]], on=keys, how="left")
    no_itra = check[check["raceyear_id"].isna()]

    # Print the match report for a visual check
    print(f"{len(joined)} ITRA editions, {len(joined) - len(no_manual)} matched a hand-gathered row")
    print("\nITRA editions with NO hand-gathered row:")
    print(no_manual[["event_name", "race_date"]].to_string(index=False))
    print("\nHand-gathered rows with NO ITRA edition:")
    print(no_itra[["manual_title", "manual_date"]].to_string(index=False))