"""Summarize each race's weather in three phases and join it to the runner table."""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
INTERIM_DIR = ROOT / "data" / "interim"

N_PHASES = 3

# Variables that are amounts per hour: summarized as a total and a peak hour.
# Every other variable is summarized as mean, min and max.
AMOUNT_VARS = ["precipitation", "rain", "snowfall"]


def add_phase(weather, limit_hours):
    """Label each hour 1..N_PHASES: equal thirds of the race's time limit."""
    weather = weather.merge(limit_hours, on="raceyear_id", how="left", validate="many_to_one")
    phase_length = weather["limit_hours"] / N_PHASES
    phase = np.floor(weather["hours_since_start"] / phase_length) + 1
    # A half-hour start gives an hour just before 0; the last hour lands exactly on the limit
    weather["phase"] = phase.clip(lower=1, upper=N_PHASES).astype(int)
    return weather


def summarize_phases(weather):
    """One row per race: weather summary columns named <variable>_<stat>_p<phase>."""
    skip = {"raceyear_id", "time", "hours_since_start", "limit_hours", "phase"}
    variables = [col for col in weather.columns if col not in skip]
    spec = {}
    for var in variables:
        spec[var] = ["sum", "max"] if var in AMOUNT_VARS else ["mean", "min", "max"]
    spec["time"] = ["count"]   # hours in the phase

    summary = weather.groupby(["raceyear_id", "phase"]).agg(spec).unstack("phase")
    summary.columns = [
        f"n_hours_p{phase}" if var == "time" else f"{var}_{stat}_p{phase}"
        for var, stat, phase in summary.columns
    ]
    return summary.reset_index()


if __name__ == "__main__":
    weather = pd.read_csv(INTERIM_DIR / "weather_hourly.csv")
    editions = pd.read_csv(INTERIM_DIR / "editions_joined.csv")

    limit_hours = pd.DataFrame({
        "raceyear_id": editions["raceyear_id"],
        "limit_hours": pd.to_timedelta(editions["time_limit"]).dt.total_seconds() / 3600,
    })

    weather = add_phase(weather, limit_hours)
    phases = summarize_phases(weather)
    phases.to_csv(INTERIM_DIR / "weather_phases.csv", index=False)

    # Many runners share one race, so this is a many-to-one join
    runners = pd.read_csv(INTERIM_DIR / "runner_results_joined.csv")
    joined = runners.merge(phases, on="raceyear_id", how="left", validate="many_to_one")
    joined.to_csv(INTERIM_DIR / "runner_results_weather.csv", index=False)

    n_weather_cols = phases.shape[1] - 1
    print(f"{len(phases)} races x {n_weather_cols} weather columns")
    print(f"Runner rows: {len(runners)} before join, {len(joined)} after")
    no_weather = joined["temperature_2m_mean_p1"].isna().sum()
    print("Runner rows with no weather:", no_weather)
    print("\nHours per phase (min / max across races):")
    for p in range(1, N_PHASES + 1):
        col = phases[f"n_hours_p{p}"]
        print(f"  phase {p}: {col.min()} / {col.max()}")