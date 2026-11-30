import csv
import re
import sqlite3
from collections import Counter

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
DB = "/home/venkat/Documents/cricnuffy/cricket.db"

con = sqlite3.connect(DB)
tier2_ids = {r[0] for r in con.execute("SELECT DISTINCT player_id FROM tier2_match_innings")}
print("tier2 distinct player_ids:", len(tier2_ids))

with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
jt = [r for r in bat if r["Format"] == "Test"]
jay_names = {r["Name"] for r in jt}
print("jayanth Test batting distinct names:", len(jay_names))

exact = jay_names & tier2_ids
print("exact name overlap with tier2 player_id:", len(exact))

# fuzzy for the rest
from rapidfuzz import process, fuzz
rest = jay_names - tier2_ids
fuzzy_hit = 0
fuzzy_ex = []
for n in rest:
    res = process.extractOne(n, tier2_ids, scorer=fuzz.token_sort_ratio)
    if res and res[1] >= 90:
        fuzzy_hit += 1
        if len(fuzzy_ex) < 8:
            fuzzy_ex.append((n, res[0], res[1]))
print(f"of {len(rest)} non-exact, fuzzy>=90 matches: {fuzzy_hit}")
print("fuzzy examples:", fuzzy_ex)

# women anywhere in jayanth?
women_hits = [r["Name"] for r in bat if r["Name"] in
              ("Mithali Raj", "Jhulan Goswami", "Ellyse Perry", "S Taylor", "H Tucker", "Stafanie Taylor")]
print("known women cricketers in jayanth batting (all formats):", women_hits or "NONE")

# how many jayanth Test names look like they'd become historical_ (not in tier2 at all)
no_match = len(rest) - fuzzy_hit
print(f"jayanth Test players with NO tier2 match (exact+fuzzy): {no_match} -> would become historical_<slug>")

# duplicate names list (the 18 collisions)
names = Counter(r["Name"] for r in jt)
dupes = {n: c for n, c in names.items() if c > 1}
print("duplicate-name collisions to resolve:", len(dupes))
print(sorted(dupes))

# also check: are any jayanth names in the veeralakrishna-only set (pure bowlers)?
with open("/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr = list(csv.DictReader(f))
vr_names = {re.sub(r"\s*\(.*?\)", "", r["Player"]).strip() for r in vr}
print("\nveeralakrishna distinct names:", len(vr_names))
# jayanth full names vs vr initials - just count surname-token overlaps as sanity
same_last = sum(1 for n in jay_names if n.split()[-1].lower() in {v.split()[-1].lower() for v in vr_names})
print("jayanth Test names sharing a surname with some veeralakrishna player:", same_last)
