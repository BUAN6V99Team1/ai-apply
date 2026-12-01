import sys, json, glob, statistics
sys.path.insert(0, r".")
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from unittest import mock
from aiapply.candidates import get_candidate
from aiapply.live import live_employers
from aiapply.sources.registry import build_registry
from aiapply.sources import pool as P
cache = Path(sys.argv[1]); pid = sys.argv[2]; labels = json.load(open(sys.argv[3], encoding="utf-8"))["labels"]
cand = get_candidate(pid)
# jobs a LIVE Scout recommended for this profile in any account (recorded results; read only)
rec = {}
for f in glob.glob(r".\runs\app\accounts\*\runs\%s\LIVE-search-*\results.json" % pid):
    for r in json.load(open(f, encoding="utf-8"))["results"]:
        if r.get("disposition") == "recommended":
            rec[r["posting_id"]] = r.get("title")
reg = build_registry(live_employers(), allow_network=False); P.prefetch(reg, cache)
def order(pool):
    out = []
    while True:
        b = pool.next_batch(size=P.SCREEN_BATCH_SIZE, per_employer=P.SCREEN_PER_EMPLOYER)
        if not b: return out
        out += b
with mock.patch.object(P, "text_relevance", lambda r, p: ({}, {})):
    old = order(P.CandidatePool.build(reg, cand.profile, cand.role_focus))
new = order(P.CandidatePool.build(reg, cand.profile, cand.role_focus))
pos_o = {c.identity: i + 1 for i, c in enumerate(old)}; pos_n = {c.identity: i + 1 for i, c in enumerate(new)}
def summary(ids, name):
    o = [pos_o.get(i) for i in ids]; n = [pos_n.get(i) for i in ids]
    miss_o, miss_n = sum(x is None for x in o), sum(x is None for x in n)
    med = lambda v: statistics.median([x for x in v if x]) if any(v) else None
    print(f"{name}: {len(ids)} listings; median offer position title-only {med(o)} (not in pool {miss_o}) -> "
          f"title+text {med(n)} (not in pool {miss_n})")
present = {i for i in rec if i in pos_o or i in pos_n}
print(f"pool size: title-only {len(old)}, title+text {len(new)}")
summary([i for i, v in labels.items() if v["plausible"]], "labelled plausible")
summary([i for i, v in labels.items() if not v["plausible"]], "labelled not plausible")
summary(sorted(present), f"recommended by a LIVE Scout and still listed ({len(rec)} recorded)")
for i in sorted(present, key=lambda i: pos_n.get(i) or 9999):
    print(f"   {pos_o.get(i)!s:>5} -> {pos_n.get(i)!s:>5}  {rec[i]}")
