import csv
import re
from collections import defaultdict, Counter

CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"
JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"


def num(x):
    try:
        return float(x)
    except Exception:
        return None


# ---------- cclayford: proper aggregation using numeric columns ----------
agg = defaultdict(lambda: {"inn": 0, "no": 0, "runs": 0, "bf": 0, "hs": 0, "f50": 0, "f100": 0,
                           "fours": 0, "sixes": 0, "dates": set()})
seen_global = set()
for fn in ["Men Test Player Innings Stats - 19th Century.csv",
           "Men Test Player Innings Stats - 20th Century.csv",
           "Men Test Player Innings Stats - 21st Century.csv"]:
    with open(f"{CCL}/{fn}", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            p = r["Innings Player"]
            key = (p, r["Innings Date"], r["Innings Number"], r["Opposition"], r["Ground"])
            if key in seen_global:
                continue
            seen_global.add(key)
            if not r["Innings Batted Flag"]:
                continue  # did not bat
            a = agg[p]
            runs = num(r["Innings Runs Scored Num"]) or 0
            a["inn"] += 1
            a["no"] += int(r["Innings Not Out Flag"])
            a["runs"] += runs
            a["bf"] += num(r["Innings Balls Faced"]) or 0
            a["fours"] += num(r["Innings Boundary Fours"]) or 0
            a["sixes"] += num(r["Innings Boundary Sixes"]) or 0
            a["f50"] += int(r["50's"])
            a["f100"] += int(r["100's"])
            a["hs"] = max(a["hs"], runs)
            a["dates"].add(r["Innings Date"])

print("cclayford aggregated: distinct players:", len(agg))
alldates = sorted(d for a in agg.values() for d in a["dates"])
print("date range:", alldates[0], "->", alldates[-1])

# reference truths
truth = {
    "SR Tendulkar": dict(inn=329, no=33, runs=15921, bf=29437, hs=248, f100=51, f50=68, fours=2058, mat=200),
    "AN Cook": dict(inn=292, no=16, runs=11181, bf=26562, hs=294, f100=33, f50=57, fours=1442, mat=161),
    "RT Ponting": dict(inn=302, no=29, runs=11649, bf=22782, hs=257, f100=41, f50=62, fours=1509, mat=168),
    "JE Root": dict(inn=172, no=12, runs=6651, bf=13931, hs=254, f100=17, f50=48, fours=856, mat=92),
    "BA Stokes": dict(inn=120, no=4, runs=3729, bf=6905, hs=258, f100=9, f50=21, fours=502, mat=63),
}
print("\n=== cclayford aggregated vs known truths ===")
ok_all = True
for p, t in truth.items():
    a = agg.get(p)
    if not a:
        print(f"  {p}: MISSING")
        ok_all = False
        continue
    checks = {
        "inn": a["inn"] == t["inn"], "no": a["no"] == t["no"], "runs": a["runs"] == t["runs"],
        "bf": a["bf"] == t["bf"], "hs": a["hs"] == t["hs"], "f100": a["f100"] == t["f100"],
        "f50": a["f50"] == t["f50"], "fours": a["fours"] == t["fours"],
        "mat(dates)": len(a["dates"]) == t["mat"],
    }
    bad = [k for k, v in checks.items() if not v]
    ok_all &= not bad
    print(f"  {p}: {'ALL MATCH' if not bad else 'MISMATCH: ' + str(bad)}"
          f"  (inn={a['inn']} runs={a['runs']} bf={a['bf']} hs={a['hs']} dates={len(a['dates'])})")

# ---------- compare whole cclayford aggregate vs jayanth career table ----------
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    jt = {r["Name"]: r for r in csv.DictReader(f) if r["Format"] == "Test"}

from rapidfuzz import process, fuzz
ccl_names = list(agg.keys())
print("\n=== cclayford aggregate vs jayanthbhansali (fuzzy name join >=92) ===")
exact_runs = exact_inn = exact_bf = exact_hs = n = 0
diffs = []
for jn, jr in jt.items():
    res = process.extractOne(jn, ccl_names, scorer=fuzz.token_sort_ratio)
    if not res or res[1] < 92:
        continue
    a = agg[res[0]]
    n += 1
    er = abs(a["runs"] - float(jr["Runs"])) <= 1
    ei = a["inn"] == int(jr["Inn"])
    eb = a["bf"] == float(jr["BF"])
    eh = a["hs"] == float(jr["HS"])
    exact_runs += er; exact_inn += ei; exact_bf += eb; exact_hs += eh
    if not (er and ei and eb):
        diffs.append((jn, res[0], a["runs"], jr["Runs"], a["inn"], jr["Inn"], a["bf"], jr["BF"]))
print(f"matched {n} of {len(jt)} jayanth Test players")
print(f"exact runs: {exact_runs}/{n}  innings: {exact_inn}/{n}  balls: {exact_bf}/{n}  HS: {exact_hs}/{n}")
print("first mismatches (ccl_runs, jay_runs, ccl_inn, jay_inn, ccl_bf, jay_bf):")
for d in diffs[:10]:
    print("   ", d)

# women check in cclayford
print("\n=== cclayford women's Test files ===")
for fn in ["Women Test Player Innings Stats - 20th Century.csv", "Women Test Player Innings Stats - 21st Century.csv"]:
    with open(f"{CCL}/{fn}", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    names = {r["Innings Player"] for r in rows}
    print(f"  {fn}: {len(rows)} rows, {len(names)} players, sample: {sorted(names)[:4]}")
