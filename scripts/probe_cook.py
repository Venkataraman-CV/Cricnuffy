import csv
from collections import defaultdict, Counter

CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"

def num(x):
    try:
        return float(x)
    except Exception:
        return None

rows = []
for fn in ["Men Test Player Innings Stats - 19th Century.csv",
           "Men Test Player Innings Stats - 20th Century.csv",
           "Men Test Player Innings Stats - 21st Century.csv"]:
    with open(f"{CCL}/{fn}", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["Innings Player"] == "AN Cook":
                rows.append(r)

print("total AN Cook rows:", len(rows))

# group by (date, innings number)
g = defaultdict(list)
for r in rows:
    g[(r["Innings Date"], r["Innings Number"])].append(r)

multi = {k: v for k, v in g.items() if len(v) > 1}
print("groups with >1 row:", len(multi))
# show a few multi-row groups in detail
for k, v in list(multi.items())[:6]:
    print("group", k)
    for r in v:
        print("   runs=", repr(r["Innings Runs Scored"]), "num=", repr(r["Innings Runs Scored Num"]),
              "balls=", repr(r["Innings Balls Faced"]), "opp=", r["Opposition"], "ground=", r["Ground"],
              "batted=", r["Innings Batted Flag"], "notout=", r["Innings Not Out Flag"])

# hypothesis: duplicates where balls empty
sus = []
for k, v in g.items():
    runs_vals = {r["Innings Runs Scored Num"] for r in v}
    ball_vals = {r["Innings Balls Faced"] for r in v}
    if len(v) > 1 and (len(runs_vals) > 1 or len(ball_vals) > 1):
        sus.append((k, v))
print("\ngroups with CONFLICTING runs/balls:", len(sus))
for k, v in sus[:5]:
    print("  ", k)
    for r in v:
        print("     runs=", repr(r["Innings Runs Scored Num"]), "balls=", repr(r["Innings Balls Faced"]),
              "opp=", r["Opposition"], "ground=", r["Ground"])

# total runs with current dedup (first occurrence)
seen = set()
tot_runs = 0.0
tot_balls = 0.0
tot_inn = 0
for r in rows:
    key = (r["Innings Player"], r["Innings Date"], r["Innings Number"], r["Opposition"], r["Ground"])
    if key in seen:
        continue
    seen.add(key)
    if not r["Innings Batted Flag"]:
        continue
    tot_inn += 1
    tot_runs += num(r["Innings Runs Scored Num"]) or 0
    tot_balls += num(r["Innings Balls Faced"]) or 0
print("\ncurrent dedup: inn=", tot_inn, "runs=", tot_runs, "balls=", tot_balls)

# what if we dedupe by (date, innings number) ONLY (ignore opp/ground)?
seen2 = set()
tot_runs2 = 0.0
tot_inn2 = 0
for r in rows:
    key = (r["Innings Date"], r["Innings Number"])
    if key in seen2:
        continue
    seen2.add(key)
    if not r["Innings Batted Flag"]:
        continue
    tot_inn2 += 1
    tot_runs2 += num(r["Innings Runs Scored Num"]) or 0
print("dedupe by (date,innings#) only: inn=", tot_inn2, "runs=", tot_runs2, " (truth: 292 inn, 11181 runs)")
