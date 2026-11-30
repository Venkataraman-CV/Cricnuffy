import csv
import re
from collections import Counter

JAY = "/home/venkat/Documents/cricnuffy/datasets download/jayanthbhansali/extracted"
VR = "/home/venkat/Documents/cricnuffy/data/veeralakrishna/extracted"

try:
    from rapidfuzz import process, fuzz
    HAVE = True
except ImportError:
    HAVE = False
print("rapidfuzz available:", HAVE)

def ascii_name(s):
    return re.sub(r"[^\x00-\x7F]", "", s).strip()

with open(f"{VR}/ICC Test Bowl 3003.csv", newline="", encoding="latin-1") as f:
    vr_rows = list(csv.DictReader(f))
vr_names = [ascii_name(re.sub(r"\s*\(.*?\)", "", r["Player"])) for r in vr_rows]
# dedupe keeping first occurrence per name
vr_map = {}
for r, n in zip(vr_rows, vr_names):
    if n and n not in vr_map:
        vr_map[n] = r
print("vr distinct names:", len(vr_map))

with open(f"{JAY}/batting_profile.csv", newline="", encoding="utf-8-sig") as f:
    jay = [r for r in csv.DictReader(f) if r["Format"] == "Test"]
jay_names = [r["Name"] for r in jay]

# fuzzy match a sample of jayanth names against vr names
sample = jay_names[:400]
if HAVE:
    matched = 0
    scores = []
    bad = []
    for name in sample:
        res = process.extractOne(name, list(vr_map.keys()), scorer=fuzz.token_sort_ratio)
        if res and res[1] >= 88:
            matched += 1
            scores.append(res[1])
            # sanity check: same surname?
            if res[0].split()[-1].lower() != name.split()[-1].lower():
                bad.append((name, res[0], res[1]))
        else:
            scores.append(0)
    print(f"sample {len(sample)}: matched {matched} ({matched/len(sample)*100:.1f}%)")
    import statistics
    print("avg score of matched: %.1f" % statistics.mean([s for s in scores if s > 0]))
    print("surname-mismatch (likely wrong) count:", len(bad))
    for b in bad[:15]:
        print("   ", b)
else:
    # fallback: surname-only heuristic on sample
    matched = 0
    bad = []
    for name in sample:
        sur = name.split()[-1].lower()
        cands = [n for n in vr_map if n.split()[-1].lower() == sur]
        if len(cands) == 1:
            matched += 1
            if cands[0] != name:
                bad.append((name, cands[0]))
        elif len(cands) > 1:
            # ambiguous
            pass
    print(f"sample {len(sample)}: unique-surname match {matched}")
    for b in bad[:15]:
        print("   ", b)
