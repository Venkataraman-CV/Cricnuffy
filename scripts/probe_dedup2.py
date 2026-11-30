import csv
import re
from collections import Counter

CCL = "/home/venkat/Documents/cricnuffy/data/cclayford/extracted"
JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"

# --- veeralakrishna: correct encoding latin-1, inspect name bytes ---
with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr = list(csv.DictReader(f))
raw = vr[0]["Player"]
print("veeralakrishna raw name repr:", repr(raw))
clean = re.sub(r"\s*\(.*?\)", "", raw).strip()
print("cleaned repr:", repr(clean), "bytes:", clean.encode("utf-8"))

# strip all non-ascii from names for matching
def ascii_name(s):
    return re.sub(r"[^\x00-\x7F]", "", s).strip()

vr_names = {ascii_name(re.sub(r"\s*\(.*?\)", "", r["Player"])) for r in vr}
print("veeralakrishna distinct cleaned names:", len(vr_names))

with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    jay = list(csv.DictReader(f))
jay_test = {r["Name"] for r in jay if r["Format"] == "Test"}
print("jayanthbhansali Test batting names:", len(jay_test))

overlap = jay_test & vr_names
print("overlap after ASCII-clean:", len(overlap))
print("jayanth-only sample:", sorted(jay_test - vr_names)[:10])
print("vr-only sample:", sorted(vr_names - jay_test)[:10])

# --- cclayford duplication factor per file ---
for fn in ["Men Test Player Innings Stats - 19th Century.csv",
           "Men Test Player Innings Stats - 20th Century.csv",
           "Men Test Player Innings Stats - 21st Century.csv"]:
    with open(f"{CCL}/{fn}", newline="", encoding="utf-8-sig") as f:
        rows = [tuple(r.items()) for r in csv.DictReader(f)]
    c = Counter(rows)
    dup_counts = Counter(c.values())
    print(f"{fn.split(' - ')[1]}: {len(rows)} rows, {len(c)} distinct, duplication histogram {dict(dup_counts)}")
