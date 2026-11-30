import csv
from collections import Counter

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"

with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    bowl = list(csv.DictReader(f))

print("batting cols:", list(bat[0].keys()))
print("bowling cols:", list(bowl[0].keys()))

jt = [r for r in bat if r["Format"] == "Test"]
print("\nTest batting rows:", len(jt))
print("Test bowling rows:", len([r for r in bowl if r["Format"] == "Test"]))

# Any date/span columns at all?
print("\nAny span/date columns in batting:", [c for c in bat[0] if "pan" in c or "ate" in c or "ear" in c])

# Do batting and bowling have the same player sets?
bat_names = {r["Name"] for r in jt}
bowl_names = {r["Name"] for r in bowl if r["Format"] == "Test"}
print("\nTest bat distinct names:", len(bat_names))
print("Test bowl distinct names:", len(bowl_names))
print("in both:", len(bat_names & bowl_names))
print("bat only:", len(bat_names - bowl_names), "sample:", sorted(bat_names - bowl_names)[:5])
print("bowl only:", len(bowl_names - bat_names), "sample:", sorted(bowl_names - bat_names)[:5])

# Check zero-wicket rows and their Avg
zr = [r for r in bowl if r["Format"] == "Test" and r["Wkts"] == "0"]
print("\nTest bowling rows with 0 wkts:", len(zr), "sample Avg:", [r["Avg"] for r in zr[:5]])

# Check the 22 empty-Avg batting rows: are they 0-innings players?
ea = [r for r in jt if not r["Avg"].strip()]
print("batting rows empty Avg:", len(ea))
for r in ea[:5]:
    print("  ", r["Name"], "Matches", r["Matches"], "Inn", r["Inn"], "Runs", r["Runs"])

# Verify known totals: Sachin & Murali
for r in jt:
    if r["Name"] == "Sachin Tendulkar":
        print("\nSachin Test:", {k: r[k] for k in ["Matches", "Inn", "NO", "Runs", "HS", "Avg", "BF", "SR", "100", "50", "4s", "6s"]})
for r in bowl:
    if r["Name"] == "Sachin Tendulkar":
        print("Sachin bowl Test:", {k: r[k] for k in ["Matches", "Wkts", "Avg", "Econ"]})
