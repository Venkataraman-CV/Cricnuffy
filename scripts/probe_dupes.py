import csv
from collections import Counter, defaultdict

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"

with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    bat = list(csv.DictReader(f))
with open(f"{JAY}/bowling_profile.csv", newline="", encoding="utf-8-sig") as f:
    bowl = list(csv.DictReader(f))

# duplicates within Test batting
jt = [r for r in bat if r["Format"] == "Test"]
names = Counter(r["Name"] for r in jt)
dupes = {n: c for n, c in names.items() if c > 1}
print("Test batting duplicate names:", len(dupes))
for n, c in list(dupes.items())[:15]:
    rows = [r for r in jt if r["Name"] == n]
    print(f"  {n!r} x{c}: matches={[r['Matches'] for r in rows]} runs={[r['Runs'] for r in rows]}")

# Check if dupe rows are identical in all fields
print("\nAre duplicate rows identical?")
ident = 0
diff = 0
for n, c in dupes.items():
    rows = [r for r in jt if r["Name"] == n]
    keys = [tuple(sorted(r.items())) for r in rows]
    if len(set(keys)) == 1:
        ident += 1
    else:
        diff += 1
print("identical:", ident, "different:", diff)

# Same for bowling
jtb = [r for r in bowl if r["Format"] == "Test"]
names_b = Counter(r["Name"] for r in jtb)
dupes_b = {n: c for n, c in names_b.items() if c > 1}
print("\nTest bowling duplicate names:", len(dupes_b))

# How many Test batting rows total vs distinct names
print("\nTest batting rows:", len(jt), "distinct names:", len(names))
print("Test bowling rows:", len(jtb), "distinct names:", len(names_b))

# Do batting/bowling dupes align? Same set of dup names?
print("batting dup names == bowling dup names?", set(dupes) == set(dupes_b))

# Overall formats: does Format include duplicates across formats for same name?
allnames = Counter((r["Name"], r["Format"]) for r in bat)
print("\n(name,format) dupes across all formats:", sum(1 for k, v in allnames.items() if v > 1))
