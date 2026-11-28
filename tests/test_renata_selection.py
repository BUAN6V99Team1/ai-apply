"""End to end through the account preparation path with the uploaded (synthetic) Renata career profile.

SCRIPTED model choices (tests/live_fixture.py::renata_selection_script, written by a test author): these tests check
mechanics (snapshots, citations, plan versions, real page counts, the separate baseline), not live model quality.
Saved answers here are synthetic test data for this synthetic profile; no answer is invented for Dana.
"""

import hashlib
import json
import os
from pathlib import Path
from unittest import mock

from aiapply.additional_evidence import make_ref
from aiapply.baseline import answer_statement
from aiapply.evidence import REPO_ROOT
from aiapply.memory import MemoryStore
from tests import live_fixture
from tests.test_live_service import Base

CAREER = REPO_ROOT / "data/candidate/profiles/renata_okafor_career_profile.txt"
TARGET_TITLE = "Distribution Operations Analyst"


class RenataBase(Base):
    def setUp(self):
        super().setUp()
        chk = self.w.check_upload(CAREER.name, CAREER.read_bytes())
        # the upload path reads the ordinary career profile and recognises it as exactly the built-in Renata profile
        # (generated from the same file), so it opens that profile instead of creating a duplicate
        self.assertEqual((chk.status, chk.profile_id), ("identical", "renata-okafor"))
        self.pid, self.pv = chk.profile_id, chk.version
        self.w.find_jobs(self.pid)
        self.row = next(r for r in self.w.recommendations(self.pid) if r["title"].startswith(TARGET_TITLE))

    def prepare(self, **env):
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_PREP": "renata_selection", "AIAPPLY_COMPARISON_SEED": "1",
                                          "AIAPPLY_FIXTURE_COMPARE": "A", **env}):
            return self.w.prepare(self.pid, self.row["search_dir"], self.row["posting_id"])

    def trace(self, r):
        return json.loads((Path(r["out_dir"]) / "trace.json").read_text(encoding="utf-8"))

    def package(self, r):
        return json.loads((Path(r["out_dir"]) / "preparer-1/package/manifest.json").read_text(encoding="utf-8"))


class TestRenataSelection(RenataBase):
    def test_relevant_evidence_selected_changed_after_a_real_page_count_and_consistent_with_citations(self):
        r = self.prepare()
        self.assertEqual(r["status"], "queued")
        c = self.w.comparison(self.pid, r["run_id"])
        plans = c["evidence_plans"]
        self.assertEqual([p["version"] for p in plans], ["plan-v1", "plan-v2"])
        t = self.trace(r)
        renders = [e["result"] for e in t["timeline"] if e.get("kind") == "observation" and e.get("tool") == "render_draft"]
        pages = {x["version"]: x["measured_pages"] for x in renders}
        self.assertEqual((pages["resume-v1"], pages["resume-v2"], pages["cover_letter-v1"]), (3, 2, 1))  # real renders
        plan_calls = [e["seq"] for e in t["timeline"] if e.get("kind") == "tool_call" and e.get("tool") == "record_evidence_plan"]
        first_render = next(e["seq"] for e in t["timeline"] if e.get("kind") == "observation" and e.get("tool") == "render_draft")
        self.assertLess(plan_calls[0], first_render)
        self.assertGreater(plan_calls[1], first_render)  # the change came after the measured overflow
        changes = {ch["evidence_ref"].split(":")[1]: (ch["from"], ch["to"]) for ch in plans[1]["changes"]}
        self.assertEqual(changes["job-01"], ("include", "condense"))
        for eid in ("job-04", "job-05", "proj-04", "proj-06", "edu-02", "cert-02"):
            self.assertEqual(changes[eid], ("include", "omit"), eid)
        latest = {x["evidence_ref"]: x["decision"] for x in plans[-1]["items"]}
        cited = {ref for d in self.package(r)["documents"].values() for ref in d["evidence_refs"]}
        self.assertTrue(cited and all(latest[x] in ("include", "condense") for x in cited))
        omitted = [x for x, d in latest.items() if d == "omit"]
        self.assertGreaterEqual(len(omitted), 12)
        self.assertFalse(set(omitted) & cited)  # meaningful selection: many records left out, none of them cited
        self.assertLess(len(cited), len(latest))

    def test_the_baseline_is_separate_and_built_from_the_same_snapshot(self):
        r = self.prepare()
        c = self.w.comparison(self.pid, r["run_id"])
        b = c["baseline"]
        self.assertEqual((b["status"], b["model_calls"], b["inputs"]["profile_version"]), ("completed", 0, self.pv))
        review = next(e for e in self.trace(r)["timeline"] if e.get("kind") == "review")
        self.assertEqual(b["inputs"]["additional_evidence_sha256"], review["reviewed"]["additional_evidence_sha256"])
        bdir = Path(c["baseline_dir"])
        self.assertNotEqual(bdir.resolve(), (Path(r["out_dir"]) / "preparer-1/package").resolve())
        self.assertTrue(all(b["documents"][d]["within_limit"] for d in ("resume", "cover_letter")))


