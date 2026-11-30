import csv
import re
from collections import defaultdict

CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"
BHUV = "/home/venkat/Documents/cricnuffy/datasets download/bhuvaneshprasad/extracted"
JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"


def num(x):
    try:
        return float(x)
    except Exception:
        return 0.0


# ---------- jayanthbhansali: the reference career table ----------
jay = {}
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        if r["Format"] == "Test":
            jay.setdefault(r["Name"], {})["bat"] = r
with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        if r["Format"] == "Test":
            jay.setdefault(r["Name"], {})["bowl"] = r

TESTS = ["Sachin Tendulkar", "AN Cook", "M Muralitharan", "JM Anderson", "BA Stokes", "JE Root", "RT Ponting", "SCG MacGill"]

print("=== jayanthbhansali reference (Test) ===")
for t in TESTS:
    b = jay.get(t, {}).get("bat")
    wl = jay.get(t, {}).get("bowl")
    if b:
        print(f"{t}: Mat={b['Matches']} Inn={b['Inn']} NO={b['NO']} R={b['Runs']} HS={b['HS']} BF={b['BF']} 100={b['100']} 50={b['50']}")
    if wl:
        print(f"   bowl: Mat={wl['Matches']} Wkts={wl['Wkts']} Avg={wl['Avg']} Econ={wl['Econ']}")

# ---------- cclayford: dedupe by (player, date, innings number) then aggregate ----------
def aggregate_cclayford(target_names):
    agg = defaultdict(lambda: {"innings": 0, "no": 0, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "dates": set(), "hs": 0, "50": 0, "100": 0})
    for fn in ["Men Test Player Innings Stats - 19th Century.csv",
               "Men Test Player Innings Stats - 20th Century.csv",
               "Men Test Player Innings Stats - 21st Century.csv"]:
        seen = set()
        with open(f"{CCL}/{fn}", newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                p = r["Innings Player"]
                if p not in target_names:
                    continue
                key = (p, r["Innings Date"], r["Innings Number"], r["Opposition"], r["Ground"])
                if key in seen:
                    continue
                seen.add(key)
                if not r["Innings Batted Flag"]:
                    continue  # did not bat
                a = agg[p]
                a["innings"] += 1
                a["no"] += int(r["Innings Not Out Flag"])
                runs = num(r["Innings Runs Scored"])
                a["runs"] += runs
                a["balls"] += num(r["Innings Balls Faced"])
                a["fours"] += num(r["Innings Boundary Fours"])
                a["sixes"] += num(r["Innings Boundary Sixes"])
                a["dates"].add(r["Innings Date"])
                a["hs"] = max(a["hs"], runs)
                a["50"] += int(r["50's"])
                a["100"] += int(r["100's"])
    return agg

# map jay full names to cclayford initials names manually for the test set
ccl_name = {
    "Sachin Tendulkar": "SR Tendulkar",
    "AN Cook": "AN Cook",
    "M Muralitharan": "M Muralitharan",
    "JM Anderson": "JM Anderson",
    "BA Stokes": "BA Stokes",
    "JE Root": "JE Root",
    "RT Ponting": "RT Ponting",
    "SCG MacGill": "SCG MacGill",
}
targets = set(ccl_name.values())
ccl = aggregate_cclayford(targets)

print("\n=== cclayford aggregated (dedupe by player+date+innings+opp+ground) ===")
for full, ini in ccl_name.items():
    a = ccl.get(ini)
    if not a:
        print(f"{full}: NOT FOUND")
        continue
    print(f"{full}: Inn={a['innings']} NO={a['no']} R={a['runs']} BF={a['balls']} SR={100*a['runs']/a['balls'] if a['balls'] else 0:.2f} HS={a['hs']} 100={a['100']} 50={a['50']} 4s={a['fours']} dates={len(a['dates'])}")

# ---------- bhuvaneshprasad: dedupe by (match, innings, player) + DNB filter ----------
def num0(x):
    try:
        return float(x)
    except Exception:
        return 0.0

with open(f"{BHUV}/players_info.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pinfo = {r["player_id"]: r["player_name"] for r in csv.DictReader(f)}

name2id = {}
for pid, n in pinfo.items():
    name2id.setdefault(n, pid)

def aggregate_bhuvanesh(target_ids):
    best = {}
    with open(f"{BHUV}/test_Batting_Card.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            if r["batsman"] not in target_ids:
                continue
            key = (r["Match ID"], r["innings"], r["batsman"])
            if key not in best:
                best[key] = r
    agg = defaultdict(lambda: {"innings": 0, "no": 0, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "matches": set(), "hs": 0, "50": 0, "100": 0})
    for (mid, inn, bat), r in best.items():
        if r["wicketType"] == "DNB" or (not r["runs"] and not r["balls"]):
            continue
        a = agg[bat]
        a["innings"] += 1
        a["no"] += 1 if r["isOut"] == "False" else 0
        runs = int(num0(r["runs"]))
        a["runs"] += runs
        a["balls"] += int(num0(r["balls"]))
        a["fours"] += int(num0(r["fours"]))
        a["sixes"] += int(num0(r["sixes"]))
        a["matches"].add(mid)
        a["hs"] = max(a["hs"], runs)
        a["50"] += 1 if 50 <= runs < 100 else 0
        a["100"] += 1 if runs >= 100 else 0
    return agg

bhu_targets = {}
for full in TESTS:
    pid = name2id.get(full)
    if pid:
        bhu_targets[pid] = full
print("\n=== bhuvaneshprasad aggregated (dedupe + DNB filter) ===")
bhu = aggregate_bhuvanesh(set(bhu_targets))
for pid, full in bhu_targets.items():
    a = bhu.get(pid)
    if not a:
        print(f"{full}: NOT FOUND")
        continue
    print(f"{full}: Inn={a['innings']} NO={a['no']} R={a['runs']} BF={a['balls']} SR={100*a['runs']/a['balls'] if a['balls'] else 0:.2f} HS={a['hs']} 100={a['100']} 50={a['50']} 4s={a['fours']} matches={len(a['matches'])}")
