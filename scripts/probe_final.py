import csv
import re
from collections import defaultdict, Counter

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
BHUV = "/home/venkat/Documents/cricnuffy/datasets download/bhuvaneshprasad/extracted"
IJAJ = "/home/venkat/Documents/cricnuffy/datasets download/ijajdatanerd/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"
CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"
DB = "/home/venkat/Documents/cricnuffy/cricket.db"

from rapidfuzz import process, fuzz


def num(x):
    try:
        return float(x)
    except Exception:
        return None


def clean(s):
    return re.sub(r"[^\x00-\x7F]", "", str(s)).strip()


print("=" * 30, "A. tier2 player_id format (join target)")
import sqlite3
con = sqlite3.connect(DB)
rows = con.execute("SELECT DISTINCT player_id FROM tier2_match_innings LIMIT 8").fetchall()
print("tier2 player_id sample:", [r[0] for r in rows])
print("tier2 distinct players:", con.execute("SELECT COUNT(DISTINCT player_id) FROM tier2_match_innings").fetchone()[0])

print("\n" + "=" * 30, "B. jayanthbhansali quality")
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    bowl = list(csv.DictReader(f))
print("formats batting:", Counter(r["Format"] for r in bat))
women = [r for r in bat if r["Name"] in ("Mithali Raj", "Jhulan Goswami", "Ellyse Perry", "S Luus")]
print("known women present in batting:", [(r["Name"], r["Format"]) for r in women] or "NONE")
jt = [r for r in bat if r["Format"] == "Test"]
hs_star = sum(1 for r in jt if "*" in r["HS"])
print("Test rows with '*' in HS:", hs_star)
bad_avg, bad_sr, bad_no, neg = 0, 0, 0, 0
for r in jt:
    inn, no = num(r["Inn"]), num(r["NO"])
    runs, bf, avg, sr = num(r["Runs"]), num(r["BF"]), num(r["Avg"]), num(r["SR"])
    if inn is None or no is None or inn < no:
        bad_no += 1
    if runs is not None and runs < 0:
        neg += 1
    if avg is not None and inn and inn > no:
        if abs(avg - runs / (inn - no)) > 0.05:
            bad_avg += 1
    if sr is not None and bf:
        if abs(sr - 100 * runs / bf) > 0.5:
            bad_sr += 1
print(f"Test batting sanity: Inn<NO={bad_no} negRuns={neg} AvgMismatch={bad_avg} SRMismatch={bad_sr} (of {len(jt)})")

# bowling: matches vs batting matches; 0-wicket avg handling
jb = [r for r in bowl if r["Format"] == "Test"]
bmap = {r["Name"]: r for r in jt}
mm_mismatch = sum(1 for r in jb if r["Name"] in bmap and r["Matches"] != bmap[r["Name"]]["Matches"])
print("Test rows where bowl.Matches != bat.Matches:", mm_mismatch, "of", len(jb))
wk0 = [r for r in jb if r["Wkts"] == "0"]
print("0-wicket bowling rows:", len(wk0), "Avg values:", Counter(r["Avg"] for r in wk0))
# known truths
truth_bowl = {"M Muralitharan": (800, 22.72, 2.47), "SK Warne": (708, 25.41, 2.65),
              "A Kumble": (619, 29.65, 2.69), "JM Anderson": (704, 27.26, 2.99)}
for t, (w, a, e) in truth_bowl.items():
    hit = [r for r in jb if r["Name"] == t]
    print(f"  {t}: stored={hit[0]['Wkts']}/{hit[0]['Avg']}/{hit[0]['Econ']} expected~{w}/{a}/{e}" if hit else f"  {t}: MISSING")

# freshness: recent players
for t in ["Jasprit Bumrah", "Marnus Labuschagne", "Babar Azam"]:
    hit = [r for r in jt if r["Name"] == t]
    print(f"  recent {t}:", hit[0]["Matches"] if hit else "MISSING", "matches")