class TestPreparedListNamesTheJob(RenataBase):
    """Found in the first live Renata journey (2026-11-28): pool batches never recorded listing metadata, so the
    Prepared card read "Application ·" with no title or employer. (The batch fix itself is tested in
    tests/test_discovery_pool.py.)"""

    def test_the_prepared_list_names_the_job_even_for_rows_saved_without_metadata(self):
        r = self.prepare()
        self.assertEqual(r["status"], "queued")
        store = self.w._space().store(self.pid)
        with store._conn() as c:  # an older search's row: no listing metadata
            c.execute("UPDATE jobs SET title=NULL, employer=NULL WHERE candidate=? AND identity=?",
                      (self.pid, self.row["posting_id"]))
        item = next(x for x in self.w.prepared(self.pid) if x["identity"] == self.row["posting_id"])
        self.assertEqual((item["title"], item["employer"]), (self.row["title"], self.row["employer"]))


class TestSavedAnswersEndToEnd(RenataBase):
    def setUp(self):
        super().setUp()
        mem = MemoryStore(self.w._space())
        kw = dict(asked_by="scout", run_id="r", profile_version=self.pv, title="T", employer="E")

        def answered(posting, requirement, question, answer, restriction=None):
            rec, why = mem.record_question(self.pid, posting, requirement=requirement, question=question, **kw)
            self.assertIsNotNone(rec, why)
            mem.answer(rec["clar_id"], self.pid, answer, restriction=restriction)
            return rec["clar_id"]
        self.mem = mem
        # active and applicable (asked for this job)
        self.active = answered(self.row["posting_id"], "Carrier scheduling",
                               "Have you scheduled inbound appointments directly with carriers? If so, how?",
                               "Yes. During the 2023 dock scheduling pilot I booked inbound appointment slots directly "
                               "with carrier dispatchers.", restriction="Granite Peak Retail only")
        # two answers on one topic that disagree: both conflicting, neither usable
        a = answered("other-job-1", "Forklift certification", "Do you hold a forklift certification?", "Yes, Class II.")
        b = answered("other-job-2", "Forklift cert", "Is your forklift certification current?", "No, it lapsed in 2019.")
        with mem.space.conn() as c:
            c.execute("UPDATE evidence_meta SET topic='forklift' WHERE clar_id IN (?,?)", (a, b))
        self.conflicting = {a, b}
        # an answer replaced by a later one
        old = answered("other-job-3", "WMS configuration", "Have you configured WMS slotting rules?", "No.")
        new = answered("other-job-4", "WMS slotting rules", "Did you set WMS slotting rules yourself?",
                       "I configured slotting rules in the WMS as a site super-user in 2023.")
        mem.replace(old, new, self.pid)
        self.replaced, self.replacement = old, new
        # an answer saved under the old "this job only" scope for another job: not applicable here
        legacy = answered("other-job-5", "Night shifts", "Can you work night shifts?", "Yes, any shift.")
        with mem.space.conn() as c:
            c.execute("DELETE FROM evidence_meta WHERE clar_id=?", (legacy,))
        self.legacy = legacy
        self.ref = make_ref(self.active, 1)

    def test_one_snapshot_reaches_every_reviewer_and_supports_a_claim(self):
        r = self.prepare(AIAPPLY_FIXTURE_AE_REF=self.ref)
        self.assertEqual(r["status"], "queued")
        out = Path(r["out_dir"])
        snap = json.loads((out / "preparer-1/additional_evidence.json").read_text(encoding="utf-8"))
        items = {i["memory_id"]: i for i in snap["items"]}
        it = items[self.active]
        self.assertEqual((it["ref"], it["version"], it["restriction"]), (self.ref, 1, "Granite Peak Retail only"))
        self.assertIn("Question: Have you scheduled inbound appointments directly with carriers?", it["text"])
        self.assertIn("Limit stated by the candidate: Granite Peak Retail only", it["text"])
        self.assertNotIn(self.replaced, items)  # superseded
        self.assertNotIn(self.legacy, items)  # inapplicable (old job-only scope, another job)
        self.assertEqual({items[x]["status"] for x in self.conflicting if x in items}, {"conflicting"})
        # the same snapshot hash for the Preparer, the factual Judge, the baseline and the comparison
        c = self.w.comparison(self.pid, r["run_id"])
        review = next(e for e in self.trace(r)["timeline"] if e.get("kind") == "review")
        sha = snap["sha256"]
        self.assertEqual({review["reviewed"]["additional_evidence_sha256"], c["baseline"]["inputs"]["additional_evidence_sha256"],
                          c["comparison"]["fingerprints"]["additional_evidence_sha256"]}, {sha})
        # ...and the same item text in each model input
        reqs = live_fixture.CALLS[-1]["provider"].requests
        judge = next(q for q in reqs if "independent claim reviewer" in q["instructions"][:80])
        comp = next(q for q in reqs if "compare two application document pairs" in q["instructions"][:80])
        for q in (judge, comp):
            body = json.loads(q["input"][0]["content"])
            self.assertIn(it["text"], [x["text"] for x in body["additional_evidence"]])
        evid = next(e for e in self.trace(r)["timeline"] if e.get("kind") == "observation"
                    and e.get("tool") == "get_candidate_evidence")
        self.assertIn(self.ref, json.dumps(evid["result"]))
        # the answer supports a document claim; conflicting or replaced answers are cited nowhere
        cited = {ref for d in self.package(r)["documents"].values() for ref in d["evidence_refs"]}
        self.assertIn(self.ref, cited)
        for x in self.conflicting | {self.replaced}:
            self.assertFalse(any(ref.startswith(f"ae:{x}@") for ref in cited))

    def test_the_baseline_uses_the_statement_never_a_bare_yes_or_question_markup(self):
        r = self.prepare(AIAPPLY_FIXTURE_AE_REF=self.ref)
        bdir = Path(self.w.comparison(self.pid, r["run_id"])["baseline_dir"])
        resume = json.loads((bdir / "resume.json").read_text(encoding="utf-8"))
        letter = json.loads((bdir / "cover_letter.json").read_text(encoding="utf-8"))
        lines = [b["text"] for s in resume["sections"] for e in s["entries"] for b in e["bullets"]]
        everything = json.dumps(resume) + json.dumps(letter)
        for bad in ("Question:", "Answer:", "Limit stated by the candidate", "Have you scheduled"):
            self.assertNotIn(bad, everything)
        self.assertFalse([l for l in lines if l.strip().lower().rstrip(".!") in ("yes", "no")])
        stmt = answer_statement("Yes. During the 2023 dock scheduling pilot I booked inbound appointment slots "
                                "directly with carrier dispatchers.")
        if self.ref in everything:
            self.assertIn(stmt, lines + [p["text"].rstrip(".") + "." for p in letter["paragraphs"]])
        for x in self.conflicting | {self.replaced, self.legacy}:
            self.assertNotIn(f"ae:{x}@", everything)

    def test_editing_memory_afterwards_changes_no_existing_artifact_or_review_input(self):
        r = self.prepare(AIAPPLY_FIXTURE_AE_REF=self.ref)
        out = Path(r["out_dir"])

        def digest():
            return {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob("*"))
                    if p.is_file()}
        before = digest()
        review = next(e for e in self.trace(r)["timeline"] if e.get("kind") == "review")["reviewed"]
        self.mem.answer(self.active, self.pid, "Yes. In 2023 and 2024 I booked inbound slots with carrier dispatchers.")
        self.mem.answer(self.replacement, self.pid, "I configured WMS slotting rules as a super-user.")
        self.assertEqual(digest(), before)  # baseline, plan, drafts, package, Judge review and comparison unchanged
        self.assertEqual(next(e for e in self.trace(r)["timeline"] if e.get("kind") == "review")["reviewed"], review)
        from aiapply.workspace import reuse_decision, _posting_for
        entry = json.loads((Path(self.row["search_dir"]) / self.row["brief_file"]).read_text(encoding="utf-8"))
        posting = _posting_for(entry)[0]
        from aiapply.workspace import text_sha
        kind, _, why = reuse_decision(self.w._space().store(self.pid), self.row["posting_id"], self.pv,
                                      text_sha(posting.text),
                                      self.mem.additional_evidence(self.pid, posting.posting_id, posting.text).sha256)
        self.assertEqual(kind, "changed")  # the saved package never acquires the edited answers
        self.assertIn("keeps the evidence and review it had", why)
