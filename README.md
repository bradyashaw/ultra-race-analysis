# Ultra Marathon Race Analysis

DSAI/STAT 5060 final project by Jayden Gardner and Brady Shaw (December 2026).

We predict whether a finisher of a 100-mile ultramarathon completes the race within 80% of its time limit, using the runner, the course, and the weather. The dataset is built from three sources: runner results from the ITRA API, course details gathered by hand, and hourly weather from Open-Meteo.

**Main result:** Gradient boosting predicts individual runners better than a course-average baseline (AUC 0.696 vs 0.611). Course characteristics drive the gain, and weather added no measurable value in this data (only 50 race editions). See the final report for the full write-up.

## Data

| Source | What it provides |
| --- | --- |
| [ITRA](https://itra.run) API | Race and edition details, and one result row per runner (sex, age group, finish time) |
| Hand-gathered course data (`data/manual/`) | Time limit, start time, number of aid stations, elevation loss |
| [Open-Meteo](https://open-meteo.com) Historical Weather API | Hourly weather at each race's start location (ERA5 reanalysis, CC BY 4.0) |

The final dataset has 11,000 finishers from 50 race editions (2015 to 2026) on 11 courses. An *edition* is one running of a race in a given year. Races with a time limit over 50 hours are excluded.

## Repository layout

```
data/
  raw/          raw ITRA and weather JSON (not committed)
  manual/       hand-gathered course details (CSV)
  interim/      joined tables before cleaning
  processed/    cleaned finisher table used for modeling
src/ultra_race/
  build_table.py            merge ITRA search, race-year and results JSON into one table
  check_details.py          checks on the merged table
  join_manual.py            join hand-gathered course data (event name + date)
  pull_weather.py           download hourly weather from Open-Meteo
  build_weather_table.py    combine weather into one hourly table
  build_phase_features.py   split each race window into 3 phases and summarize
  clean_data.py             cleaning steps (see note below)
  clean.ipynb               cleaning notebook (source of truth for the final cleaning steps)
  explore.ipynb             exploratory data analysis and figures
  model.ipynb               modeling, evaluation, and figures
```

Adjust the paths above if your folders differ.

## How to reproduce

1. Install the requirements (Python 3.12): `pandas`, `numpy`, `scikit-learn`, `matplotlib`, and `requests`.
2. Collect the data. The ITRA API needs an account, and credentials are not included in this repository. Raw data is not committed, so re-running the pull steps requires your own access.
3. Run the pipeline from `src/ultra_race/` in this order:
   1. `build_table.py`
   2. `check_details.py`
   3. `join_manual.py`
   4. `pull_weather.py`
   5. `build_weather_table.py`
   6. `build_phase_features.py`
4. Open `clean.ipynb` and use **Restart and Run All**. It writes the cleaned table to `data/processed/runner_results_clean.csv`. Read it with `parse_dates=["race_date"]`.
5. Open `model.ipynb` and use **Restart and Run All**. Running cells out of order can fail because later cells add columns to the table.

## Methods in brief

- **Target:** a finisher is "fast" if their finish time is at most 0.8 times the race's time limit (34.4% of finishers).
- **Features (32):** sex and age-group midpoint; distance, elevation gain and loss, aid stations, time limit, start hour; and weather (temperature high and low, humidity, dew point, precipitation, wind, cloud cover, solar radiation) for the early, middle and late third of each race.
- **Models:** logistic regression and gradient boosting, compared with a course-average baseline. Hyperparameters were fixed in advance, not tuned.
- **Evaluation:** 5-fold cross-validation grouped by race edition, so runners from one edition never appear in both training and test data. Metrics are AUC, log loss, and the average error in predicted fast share per edition.

## Outputs

- `pred_vs_actual.png`: predicted versus actual fast share per edition
- `feature_importance.png`: top 15 features in the boosting model
- Final report: `STAT5060_Final_Report.pdf`

## Data sources and licenses

- Runner and race data: International Trail Running Association (ITRA), https://itra.run
- Weather: Open-Meteo.com Historical Weather API, licensed CC BY 4.0, https://open-meteo.com
- Course details were collected by hand from individual race profiles.