import csv
from collections import Counter

CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"
JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"

# --- cclayford duplication: count exact duplicate rows for one player/date ---
with open(f"{CCL}/Men Test Player Innings Stats - 21st Century.csv", newline="", encoding="utf-8-sig") as f:
    rows = [r for r in csv.DictReader(f) if r["Innings Player"] == "SR Tendulkar" and r["Innings Date"] == "2004/01/02"]
print("Tendulkar rows on 2004/01/02:", len(rows))
exact = Counter(tuple(r.items()) for r in rows)
print("distinct full rows among them:", len(exact))

# --- jayanthbhansali vs veeralakrishna name format ---
with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    jay = list(csv.DictReader(f))
jay_test_names = {r["Name"] for r in jay if r["Format"] == "Test"}
print("\njayanthbhansali Test batting names sample:", sorted(jay_test_names)[:8])

with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="utf-8-sig", errors="replace") as f:
    vr = list(csv.DictReader(f))
import re
vr_names = {re.sub(r"\s*\(.*?\)", "", r["Player"]).strip() for r in vr}
print("veeralakrishna names sample:", sorted(vr_names)[:8])

overlap = jay_test_names & vr_names
print("exact overlap jayanth(Test bat) vs veeralakrishna:", len(overlap), "of", len(jay_test_names))
print("sample overlap:", sorted(overlap)[:5])

# jayanth Test row count vs expected
jt = [r for r in jay if r["Format"] == "Test"]
print("\njayanth Test batting rows:", len(jt))
# Check for missing/odd values
odd_avg = [r for r in jt if not r["Avg"].strip() or r["Avg"] in ("", "-", "nan")]
print("Test rows with empty Avg:", len(odd_avg))
odd_hs = [r for r in jt if not r["HS"].strip()]
print("Test rows with empty HS:", len(odd_hs))
