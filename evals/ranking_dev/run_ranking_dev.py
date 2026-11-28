"""Development comparison of the title ranker on the frozen labels (no network, no model).

    python evals/ranking_dev/run_ranking_dev.py [legacy|current|both]

Order evaluated: what the Scout is actually shown, i.e. successive batches of 12 (the first 9 batches = 108 listings,
the same number the live Renata search was offered). Metrics per profile:
  P@12, P@36       share of the first 1 / 3 batches labelled relevant (label >= 1); unlabelled listings count as
                   NOT relevant and are reported separately, so surfacing unlabelled listings is never rewarded
  core@36          labelled-2 listings within the first 3 batches
  recall@108       share of all labelled-relevant listings offered within the first 9 batches
  bad@36           labelled-0 listings (collisions, wrong occupation/seniority) within the first 3 batches
  unlabelled@36    listings with no label within the first 3 batches
Labels: labels_2026-11-28.json (frozen before the ranking change). Development only, not a held-out result.
"""
import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))


def load():
    with gzip.open(HERE / "pool_2026-11-28.json.gz", "rt", encoding="utf-8") as fh:
        pool = json.load(fh)["listings"]
    labels = json.loads((HERE / "labels_2026-11-28.json").read_text(encoding="utf-8"))
    return pool, labels


def metrics(order, labelled, shortlisted):
    lab = {r["identity"]: r["label"] for r in labelled}
    ids = [x["identity"] for x in order]
    rel = {i for i, v in lab.items() if v >= 1}

    def p(k):
        return sum(1 for i in ids[:k] if lab.get(i, 0) >= 1) / k
    return {"P@12": round(p(12), 3), "P@36": round(p(36), 3),
            "core@36": sum(1 for i in ids[:36] if lab.get(i) == 2),
            "recall@108": round(sum(1 for i in ids[:108] if i in rel) / max(1, len(rel)), 3),
            "bad@36": sum(1 for i in ids[:36] if lab.get(i) == 0),
            "unlabelled@36": sum(1 for i in ids[:36] if i not in lab),
            "employers@36": len({x["employer"] for x in order[:36]}),
            "shortlisted": shortlisted}


def legacy_order(pool, cid):
    import legacy_ranker
    from aiapply.candidates import get_candidate
    c = get_candidate(cid)
    return legacy_ranker.batch_order(pool, c.profile, c.role_focus)


def current_order(pool, cid):
    from aiapply.candidates import get_candidate
    from aiapply.sources.pool import rank_listings_for_profile
    c = get_candidate(cid)
    return rank_listings_for_profile(pool, c.profile, c.role_focus, batches=9)


def main(which="both"):
    pool, labels = load()
    out = {"labels_version": labels["version"], "profiles": {}}
    for cid, labelled in labels["profiles"].items():
        row = {}
        for name, fn in (("legacy", legacy_order), ("current", current_order)):
            if which not in (name, "both"):
                continue
            order, n = fn(pool, cid)
            m = metrics(order, labelled, n)
            m["first_12"] = [f'{x["employer"]}: {x["title"]}' for x in order[:12]]
            row[name] = m
        out["profiles"][cid] = row
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "both")