print("\n" + "=" * 30, "C. bhuvaneshprasad aggregate vs jayanthbhansali")
with open(f"{BHUV}/players_info.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pinfo = {r["player_id"]: clean(r["player_name"]) for r in csv.DictReader(f)}

best = {}
with open(f"{BHUV}/test_Batting_Card.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    for r in csv.DictReader(f):
        key = (r["Match ID"], r["innings"], r["batsman"])
        if key not in best:
            best[key] = r
agg = defaultdict(lambda: {"inn": 0, "no": 0, "runs": 0, "bf": 0, "hs": 0, "f": 0, "s": 0, "m": set()})
for (mid, inn, bat), r in best.items():
    if r["wicketType"] == "DNB" or (not r["runs"] and not r["balls"]):
        continue
    a = agg[bat]
    runs, balls = int(num(r["runs"]) or 0), int(num(r["balls"]) or 0)
    a["inn"] += 1
    a["no"] += 1 if r["isOut"] == "False" else 0
    a["runs"] += runs
    a["bf"] += balls
    a["hs"] = max(a["hs"], runs)
    a["f"] += int(num(r["fours"]) or 0)
    a["s"] += int(num(r["sixes"]) or 0)
    a["m"].add(mid)

# map bhuvanesh full names -> jayanth names via fuzzy
bhu_names = {pid: n for pid, n in pinfo.items()}
jay_names = [r["Name"] for r in jt]
matched, runs_ok, inn_ok, bf_ok, mismatch_examples = 0, 0, 0, 0, []
for pid, a in agg.items():
    n = bhu_names.get(pid)
    if not n:
        continue
    res = process.extractOne(n, jay_names, scorer=fuzz.token_sort_ratio)
    if not res or res[1] < 92:
        continue
    jn = res[0]
    jrow = bmap[jn]
    matched += 1
    rok = abs(a["runs"] - num(jrow["Runs"])) <= 1
    iok = a["inn"] == int(num(jrow["Inn"]))
    bok = a["bf"] == int(num(jrow["BF"]))
    runs_ok += rok; inn_ok += iok; bf_ok += bok
    if not (rok and iok and bok) and len(mismatch_examples) < 8:
        mismatch_examples.append((jn, f"bhu: inn={a['inn']} runs={a['runs']} bf={a['bf']} m={len(a['m'])}",
                                  f"jay: inn={jrow['Inn']} runs={jrow['Runs']} bf={jrow['BF']} m={jrow['Matches']}"))
print(f"players matched (fuzzy>=92): {matched} of {len(agg)} aggregated / {len(jay_names)} jayanth")
print(f"exact agreement: runs={runs_ok} ({runs_ok/max(matched,1)*100:.1f}%) innings={inn_ok} ({inn_ok/max(matched,1)*100:.1f}%) balls={bf_ok} ({bf_ok/max(matched,1)*100:.1f}%)")
print("mismatch examples (expected: small deltas only for 2024-active players):")
for m in mismatch_examples:
    print("   ", m)

print("\n" + "=" * 30, "D. jayanth vs veeralakrishna bowling join")
with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr_rows = list(csv.DictReader(f))
vr_names = [clean(re.sub(r"\s*\(.*?\)", "", r["Player"])) for r in vr_rows]
vr_names = [n for n in vr_names if n]
vr_map = {}
for r, n in zip(vr_rows, vr_names):
    if n not in vr_map:
        vr_map[n] = r
hits, wk_same, mat_same, ex = 0, 0, 0, []
for r in jb:
    res = process.extractOne(r["Name"], list(vr_map.keys()), scorer=fuzz.token_sort_ratio)
    if not res or res[1] < 88:
        continue
    hits += 1
    v = vr_map[res[0]]
    if int(num(r["Wkts"]) or 0) == int(num(v["Wkts"]) or 0):
        wk_same += 1
    if r["Matches"] == v["Mat"]:
        mat_same += 1
    elif len(ex) < 6:
        ex.append((r["Name"], r["Matches"], r["Wkts"], res[0], v["Mat"], v["Wkts"], res[1]))
print(f"jayanth Test bowlers matched to veeralakrishna: {hits} of {len(jb)}")
print(f"wkts equal: {wk_same}/{hits}  matches equal: {mat_same}/{hits}")
print("match-count diffs (veeralakrishna stops Jan 2020; jayanth is 2024 -> expect jay >= vr):")
for e in ex:
    print("   ", e)

print("\n" + "=" * 30, "E. ijajdatanerd characterization")
with open(f"{IJAJ}/all_players.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pl = list(csv.DictReader(f))
with open(f"{IJAJ}/TEST_batting.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    tb = list(csv.DictReader(f))
with open(f"{IJAJ}/country.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    ctry = {r["id"]: r["country"] for r in csv.DictReader(f)}
cids = Counter(p["country_id"] for p in pl)
print("players:", len(pl), "countries:", {ctry.get(k, k): v for k, v in cids.items()})
print("TEST_batting rows:", len(tb))
spans = [r["span"] for r in tb]
starts = sorted(set(int(s.split("-")[0]) for s in spans if s))
print("Test span years:", starts[0], "-", starts[-1])
maxm = max(int(r["matches"]) for r in tb)
print("max matches in TEST_batting:", maxm, "(full-history players have 100-300+)")
roles = Counter(p["playing_role"] for p in pl)
print("roles:", dict(roles))
