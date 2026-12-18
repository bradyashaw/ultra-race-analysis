"""Turn the saved Open-Meteo JSON into one hourly table, trimmed to each race window."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
WEATHER_DIR = ROOT / "data" / "raw" / "open_meteo"
INTERIM_DIR = ROOT / "data" / "interim"


def load_weather(raceyear_id):
    """Read one saved weather file. Returns the hourly table and the grid-point info."""
    record = json.loads((WEATHER_DIR / f"{raceyear_id}.json").read_text())
    response = record["response"]

    hourly = pd.DataFrame(response["hourly"])
    hourly["time"] = pd.to_datetime(hourly["time"])  # local time at the race
    hourly.insert(0, "raceyear_id", raceyear_id)

    asked_lat, asked_lon = record["params"]["latitude"], record["params"]["longitude"]
    grid_lat, grid_lon = response["latitude"], response["longitude"]
    # Rough distance (km) between the point we asked for and the grid cell used
    offset_km = np.hypot((grid_lat - asked_lat) * 111.2,
                         (grid_lon - asked_lon) * 111.3 * np.cos(np.radians(asked_lat)))
    grid = {
        "raceyear_id": raceyear_id,
        "requested_latitude": asked_lat,
        "requested_longitude": asked_lon,
        "grid_latitude": grid_lat,
        "grid_longitude": grid_lon,
        "grid_offset_km": round(float(offset_km), 1),
        "grid_elevation_m": response["elevation"],
        "timezone": response["timezone"],
    }
    return hourly, grid


if __name__ == "__main__":
    editions = pd.read_csv(INTERIM_DIR / "editions_joined.csv")

    tables, grids, no_window, no_file = [], [], [], []
    for row in editions.itertuples():
        label = f"{row.event_name} {row.race_date[:10]}"
        path = WEATHER_DIR / f"{int(row.raceyear_id)}.json"
        if not path.exists():
            no_file.append(label)
            continue
        if pd.isna(row.start_time) or pd.isna(row.time_limit):
            no_window.append(label)   # can't trim without a start time and limit
            continue

        hourly, grid = load_weather(int(row.raceyear_id))
        start = pd.to_datetime(row.race_date).normalize() + pd.to_timedelta(row.start_time)
        end = start + pd.to_timedelta(row.time_limit)

        # Keep the hours from the start hour through the hour holding the time limit
        hourly = hourly[hourly["time"].between(start.floor("h"), end.ceil("h"))].copy()
        hourly.insert(2, "hours_since_start", (hourly["time"] - start).dt.total_seconds() / 3600)
        tables.append(hourly)
        grids.append(grid)

    weather = pd.concat(tables, ignore_index=True)
    weather.to_csv(INTERIM_DIR / "weather_hourly.csv", index=False)
    pd.DataFrame(grids).to_csv(INTERIM_DIR / "weather_grid_points.csv", index=False)

    rows_per_race = weather.groupby("raceyear_id").size()
    print(f"{len(weather)} hourly rows across {len(rows_per_race)} races")
    print(f"Rows per race: min {rows_per_race.min()}, max {rows_per_race.max()}")
    missing = weather.isna().sum()
    missing = missing[missing > 0]
    print("Missing values per column:", "none" if missing.empty else "")
    if not missing.empty:
        print(missing.to_string())
    print("\nNo weather file:", no_file or "none")
    print("No start time / time limit (left out):", no_window or "none")