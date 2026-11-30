import csv
import re

BASE = "/home/venkat/Documents/cricnuffy/datasets download/bhuvaneshprasad/extracted"

with open(f"{BASE}/players_info.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    pinfo = list(csv.DictReader(f))
names = [r["player_name"] for r in pinfo]
print("total players_info rows:", len(names))

short = [n for n in names if re.match(r"^[A-Z] [A-Z]", n)]  # initials style: 'M Muralitharan'
full = [n for n in names if len(n.split()) >= 3 and not re.match(r"^[A-Z] ", n)]
print("initials-style:", len(short), " samples:", short[:8])
print("full-name style:", len(full), " samples:", full[:8])

for target in ["Sachin Tendulkar", "Virat Kohli", "AN Cook", "Joe Root", "M Muralitharan", "James Anderson"]:
    hits = [n for n in names if target.lower() in n.lower()]
    print(f"  {target!r} -> {hits[:3]}")

# How many batting/bowling card player IDs are covered by players_info?
with open(f"{BASE}/test_Batting_Card.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    bat_ids = {r["batsman"] for r in csv.DictReader(f)}
with open(f"{BASE}/test_Bowling_Card.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    bowl_ids = {r["bowler id"] for r in csv.DictReader(f)}
info_ids = {r["player_id"] for r in pinfo}
print("batting ids:", len(bat_ids), " bowling ids:", len(bowl_ids))
print("batting ids missing from players_info:", len(bat_ids - info_ids))
print("bowling ids missing from players_info:", len(bowl_ids - info_ids))
print("sample missing batting ids:", sorted(bat_ids - info_ids)[:5])
