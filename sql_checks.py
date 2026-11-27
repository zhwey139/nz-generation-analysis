import os
import sqlite3

import matplotlib.pyplot as plt
import pandas as pd

# ---------------------------------------------------------------
# Step 1: reshape the data so one row = one data point, and store it in SQLite
# ---------------------------------------------------------------
df = pd.read_csv("data/202508_Generation_MD.csv")
tp_cols = [f"TP{i}" for i in range(1, 49)]  # August has 48 trading periods per day

# Wide (one row per unit per day, TP1-TP48 across) -> long (one row per unit, day and half hour)
long = df.melt(
    id_vars=["Site_Code", "POC_Code", "Nwk_Code", "Gen_Code", "Fuel_Code", "Tech_Code", "Trading_Date"],
    value_vars=tp_cols,
    var_name="TP",
    value_name="kWh",
)
print("Data points:", len(long))  # 2807 rows x 48 = 134,736

con = sqlite3.connect("generation.db")
long.to_sql("generation", con, if_exists="replace", index=False)


def q(sql, params=()):
    """Run a SQL query and return the single number it gives back."""
    return pd.read_sql(sql, con, params=params).iloc[0, 0]


# ---------------------------------------------------------------
# Step 2: SQL queries on the full month
# ---------------------------------------------------------------
# Query 1: generation by fuel, merging the inconsistent fuel codes
print("\nQuery 1 - generation by fuel (GWh):")
print(pd.read_sql(
    "SELECT CASE Fuel_Code WHEN 'HYD' THEN 'Hydro' WHEN 'GEO' THEN 'Geo' "
    "WHEN 'SOL' THEN 'Solar' WHEN 'ELE' THEN 'Battery' ELSE Fuel_Code END AS Fuel, "
    "SUM(kWh)/1e6 AS GWh FROM generation GROUP BY Fuel ORDER BY GWh DESC", con))

# Query 2: one day, compared with the day before, split by fuel
print("\nQuery 2 - 3 Aug (Sunday) vs 4 Aug (Monday), GWh by fuel:")
two_days = pd.read_sql(
    "SELECT Trading_Date, Fuel_Code, SUM(kWh)/1e6 AS GWh FROM generation "
    "WHERE Trading_Date IN ('2025-08-03', '2025-08-04') GROUP BY Trading_Date, Fuel_Code", con)
print(two_days.pivot(index="Fuel_Code", columns="Trading_Date", values="GWh").round(1))

# Query 3: duplicates, counted at unit-day level (only TP1, so each unit-day is one row)
old_dups = q("SELECT COUNT(*) FROM (SELECT COUNT(*) AS n FROM generation WHERE TP = 'TP1' "
             "GROUP BY POC_Code, Gen_Code, Trading_Date HAVING n > 1)")
new_dups = q("SELECT COUNT(*) FROM (SELECT COUNT(*) AS n FROM generation WHERE TP = 'TP1' "
             "GROUP BY POC_Code, Nwk_Code, Gen_Code, Trading_Date HAVING n > 1)")
print(f"\nQuery 3 - duplicate unit-days: {old_dups} groups without Nwk_Code, {new_dups} with Nwk_Code")

# Query 4: units with fewer than 31 days
print("\nQuery 4 - units with fewer than 31 days:")
print(pd.read_sql(
    "SELECT POC_Code, Gen_Code, Fuel_Code, COUNT(DISTINCT Trading_Date) AS days FROM generation "
    "GROUP BY POC_Code, Gen_Code, Fuel_Code HAVING days < 31", con))

# ---------------------------------------------------------------
# Step 3: simulate the data arriving one day at a time.
# After each day arrives, check ONLY that day with SQL and log any issues.
# ---------------------------------------------------------------
con.execute("DROP TABLE IF EXISTS stream")
con.execute("DROP TABLE IF EXISTS issues")
con.execute("CREATE TABLE issues (Trading_Date TEXT, check_name TEXT, detail TEXT)")

dates = sorted(long["Trading_Date"].unique())
arrived = []  # data points added each day, for the chart
prev = None

