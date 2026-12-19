"""Summarize each race's weather in three phases and join it to the runner table."""
# Standard library and third-party
from pathlib import Path

import numpy as np
import pandas as pd

# ---- Paths and settings ----
# Project root is two folders above this script
ROOT = Path(__file__).resolve().parents[2]
# Input tables are read from, and outputs written to, this folder
INTERIM_DIR = ROOT / "data" / "interim"

# Each race window is split into this many equal phases (early, middle, late)
N_PHASES = 3

# Variables that are amounts per hour: summarized as a total and a peak hour.
# Every other variable is summarized as mean, min and max.
AMOUNT_VARS = ["precipitation", "rain", "snowfall"]


def add_phase(weather, limit_hours):
    """Label each hour 1..N_PHASES: equal thirds of the race's time limit."""
    # Attach each race's time limit to its hourly rows
    weather = weather.merge(limit_hours, on="raceyear_id", how="left", validate="many_to_one")
    # Each phase lasts one third of the time limit
    phase_length = weather["limit_hours"] / N_PHASES
    # Divide hours since the start by the phase length and round down; +1 makes the phases 1, 2, 3
    phase = np.floor(weather["hours_since_start"] / phase_length) + 1
    # A half-hour start gives an hour just before 0; the last hour lands exactly on the limit
    weather["phase"] = phase.clip(lower=1, upper=N_PHASES).astype(int)
    return weather


def summarize_phases(weather):
    """One row per race: weather summary columns named <variable>_<stat>_p<phase>."""
    # Columns that are labels, not weather variables
    skip = {"raceyear_id", "time", "hours_since_start", "limit_hours", "phase"}
    variables = [col for col in weather.columns if col not in skip]
    # Choose the summary statistics for each variable: totals for amounts, mean/min/max for the rest
    spec = {}
    for var in variables:
        spec[var] = ["sum", "max"] if var in AMOUNT_VARS else ["mean", "min", "max"]
    spec["time"] = ["count"]   # hours in the phase

    # Summarize each race and phase, then spread the phases into separate columns
    summary = weather.groupby(["raceyear_id", "phase"]).agg(spec).unstack("phase")
    # Flatten the column names to <variable>_<stat>_p<phase>, e.g. temperature_2m_max_p1
    summary.columns = [
        f"n_hours_p{phase}" if var == "time" else f"{var}_{stat}_p{phase}"
        for var, stat, phase in summary.columns
    ]
    return summary.reset_index()


if __name__ == "__main__":
    # Hourly weather and the joined edition table (which holds each time limit)
    weather = pd.read_csv(INTERIM_DIR / "weather_hourly.csv")
    editions = pd.read_csv(INTERIM_DIR / "editions_joined.csv")

    # Time limit in hours for each edition
    limit_hours = pd.DataFrame({
        "raceyear_id": editions["raceyear_id"],
        "limit_hours": pd.to_timedelta(editions["time_limit"]).dt.total_seconds() / 3600,
    })

    # Label each hour with its phase, summarize each phase, and save one row per race
    weather = add_phase(weather, limit_hours)
    phases = summarize_phases(weather)
    phases.to_csv(INTERIM_DIR / "weather_phases.csv", index=False)

    # Attach the weather summaries to every runner in each race.
    # Many runners share one race, so this is a many-to-one join
    runners = pd.read_csv(INTERIM_DIR / "runner_results_joined.csv")
    joined = runners.merge(phases, on="raceyear_id", how="left", validate="many_to_one")
    joined.to_csv(INTERIM_DIR / "runner_results_weather.csv", index=False)

    # Checks: table size, no runners lost in the join, no runners without weather, and hours per phase
    n_weather_cols = phases.shape[1] - 1
    print(f"{len(phases)} races x {n_weather_cols} weather columns")
    print(f"Runner rows: {len(runners)} before join, {len(joined)} after")
    no_weather = joined["temperature_2m_mean_p1"].isna().sum()
    print("Runner rows with no weather:", no_weather)
    print("\nHours per phase (min / max across races):")
    for p in range(1, N_PHASES + 1):
        col = phases[f"n_hours_p{p}"]
        print(f"  phase {p}: {col.min()} / {col.max()}")