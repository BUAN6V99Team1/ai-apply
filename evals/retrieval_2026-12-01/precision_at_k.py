import sys, json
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
reg = build_registry(live_employers(), allow_network=False); P.prefetch(reg, cache)
def offered(pool, n=80):
    out = []
    while len(out) < n:
        b = pool.next_batch(size=P.SCREEN_BATCH_SIZE, per_employer=P.SCREEN_PER_EMPLOYER)
        if not b: break
        out += b
    return out[:n]
with mock.patch.object(P, "text_relevance", lambda r, p: ({}, {})):
    oldpool = P.CandidatePool.build(reg, cand.profile, cand.role_focus)
old_ids = {c.identity for c in oldpool.candidates}
def report(tag, lst):
    lab = [labels[c.identity]["plausible"] for c in lst if c.identity in labels]
    unl = [c for c in lst if c.identity not in labels]
    p40 = [labels[c.identity]["plausible"] for c in lst[:40] if c.identity in labels]
    newly = [c for c in lst if c.identity not in old_ids]
    newly_p = [c for c in newly if labels.get(c.identity, {}).get("plausible")]
    emp = {}
    for c in lst: emp[c.employer] = emp.get(c.employer, 0) + 1
    print(f"{tag}: P@40 {sum(p40)}/{len(p40)}  P@80 {sum(lab)}/{len(lab)} labelled, {len(unl)} unlabelled; "
          f"outside the title-only pool {len(newly)} ({len(newly_p)} plausible); top employer share {max(emp.values())}/{len(lst)}")
    for c in unl: print("    UNLABELLED", c.identity, "|", c.employer, "|", c.title)
report("title-only", offered(oldpool))
report("shipping (tie-breaker 1.5, text-only 4)", offered(P.CandidatePool.build(reg, cand.profile, cand.role_focus)))
for floor, pts in []:
    with mock.patch.object(P, "TEXT_FLOOR", floor), mock.patch.object(P, "TEXT_POINTS", pts):
        report(f"text floor {floor} points {pts}", offered(P.CandidatePool.build(reg, cand.profile, cand.role_focus)))
