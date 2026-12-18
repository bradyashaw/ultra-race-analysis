"""Pull hourly weather from Open-Meteo for every race edition and save the raw JSON."""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
EDITIONS = ROOT / "data" / "interim" / "editions_joined.csv"
OUT_DIR = ROOT / "data" / "raw" / "open_meteo"
INTERIM_DIR = ROOT / "data" / "interim"
URL = "https://archive-api.open-meteo.com/v1/archive"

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
    hours, minutes, seconds = (int(part) for part in text.split(":"))
    return hours + minutes / 60 + seconds / 3600


def extra_days_needed(row):
    """How many days after race day the race can last, from start time + time limit."""
    if pd.isna(row.start_time) or pd.isna(row.time_limit):
        return DEFAULT_EXTRA_DAYS
    last_hour = clock_to_hours(row.start_time) + clock_to_hours(row.time_limit)
    return int(last_hour // 24)


def fetch_weather(row):
    """Download hourly weather for one edition and save the raw JSON."""
    out_file = OUT_DIR / f"{int(row.raceyear_id)}.json"
    if out_file.exists():
        return out_file
    if pd.isna(row.latitude) or pd.isna(row.longitude):
        raise ValueError("no coordinates")

    race_day = pd.to_datetime(row.race_date).date()
    params = {
        "latitude": row.latitude,
        "longitude": row.longitude,
        "start_date": race_day.isoformat(),
        "end_date": (race_day + timedelta(days=extra_days_needed(row))).isoformat(),
        "hourly": ",".join(WEATHER_VARS),
        "timezone": "auto",
    }
    response = requests.get(URL, params=params, timeout=30)
    if not response.ok:
        print(response.status_code, response.text)
    response.raise_for_status()

    record = {
        "raceyear_id": int(row.raceyear_id),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "params": params,
        "response": response.json(),
    }
    out_file.write_text(json.dumps(record, indent=2))
    time.sleep(0.5)
    return out_file


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    editions = pd.read_csv(EDITIONS)

    failures = []
    for i, row in enumerate(editions.itertuples(), start=1):
        print(f"[{i}/{len(editions)}] {row.event_name} {row.race_date[:10]}")
        try:
            fetch_weather(row)
        except (requests.RequestException, ValueError) as error:
            print("  FAILED:", error)
            failures.append({"raceyear_id": row.raceyear_id, "error": str(error)})

    if failures:
        pd.DataFrame(failures).to_csv(INTERIM_DIR / "weather_failures.csv", index=False)
    print(f"\n{len(editions) - len(failures)} saved, {len(failures)} failed")