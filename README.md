# NZ Electricity Generation Data Analysis

Python analysis of New Zealand half-hourly grid generation data from the Electricity Authority (EMI).

**Status: work in progress**

## New: SQL and a day-by-day streaming simulation (`sql_checks.py`)
I stored the August data in a SQLite database (one row = one half-hour value = one data point, 134,736 in total), then simulated the data arriving one day at a time. After each day arrives, SQL checks only that day's new data, and any issues are written to an `issues` table in the database. Finally, pandas reads the database back in chunks, as you would for data too big to load at once.

This is a small simulation, not a real-time stream: the whole month already exists and is fed in one day at a time.

![Data arriving one day at a time](figures/streaming_checks.png)

**SQL queries (question → result → what it shows)**
1. Generation by fuel, using `GROUP BY` and `CASE` to merge inconsistent codes → about 3,914 GWh, hydro 58% → `GEO`, `SOL`, `HYD` and `ELE` must be merged first. The `HYD` unit recorded zero all month.
2. Why did 4 August (Monday) jump 15% from 3 August (Sunday)? Using `WHERE ... IN` → hydro +10.1 GWh, gas +3.7, coal +2.7 → most of the jump was hydro and gas, but about 15% of it was a coal unit that had no data at all on 1–3 August.
3. Duplicates, counted per unit per day (`HAVING n > 1`) → 124 groups (248 rows) without `Nwk_Code`, 0 with it → not true duplicates, but the same unit recorded under two network codes.
4. Units with fewer than 31 days (`COUNT(DISTINCT ...)`) → 4 units, same as `checks.py`.

**Streaming checks, run on each new day:** empty values, negative values, duplicates, units seen before but missing today, and a total that changed more than 10% from the previous day. Result: 21 issues logged (4 August big change, 20 days with a missing unit).

**What I learned**
- Checking only the new data each day avoids re-reading everything as the dataset grows. Reading in chunks gave the same total (3,914 GWh) as reading it all at once.
- A day-by-day check can only spot a unit that **disappears**. It cannot spot a unit that never arrived, because it doesn't know the unit should exist. Of the 45 missing unit-days, the stream caught 20; the other 25 were at the start of the month (e.g. Kawerau TOPP2 first appears on 22 August). A real system needs a list of expected units, or a full check at the end.
- A flag is not always a real change: part of the 4 August jump was missing data, not more generation.

## Background
In a tutorial for my Energy Economic Analyses course at Victoria University of Wellington, I analysed one day of half-hourly generation data (22 August 2025) in Excel. This project extends that to the full month of August 2025 using Python, with data checks and visualisation.

## Data
- Source: Electricity Authority EMI, Generation output (`202508_Generation_MD.csv`)
- One row per generating unit per day; columns TP1–TP50 are half-hour trading periods (kWh)
- 2,807 rows, 31 days

## What `explore.py` does
1. Reads the CSV with pandas
2. Checks fuel labels and finds inconsistent codes (`HYD` vs `Hydro`, `GEO` vs `Geo`, `SOL` vs `Solar`). Each was checked against `Tech_Code` before merging. `ELE` units are batteries (`Tech_Code` = `BAT`), grouped as Battery
3. Sums TP1–TP50 to get daily generation per unit, then totals by date and fuel type (GWh)
4. Plots a stacked area chart (PNG) and an interactive version with plotly (HTML)

## What `checks.py` does
Processes the data in daily batches and runs automatic checks:
1. Duplicate records (same connection point, network, unit and day): 0
2. Missing half-hour values (TP1–TP48): 0
3. Negative values: 0
4. Units with fewer than 31 days of records: 4 (Highbank 30, Huntly coal 24, Huntly P40 gas 15, Kawerau TOPP2 10)
5. Daily total compared with the previous day, flagged if it changes by more than 10%: 1 flag (4 August, a Monday after the weekend. The SQL check later showed part of this jump was a coal unit with no data on 1–3 August)

## Result
![Daily generation by fuel type](figures/daily_generation_by_fuel.png)

**Interactive version:** [open the interactive chart](https://zhwey139.github.io/nz-generation-analysis/figures/daily_generation_by_fuel.html) (hover for daily values, click the legend to show or hide fuel types)

August 2025 total: about 3,914 GWh (about 126 GWh per day). Hydro 58%, geothermal 22%, gas 11%, wind 7%, coal 2%.

## Data issues found
- Inconsistent fuel codes (fixed as above)
- 4 units have fewer than 31 days of records. This may be because they were not running on those days (e.g. Huntly units are often used only when needed), so they are flagged rather than changed
- My first duplicate check found 248 rows. On checking, these were 4 plants recorded under two network codes at the same connection point, with different values (one often zero), so they are not true duplicates. I added `Nwk_Code` to the check
- Diesel and wood units recorded zero generation all month

## Next steps
- [x] Process the data in daily batches
- [x] Automatic checks: duplicates, missing values, negative values, units with missing days, large day-to-day changes
- [ ] Check for sudden jumps within each unit's half-hourly data
- [ ] Evening peak (TP43) comparison across the month
- [ ] Add more months
- [x] Interactive chart (plotly, published with GitHub Pages)
- [ ] Interactive dashboard

## How to run
```
pip install pandas matplotlib plotly
python3 explore.py
python3 checks.py
python3 sql_checks.py   # creates generation.db (not uploaded, about 17 MB)
```