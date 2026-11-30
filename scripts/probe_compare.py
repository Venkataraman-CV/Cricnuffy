import csv
import re
from collections import defaultdict

BHUV = "/home/venkat/Documents/cricnuffy/datasets download/bhuvaneshprasad/extracted"
CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"


def num(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def norm(name):
    # strip country suffix in brackets and whitespace
    return re.sub(r"\s*\(.*?\)", "", name).strip()


# --- bhuvanesh: matches per player via Matches_Data 'Debut Players' or playing 11? ---
# Simpler: distinct Match IDs where player batted or bowled, plus playing 11 in Matches_Data
# Check Matches_Data playing 11 coverage for match counts
with open(f"{BHUV}/test_Matches_Data.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    matches = list(csv.DictReader(f))
print("matches rows:", len(matches))

# Map player names to ids
with open(f"{BHUV}/players_info.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pinfo = {r["player_id"]: r["player_name"] for r in csv.DictReader(f)}

# Count distinct matches where Sachin appears in batting or bowling card
with open(f"{BHUV}/test_Batting_Card.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    bat = list(csv.DictReader(f))
sach_matches = {r["Match ID"] for r in bat if r["batsman"] == "1934"}
print("Sachin matches (batted):", len(sach_matches))

# cclayford: does it have the same name format as veeralakrishna?
with open(f"{CCL}/Men Test Player Innings Stats - 21st Century.csv", newline="", encoding="utf-8-sig") as f:
    ccl_names = {r["Innings Player"] for r in csv.DictReader(f)}
print("cclayford name samples:", sorted(ccl_names)[:6])

# veeralakrishna name format
with open("/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted/ICC Test Bowl 3003.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    vr_names = {norm(r["Player"]) for r in csv.DictReader(f)}
print("veeralakrishna name samples:", sorted(vr_names)[:6])

# overlap between cclayford names and bhuvanesh full names?
with open(f"{BHUV}/players_info.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    bhuv_names = {r["player_name"] for r in csv.DictReader(f)}
print("bhuvanesh name samples:", sorted(bhuv_names)[:6])

# exact overlap cclayford vs bhuvanesh
overlap = ccl_names & bhuv_names
print("exact name overlap cclayford vs bhuvanesh:", len(overlap), "of", len(ccl_names))
