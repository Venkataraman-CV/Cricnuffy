import csv
import re
from collections import Counter, defaultdict

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"
IJAJ = "/home/venkat/Documents/cricnuffy/datasets download/ijajdatanerd/extracted"

from rapidfuzz import process, fuzz


def num(x):
    try:
        return float(x)
    except Exception:
        return None


def clean(s):
    return re.sub(r"[^\x00-\x7F]", "", str(s)).strip()


with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    bowl = list(csv.DictReader(f))
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
jb = [r for r in bowl if r["Format"] == "Test"]
jt = [r for r in bat if r["Format"] == "Test"]
bmap = {r["Name"]: r for r in jt}

print("=== SR mismatch investigation (321 rows) ===")
bad_sr = []
for r in jt:
    runs, bf, sr = num(r["Runs"]), num(r["BF"]), num(r["SR"])
    if sr is not None and bf:
        if abs(sr - 100 * runs / bf) > 0.5:
            bad_sr.append((r["Name"], runs, bf, sr, round(100 * runs / bf, 2)))
print("count:", len(bad_sr))
for b in bad_sr[:12]:
    print("  ", b)
# Is stored SR perhaps runs/balls*100 with different BF? or rounded? check deltas
deltas = [b[3] - b[4] for b in bad_sr]
print("delta range:", min(deltas), max(deltas))

print("\n=== 0-wicket bowling rows: is it really 0 wickets or missing data? ===")
z = [r for r in jb if r["Wkts"] == "0"]
print("0-wkts rows:", len(z))
print("sample:", [{k: r[k] for k in ['Name', 'Matches', 'B', 'Runs', 'Wkts', 'Avg', 'Econ']} for r in z[:5]])
# bowlers with 0 wickets but balls bowled > 0?
z2 = [r for r in z if num(r["B"]) and num(r["B"]) > 0]
print("0-wkts with B>0:", len(z2), "sample:", [(r["Name"], r["B"], r["Econ"]) for r in z2[:5]])
# bowlers with 0 wickets and B empty?
z3 = [r for r in z if not r["B"].strip()]
print("0-wkts with empty B:", len(z3), "sample:", [(r["Name"], r["Matches"]) for r in z3[:5]])

print("\n=== Jayanth name format: how many initials-style vs full names? ===")
initials = [r["Name"] for r in jt if re.match(r"^[A-Z]{1,3} [A-Z]", r["Name"])]
print("initials-style names in Test batting:", len(initials), "of", len(jt))
print("samples:", initials[:10])

print("\n=== Join rate analysis: jayanth vs veeralakrishna ===")
with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr_rows = list(csv.DictReader(f))
vr_names = [clean(re.sub(r"\s*\(.*?\)", "", r["Player"])) for r in vr_rows]
vr_names = [n for n in vr_names if n]
vr_map = {}
for r, n in zip(vr_rows, vr_names):
    if n not in vr_map:
        vr_map[n] = r

hits = sum(1 for r in jb if process.extractOne(r["Name"], list(vr_map.keys()), scorer=fuzz.token_sort_ratio) and
           process.extractOne(r["Name"], list(vr_map.keys()), scorer=fuzz.token_sort_ratio)[1] >= 88)
print("bowlers matched:", hits, "of", len(jb))
# who fails? sample unmatched
unmatched = []
for r in jb:
    res = process.extractOne(r["Name"], list(vr_map.keys()), scorer=fuzz.token_sort_ratio)
    if not res or res[1] < 88:
        unmatched.append((r["Name"], res[0] if res else None, res[1] if res else None))
print("unmatched sample:")
for u in unmatched[:15]:
    print("  ", u)

print("\n=== ijajdatanerd: is it really career or recent-window? ===")
with open(f"{IJAJ}/TEST_batting.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    tb = list(csv.DictReader(f))
with open(f"{IJAJ}/all_players.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pl = {r["id"]: r["name"] for r in csv.DictReader(f)}
print("rows:", len(tb), "distinct players:", len(set(r["id"] for r in tb)))
# Check a famous name if present
for t in ["Virat Kohli", "Sachin Tendulkar", "Joe Root", "Babar Azam", "Shakib Al Hasan"]:
    hit = [(r["span"], r["matches"], r["runs"]) for r in tb if pl.get(r["id"], "").lower() == t.lower()]
    print(f"  {t}: {hit if hit else 'ABSENT'}")
# distribution of matches
mm = [int(r["matches"]) for r in tb]
print("matches distribution:", Counter(m // 10 * 10 for m in mm).most_common(8))
