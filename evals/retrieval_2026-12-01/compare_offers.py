"""Offline: the first N listings the Scout would be offered, title-only ranking vs title + text, same cached boards."""
import sys, json
sys.path.insert(0, r".")
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from unittest import mock
from aiapply.candidates import get_candidate
from aiapply.live import live_employers
from aiapply.sources.registry import build_registry
from aiapply.sources import pool as P
cache, pid, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
cand = get_candidate(pid)
reg = build_registry(live_employers(), allow_network=False)
P.prefetch(reg, cache)
def offered(pool):
    out = []
    while len(out) < n:
        b = pool.next_batch(size=P.SCREEN_BATCH_SIZE, per_employer=P.SCREEN_PER_EMPLOYER)
        if not b: break
        out += b
    return out[:n]
with mock.patch.object(P, "text_relevance", lambda reg, prof: ({}, {})):
    old = P.CandidatePool.build(reg, cand.profile, cand.role_focus)
new = P.CandidatePool.build(reg, cand.profile, cand.role_focus)
o, w = offered(old), offered(new)
res = {"pool_old": len(old.candidates), "pool_new": len(new.candidates),
       "old": [{"id": c.identity, "employer": c.employer, "title": c.title, "score": c.score} for c in o],
       "new": [{"id": c.identity, "employer": c.employer, "title": c.title, "score": c.score,
                "text": (c.components or {}).get("text")} for c in w]}
Path(cache.parent / f"compare_{pid}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
print("pool size old", res["pool_old"], "new", res["pool_new"])
ids_old = {c.identity for c in o}
from collections import Counter
print("employers old", Counter(c.employer for c in o).most_common(6))
print("employers new", Counter(c.employer for c in w).most_common(6))
for tag, lst in (("OLD", o), ("NEW", w)):
    print("=====", tag)
    for i, c in enumerate(lst):
        print(f"{i+1:3} {c.score:5.1f} {c.employer[:13]:13} {c.title[:75]}" + ("" if tag == "OLD" or c.identity in ids_old else "  [new]"))
