"""Turn the saved Open-Meteo JSON into one hourly table, trimmed to each race window."""
# Standard library
import json
from pathlib import Path

# Third-party
import numpy as np
import pandas as pd

# ---- Paths ----
# Project root is two folders above this script
ROOT = Path(__file__).resolve().parents[2]
# Raw weather JSON, one file per edition (saved by the weather pull script)
WEATHER_DIR = ROOT / "data" / "raw" / "open_meteo"
# The hourly table and grid-point table are written here
INTERIM_DIR = ROOT / "data" / "interim"


def load_weather(raceyear_id):
    """Read one saved weather file. Returns the hourly table and the grid-point info."""
    # Open the saved file for this edition
    record = json.loads((WEATHER_DIR / f"{raceyear_id}.json").read_text())
    response = record["response"]

    # The hourly data becomes a table with one row per hour and one column per weather variable
    hourly = pd.DataFrame(response["hourly"])
    hourly["time"] = pd.to_datetime(hourly["time"])  # local time at the race
    # Add the edition ID as the first column so tables can be stacked and joined later
    hourly.insert(0, "raceyear_id", raceyear_id)

    # Compare the coordinates we asked for with the grid cell Open-Meteo actually used
    asked_lat, asked_lon = record["params"]["latitude"], record["params"]["longitude"]
    grid_lat, grid_lon = response["latitude"], response["longitude"]
    # Rough distance (km) between the point we asked for and the grid cell used
    offset_km = np.hypot((grid_lat - asked_lat) * 111.2,
                         (grid_lon - asked_lon) * 111.3 * np.cos(np.radians(asked_lat)))
    # Record where the weather really came from, for checking data quality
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
    # Editions with their start time and time limit (needed to define each race window)
    editions = pd.read_csv(INTERIM_DIR / "editions_joined.csv")

    # Collect the trimmed hourly tables, grid info, and any editions that had to be skipped
    tables, grids, no_window, no_file = [], [], [], []
    for row in editions.itertuples():
        # Readable name for the skip lists
        label = f"{row.event_name} {row.race_date[:10]}"
        # Skip editions whose weather was never downloaded
        path = WEATHER_DIR / f"{int(row.raceyear_id)}.json"
        if not path.exists():
            no_file.append(label)
            continue
        if pd.isna(row.start_time) or pd.isna(row.time_limit):
            no_window.append(label)   # can't trim without a start time and limit
            continue

        # Load this edition's weather, then work out the race window
        hourly, grid = load_weather(int(row.raceyear_id))
        # Race start = race day at midnight plus the start time; end = start plus the time limit
        start = pd.to_datetime(row.race_date).normalize() + pd.to_timedelta(row.start_time)
        end = start + pd.to_timedelta(row.time_limit)

        # Keep the hours from the start hour through the hour holding the time limit
        hourly = hourly[hourly["time"].between(start.floor("h"), end.ceil("h"))].copy()
        # Add how many hours after the start each row is (used later to split the race into phases)
        hourly.insert(2, "hours_since_start", (hourly["time"] - start).dt.total_seconds() / 3600)
        tables.append(hourly)
        grids.append(grid)

    # Stack all editions into one hourly table and save it with the grid-point table
    weather = pd.concat(tables, ignore_index=True)
    weather.to_csv(INTERIM_DIR / "weather_hourly.csv", index=False)
    pd.DataFrame(grids).to_csv(INTERIM_DIR / "weather_grid_points.csv", index=False)

    # Checks: rows per race, missing values, and which editions were skipped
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