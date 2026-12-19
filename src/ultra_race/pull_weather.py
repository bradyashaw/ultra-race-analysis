"""Pull hourly weather from Open-Meteo for every race edition and save the raw JSON."""
# Standard library
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Third-party
import pandas as pd
import requests

# ---- Paths ----
# Project root is two folders above this script
ROOT = Path(__file__).resolve().parents[2]
# One row per edition, with coordinates, race date, start time and time limit
EDITIONS = ROOT / "data" / "interim" / "editions_joined.csv"
# Raw weather JSON is saved here, one file per edition
OUT_DIR = ROOT / "data" / "raw" / "open_meteo"
# Folder for the failure log
INTERIM_DIR = ROOT / "data" / "interim"
# Open-Meteo Historical Weather (archive) endpoint
URL = "https://archive-api.open-meteo.com/v1/archive"

# Hourly variables requested from Open-Meteo (18 in total)
WEATHER_VARS = [
    "temperature_2m", "relative_humidity_2m", "dew_point_2m", "apparent_temperature",
    "precipitation", "rain", "snowfall", "snow_depth",
    "cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
    "wind_speed_10m", "wind_speed_100m",
    "shortwave_radiation", "direct_radiation",
    "direct_normal_irradiance", "diffuse_radiation",
]

# Days after race day to pull when an edition has no hand-gathered time limit
DEFAULT_EXTRA_DAYS = 2


def clock_to_hours(text):
    """Turn a clock string like '36:00:00' or '6:30:00' into hours."""
    # Split "HH:MM:SS" into its three parts
    hours, minutes, seconds = (int(part) for part in text.split(":"))
    return hours + minutes / 60 + seconds / 3600


def extra_days_needed(row):
    """How many days after race day the race can last, from start time + time limit."""
    # Without a start time or time limit we cannot compute the end, so use the default
    if pd.isna(row.start_time) or pd.isna(row.time_limit):
        return DEFAULT_EXTRA_DAYS
    # Hour of the race day on which the time limit runs out; each 24 hours adds one extra day
    last_hour = clock_to_hours(row.start_time) + clock_to_hours(row.time_limit)
    return int(last_hour // 24)


def fetch_weather(row):
    """Download hourly weather for one edition and save the raw JSON."""
    out_file = OUT_DIR / f"{int(row.raceyear_id)}.json"
    # If this edition was already downloaded, reuse the saved file instead of calling the API again
    if out_file.exists():
        return out_file
    # Weather is looked up by location, so an edition without coordinates cannot be pulled
    if pd.isna(row.latitude) or pd.isna(row.longitude):
        raise ValueError("no coordinates")

    # Request every day from race day through the day the time limit ends
    race_day = pd.to_datetime(row.race_date).date()
    params = {
        "latitude": row.latitude,
        "longitude": row.longitude,
        "start_date": race_day.isoformat(),
        "end_date": (race_day + timedelta(days=extra_days_needed(row))).isoformat(),
        "hourly": ",".join(WEATHER_VARS),
        "timezone": "auto",  # return times in the local time zone of the start location
    }
    # Call the API; print the error message from the server if the request fails
    response = requests.get(URL, params=params, timeout=30)
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()

    # Save the raw response with the request parameters and a timestamp so the pull can be traced
    record = {
        "raceyear_id": int(row.raceyear_id),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "params": params,
        "response": response.json(),
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(0.5)  # short pause between requests to be polite to the free API
    return out_file


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    editions = pd.read_csv(EDITIONS)

    # Download every edition; keep going if one fails and record it
    failures = []
    for i, row in enumerate(editions.itertuples(), start=1):
        print(f"[{i}/{len(editions)}] {row.event_name} {row.race_date[:10]}")
        try:
            fetch_weather(row)
        except (requests.RequestException, ValueError) as error:
            print("  FAILED:", error)
            failures.append({"raceyear_id": row.raceyear_id, "error": str(error)})

    # Write a log of any failed editions so they can be checked and re-run
    if failures:
        pd.DataFrame(failures).to_csv(INTERIM_DIR / "weather_failures.csv", index=False)
    print(f"\n{len(editions) - len(failures)} saved, {len(failures)} failed")