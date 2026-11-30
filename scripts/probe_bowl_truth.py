import csv
import re
from collections import Counter

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"


def num(x):
    try:
        return float(x)
    except Exception:
        return None


with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    bowl = list(csv.DictReader(f))
jb = [r for r in bowl if r["Format"] == "Test"]
bmap = {r["Name"]: r for r in jb}

print("=== jayanthbhansali Test bowling vs known career truths ===")
truth = {
    "Muthiah Muralidaran": (800, 22.72, 2.47),
    "Shane Warne": (708, 25.41, 2.65),
    "Anil Kumble": (619, 29.65, 2.69),
    "James Anderson": (704, 27.26, 2.99),
    "Glenn McGrath": (563, 21.64, 2.49),
    "Courtney Walsh": (519, 24.44, 2.50),
    "Wasim Akram": (414, 23.62, 2.40),
    "Muttiah Muralitharan": (800, 22.72, 2.47),
}
for t, (w, a, e) in truth.items():
    hit = bmap.get(t)
    if hit:
        print(f"  {t}: stored Wkts={hit['Wkts']} Avg={hit['Avg']} Econ={hit['Econ']}  | expected ~{w}/{a}/{e}")
    else:
        # try to find by surname
        cands = [n for n in bmap if n.split()[-1].lower() == t.split()[-1].lower()]
        print(f"  {t}: NOT FOUND by exact name; surname cands: {cands}")

print("\n=== 16 rows where bowl.Matches != bat.Matches ===")
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
bmap2 = {r["Name"]: r for r in bat if r["Format"] == "Test"}
diffs = []
for r in jb:
    b = bmap2.get(r["Name"])
    if b and r["Matches"] != b["Matches"]:
        diffs.append((r["Name"], b["Matches"], r["Matches"]))
print(diffs)

print("\n=== veeralakrishna Span (for active-player rule End>=2023) ===")
with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr = list(csv.DictReader(f))
spans = [r["Span"] for r in vr if r["Span"]]
ends = Counter(int(s.split("-")[-1]) for s in spans if "-" in s)
recent = sorted(y for y in ends if y >= 2018)
print("span end-year distribution (>=2018):", {y: ends[y] for y in recent})
print("sample spans:", spans[:3])
# encoding quirks
bad = [r["Player"] for r in vr if any(ord(c) > 127 for c in r["Player"])]
print("rows with non-ascii in Player:", len(bad), "sample:", bad[:3])