print("\nStep 3 - streaming one day at a time:")
for today in dates:
    batch = long[long["Trading_Date"] == today]
    batch.to_sql("stream", con, if_exists="append", index=False)
    arrived.append(len(batch))

    nulls = q("SELECT COUNT(*) FROM stream WHERE Trading_Date = ? AND kWh IS NULL", (today,))
    negs = q("SELECT COUNT(*) FROM stream WHERE Trading_Date = ? AND kWh < 0", (today,))
    dups = q("SELECT COUNT(*) FROM (SELECT COUNT(*) AS n FROM stream WHERE Trading_Date = ? AND TP = 'TP1' "
             "GROUP BY POC_Code, Nwk_Code, Gen_Code HAVING n > 1)", (today,))
    # units seen on earlier days but not today
    gone = q("SELECT COUNT(*) FROM (SELECT DISTINCT POC_Code, Gen_Code FROM stream WHERE Trading_Date < ? "
             "EXCEPT SELECT DISTINCT POC_Code, Gen_Code FROM stream WHERE Trading_Date = ?)", (today, today))
    total = q("SELECT SUM(kWh)/1e6 FROM stream WHERE Trading_Date = ?", (today,))

    found = []
    if nulls > 0:
        found.append(("empty values", f"{nulls} values"))
    if negs > 0:
        found.append(("negative values", f"{negs} values"))
    if dups > 0:
        found.append(("duplicates", f"{dups} groups"))
    if gone > 0:
        found.append(("missing units", f"{gone} units seen before are missing today"))
    if prev is not None and abs(total - prev) / prev > 0.10:
        found.append(("big change", f"{prev:.1f} -> {total:.1f} GWh"))

    for check_name, detail in found:
        con.execute("INSERT INTO issues VALUES (?, ?, ?)", (today, check_name, detail))
    print(today, f"+{len(batch)} data points", f"{total:.1f} GWh", f"{len(found)} issue(s)")
    prev = total

con.commit()
print("Data points in stream table:", q("SELECT COUNT(*) FROM stream"))
print("\nIssues logged:")
issues = pd.read_sql("SELECT * FROM issues", con)
print(issues.to_string())

# ---------------------------------------------------------------
# Step 4: read the database back in chunks (for data too big to load at once)
# ---------------------------------------------------------------
total = 0
n_chunks = 0
for chunk in pd.read_sql("SELECT kWh FROM stream", con, chunksize=10000):
    total += chunk["kWh"].sum()
    n_chunks += 1
print(f"\nStep 4 - read in {n_chunks} chunks, total {total / 1e6:.1f} GWh")

# ---------------------------------------------------------------
# Chart: data points arriving each day, coloured by what the check found
# ---------------------------------------------------------------
flag_type = issues.groupby("Trading_Date")["check_name"].first()
colours = []
for today in dates:
    kind = flag_type.get(today, "")
    if kind == "big change":
        colours.append("#dc3c3d")
    elif kind == "missing units":
        colours.append("#fbb315")
    else:
        colours.append("#9a9a9a")

day_labels = [d[-2:] for d in dates]
fig, ax = plt.subplots(figsize=(12, 5))
ax.bar(day_labels, arrived, color=colours, width=0.8)
ax.set_ylim(0, 5500)
ax.set_title(f"August 2025 data arriving one day at a time ({sum(arrived):,} data points, checked on arrival)")
ax.set_xlabel("Day of August 2025")
ax.set_ylabel("Data points added that day")
ax.spines[["top", "right"]].set_visible(False)
ax.grid(axis="y", color="#e7e7e7")
ax.set_axisbelow(True)
ax.legend(
    handles=[
        plt.Rectangle((0, 0), 1, 1, color="#9a9a9a"),
        plt.Rectangle((0, 0), 1, 1, color="#fbb315"),
        plt.Rectangle((0, 0), 1, 1, color="#dc3c3d"),
    ],
    labels=["No issue", "A unit seen before is missing", "Total changed >10% from previous day"],
    loc="upper left",
    frameon=False,
    ncol=3,
)
plt.tight_layout()
os.makedirs("figures", exist_ok=True)
plt.savefig("figures/streaming_checks.png", dpi=150)
print("Saved figures/streaming_checks.png")

con.close()
