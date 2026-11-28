"""Evidence-and-review mechanics: candidate-provided additional evidence and the coverage review contract.

Expected outcomes were written first in evals/evidence_review_mechanics.json. Every judge output here is SCRIPTED:
these tests show what the software validates and enforces (locations, quotations, references, coverage, snapshots,
versions, isolation). They do not measure live Judge accuracy and do not establish resistance to prompt injection.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from aiapply.accounts import AppStore
from aiapply.accountspace import AccountSpace
from aiapply.additional_evidence import Snapshot, build, is_ref, make_ref
from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.judge import build_request, passages, validate_review
from aiapply.memory import MemoryStore
from aiapply.postings import Posting

PROFILE = load_profile()
PV = PROFILE.version
TEXT = (REPO_ROOT / "data/candidate/synthetic_candidate.md").read_text(encoding="utf-8")
JOB02 = "Answered ad hoc data requests from dispatch and customer-service managers."
EXPECTED = {c["id"]: c for c in json.loads((REPO_ROOT / "evals/evidence_review_mechanics.json").read_text(encoding="utf-8"))["cases"]}
POSTING = Posting("job-a", "Global Operations Associate", "Example Freight", "Chicago, IL", "", "", "test",
                  "You should have\n- Effective communication in client facing interactions\n")


class Space(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-ae-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.space = AccountSpace(self.app, self.app.add_account("alice", "correct horse battery 1", "Alice"))
        self.pid = self.space.create_profile("Dana", TEXT, "dana.md")
        self.mem = MemoryStore(self.space)

    def same_topic(self, *clar_ids):
        """Two answers recorded on one topic (for example by separate runs before reuse existed). Asking again about
        an answered requirement is refused, so tests set the shared topic directly."""
        with self.space.conn() as c:
            for cid in clar_ids:
                c.execute("UPDATE evidence_meta SET topic='shared topic' WHERE clar_id=?", (cid,))

    def answered(self, posting_id, question, answer, requirement=None, restriction=None, pid=None, mem=None):
        mem, pid = mem or self.mem, pid or self.pid
        rec, why = mem.record_question(pid, posting_id, requirement=requirement or question, question=question,
                                       asked_by="scout", run_id="r", profile_version=PV, title=f"Title {posting_id}",
                                       employer="Example Freight")
        self.assertIsNotNone(rec, why)
        mem.answer(rec["clar_id"], pid, answer, restriction=restriction)
        return rec["clar_id"]


def docs(summary, summary_refs, paragraphs):
    resume = {"summary": {"text": summary, "evidence_refs": summary_refs}, "sections": []}
    letter = {"paragraphs": [{"text": t, "evidence_refs": r} for t, r in paragraphs]}
    return {"resume": {"version": "resume-v1", "passages": passages("resume", resume)},
            "cover_letter": {"version": "cover_letter-v1", "passages": passages("cover_letter", letter)}}


def finding(location, excerpt, issue, dimension, ref="", quote="", document="cover_letter", severity="blocking"):
    return {"document": document, "version": f"{document.replace('cover_letter', 'cover_letter')}-v1", "location": location,
            "excerpt": excerpt, "issue_type": issue, "dimension": dimension, "severity": severity,
            "evidence_ref": ref, "source_quote": quote, "explanation": "SCRIPTED finding."}


def review(coverage, findings=(), summary="SCRIPTED"):
    return json.dumps({"coverage": coverage, "findings": list(findings), "summary": summary})


def cov(document, location, verdict, refs=()):
    return {"document": document, "location": location, "verdict": verdict, "refs": list(refs)}


CLIENT_DOCS = docs("Operations analyst.", [f"{PV}:job-01"],
                   [("At Tidewater I answered ad hoc requests and strengthened my client-facing communication.",
                     [f"{PV}:job-02"])])


class TestClientFacingClaim(unittest.TestCase):
    def test_internal_managers_rewritten_as_client_facing_is_blocked_when_the_judge_flags_it(self):
        self.assertIn("BLOCKED", EXPECTED["internal-managers-as-client-facing"]["expected"])
        raw = review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                      cov("cover_letter", "paragraphs[0]", "finding", [f"{PV}:job-02"])],
                     [finding("paragraphs[0]", "client-facing communication", "unsupported_claim", "audience",
                              f"{PV}:job-02", JOB02)])
        status, fs, problems, _ = validate_review(raw, {}, CLIENT_DOCS, PROFILE, "r")
        self.assertEqual((status, problems, fs[0]["dimension"]), ("blocked", [], "audience"))
        # the quotation must really be in the cited record
        bad = raw.replace("dispatch and customer-service managers", "external shipper clients")
        self.assertEqual(validate_review(bad, {}, CLIENT_DOCS, PROFILE, "r")[0], "invalid")

    def test_software_cannot_catch_a_meaning_error_the_model_marks_supported(self):
        raw = review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                      cov("cover_letter", "paragraphs[0]", "supported", [f"{PV}:job-02"])])
        self.assertEqual(validate_review(raw, {}, CLIENT_DOCS, PROFILE, "r")[0], "clear")  # the INC-013 shape


class TestAdditionalEvidence(Space):
    def test_genuine_direct_client_interaction_from_a_saved_answer(self):
        q = "Have you communicated directly with external clients (not internal managers)? If so, how?"
        a = "Yes. At Tidewater I held weekly calls with two external shipper clients about late loads."
        cid = self.answered("job-a", q, a, requirement="Effective communication in client facing interactions")
        snap = self.mem.additional_evidence(self.pid, "job-a", POSTING.text)
        ref = make_ref(cid, 1)
        self.assertEqual([i["ref"] for i in snap.items], [ref])
        self.assertEqual(snap.citable(ref)[1], "")
        d = docs("Operations analyst.", [f"{PV}:job-01"],
                 [("At Tidewater I held weekly calls with external shipper clients about late loads.", [ref])])
        raw = review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                      cov("cover_letter", "paragraphs[0]", "supported", [ref])])
        self.assertEqual(validate_review(raw, {}, d, PROFILE, "r", snap)[:3], ("clear", [], []))
        quoted = review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                         cov("cover_letter", "paragraphs[0]", "finding", [ref])],
                        [finding("paragraphs[0]", "weekly calls", "missing_qualifier", "scope", ref,
                                 "held weekly calls with two external shipper clients", severity="advisory")])
        self.assertEqual(validate_review(quoted, {}, d, PROFILE, "r", snap)[0], "clear")  # quote from the answer text

    def test_yes_keeps_its_question(self):
        q = "Are you authorized to work in the United States without sponsorship?"
        cid = self.answered("job-a", q, "Yes")
        item = self.mem.additional_evidence(self.pid, "job-b").items[0]
        self.assertEqual(item["text"], f"Question: {q}\nAnswer: Yes")
        self.assertEqual((item["question"], item["answer"]), (q, "Yes"))
        snap = self.mem.additional_evidence(self.pid, "job-a")
        d = docs("Operations analyst authorized to work in the U.S.", [make_ref(cid, 1)], [("Thank you.", [])])
        raw = review([cov("resume", "summary", "finding", [make_ref(cid, 1)]), cov("cover_letter", "paragraphs[0]", "no_factual_claim")],
                     [finding("summary", "authorized to work in the U.S.", "missing_qualifier", "scope", make_ref(cid, 1),
                              "Answer: Yes", document="resume", severity="advisory")])
        s_, _, problems, _ = validate_review(raw, {}, d, PROFILE, "r", snap)
        self.assertEqual((s_, problems), ("clear", []))  # "Answer: Yes" is quotable only as part of its item text
        # a judge request carries the question with the answer
        req = build_request("m", POSTING, PROFILE, d, 100, additional_evidence=snap)
        payload = json.loads(req["input"][0]["content"])
        self.assertIn(q, payload["additional_evidence"][0]["text"])

    def test_context_limited_reuse(self):
        new = self.answered("job-a", "Would you relocate to Costa Mesa, CA for this role?", "Yes",
                            restriction="Only for roles based in Costa Mesa, CA")
        old = self.answered("job-c", "Do you hold a forklift licence?", "Yes")
        with self.space.conn() as c:  # the shape of an answer saved before additional evidence: scope 'job', no meta
            c.execute("DELETE FROM evidence_meta WHERE clar_id=?", (old,))
        elsewhere = {i["memory_id"]: i for i in self.mem.additional_evidence(self.pid, "job-z").items}
        self.assertNotIn(old, elsewhere)  # the original "this job only" scope is kept
        self.assertIn("Only for roles based in Costa Mesa, CA", elsewhere[new]["text"])
        self.assertEqual(elsewhere[new]["restriction"], "Only for roles based in Costa Mesa, CA")
        own = {i["memory_id"]: i for i in self.mem.additional_evidence(self.pid, "job-c").items}
        self.assertIn("applying only to Title job-c", own[old]["restriction"])

    def test_conflicting_then_superseded(self):
        a = self.answered("job-a", "Have you used NetSuite at work?", "Yes, daily for two years.", requirement="NetSuite")
        b = self.answered("job-b", "Have you used NetSuite in a job?", "No, only in a course.", requirement="NetSuite ERP")
        self.same_topic(a, b)
        snap = self.mem.additional_evidence(self.pid, "job-a")
        self.assertEqual({i["status"] for i in snap.items}, {"conflicting"})
        self.assertEqual({i["memory_id"] for i in self.mem.conflicts(self.pid)}, {a, b})
        self.assertIn("conflicts with", snap.citable(make_ref(a, 1))[1])
        self.mem.replace(a, b, self.pid)  # the candidate says the later answer is right
        after = self.mem.additional_evidence(self.pid, "job-a")
        self.assertEqual([(i["memory_id"], i["status"]) for i in after.items], [(b, "active")])
        self.assertEqual(self.mem.conflicts(self.pid), [])
        self.assertEqual(self.mem.revisions(a)[-1]["action"], "replaced")

    def test_versions_snapshots_and_the_judge_binding(self):
        cid = self.answered("job-a", "Have you presented to customers?", "Yes, monthly reviews with two customers.")
        v1 = self.mem.additional_evidence(self.pid, "job-a")
        self.mem.answer(cid, self.pid, "Yes, monthly business reviews with two shipper customers.")  # an edit
        v2 = self.mem.additional_evidence(self.pid, "job-a")
        self.assertEqual((v1.items[0]["ref"], v2.items[0]["ref"]), (make_ref(cid, 1), make_ref(cid, 2)))
        self.assertNotEqual(v1.sha256, v2.sha256)
        self.assertEqual(json.loads(json.dumps(v1.to_json())), Snapshot.from_json(v1.to_json()).to_json())  # saved as is
        d = docs("Operations analyst.", [f"{PV}:job-01"], [("I held monthly reviews with customers.", [make_ref(cid, 1)])])
        raw = review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                      cov("cover_letter", "paragraphs[0]", "supported", [make_ref(cid, 2)])])
        self.assertEqual(validate_review(raw, {}, d, PROFILE, "r", v1)[0], "invalid")  # @v2 is not in the v1 snapshot
        self.assertEqual(validate_review(raw, {}, d, PROFILE, "r", v2)[0], "clear")

    def test_scout_accepts_a_supplied_answer_and_refuses_a_conflict(self):
        from aiapply.scout.tools import ScoutWorld
        cid = self.answered("job-a", "Have you communicated directly with external clients?", "Yes, weekly calls with shippers.",
                            requirement="Effective communication in client facing interactions")
        w = ScoutWorld(profile=PROFILE, postings={"job-a": POSTING}, employers=["Example Freight"], history={},
                       discovery=True, max_results=10)
        w.additional_evidence = lambda pid_, text="": self.mem.additional_evidence(self.pid, pid_, text)
        w.execute("read_posting", json.dumps({"posting_id": "job-a"}))
        ref = make_ref(cid, 1)
        reqs = [{"requirement": "Effective communication in client facing interactions", "required": True,
                 "status": "candidate_confirmed", "evidence_refs": [ref]}]
        self.assertTrue(any("ae:" in p or "candidate_confirmed" in p for p in w._check_terminal("job-a", reqs)))  # not yet supplied
        out = w.execute("get_candidate_evidence", json.dumps({"evidence_ids": []}))
        self.assertEqual(out.output["additional_evidence"]["items"][0]["ref"], ref)
        self.assertEqual(w._check_terminal("job-a", reqs), [])
        other = self.answered("job-b", "Have you spoken with external clients?", "No.", requirement="Client contact")
        self.same_topic(cid, other)
        w.execute("check_history", json.dumps({"posting_id": "job-a"}))
        self.assertTrue(any("conflict" in p for p in w._check_terminal("job-a", reqs)))

    def test_preparer_cites_only_active_refs_of_its_own_snapshot(self):
        from aiapply.preparer.tools import PreparerWorld
        from aiapply.preparer.render import ReportLabRenderer
        from tests.preparer_fixtures import brief_for
        cid = self.answered("job-a", "Have you presented to customers?", "Yes, monthly.")
        w = PreparerWorld(profile=PROFILE, posting=POSTING, brief=brief_for(), renderer=ReportLabRenderer(),
                          out_dir=self.root / "prep", as_of="2026-11-27", run_label="SCRIPTED", workflow_run_id="wf")
        w.additional_evidence = self.mem.additional_evidence(self.pid, "job-a", POSTING.text)
        self.assertEqual(w._ref_problems([make_ref(cid, 1)], "p"), [])
        self.assertTrue(w._ref_problems([make_ref(cid, 2)], "p"))  # not the version in this run
        out = w.execute("get_candidate_evidence", json.dumps({"evidence_ids": []}))
        self.assertIn("Question: Have you presented to customers?", out.output["additional_evidence"]["items"][0]["text"])
        key = w._review_key(type("D", (), {"version": "r", "content_hash": "h"}), type("D", (), {"version": "l", "content_hash": "h"}))
        self.assertEqual(key["additional_evidence_sha256"], w.additional_evidence.sha256)
        self.mem.answer(cid, self.pid, "Yes, monthly with two customers.")
        w2_snap = self.mem.additional_evidence(self.pid, "job-a", POSTING.text)
        w.additional_evidence = w2_snap
        key2 = w._review_key(type("D", (), {"version": "r", "content_hash": "h"}), type("D", (), {"version": "l", "content_hash": "h"}))
        self.assertNotEqual(key, key2)  # an old CLEAR review no longer matches: no silent new clearance

    def test_candidate_and_account_isolation(self):
        self.answered("job-a", "Have you presented to customers?", "Yes.")
        other = self.space.create_profile("Priya", TEXT.replace("Dana Whitcombe", "Priya Example"), "p.md")
        self.assertEqual(self.mem.additional_evidence(other, "job-a").items, [])
        bob = AccountSpace(self.app, self.app.add_account("bob", "correct horse battery 2", "Bob"))
        bob_mem = MemoryStore(bob)
        self.assertEqual(bob_mem.all(self.pid), [])
        cid = self.mem.all(self.pid)[0]["clar_id"]
        self.assertIsNone(bob_mem.get(cid))  # another account's database holds no such record
        with self.assertRaises(PermissionError):
            self.mem.answer(cid, other, "No")  # and another profile of the same account cannot answer it


class TestSavedPackages(unittest.TestCase):
    def test_a_saved_package_never_acquires_new_additional_evidence(self):
        from aiapply.additional_evidence import EMPTY
        from aiapply.workspace import reuse_decision
        tmp = Path(tempfile.mkdtemp(prefix="aiapply-pkg-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "manifest.json").write_text(json.dumps({"profile_version": PV}), encoding="utf-8")  # queued before answers
        entry = {"package_usable": True, "package_path": str(tmp), "profile_version": PV, "posting_text_sha256": "p"}
        store = type("S", (), {"queue_entry": lambda self, i: dict(entry)})()
        self.assertEqual(reuse_decision(store, "job-a", PV, "p", EMPTY.sha256)[0], "reuse")
        kind, _, why = reuse_decision(store, "job-a", PV, "p", "a-new-snapshot")
        self.assertEqual(kind, "changed")
        self.assertIn("keeps the evidence and review it had", why)
        (tmp / "manifest.json").write_text(json.dumps({"additional_evidence": {"sha256": "a-new-snapshot"}}), encoding="utf-8")
        self.assertEqual(reuse_decision(store, "job-a", PV, "p", "a-new-snapshot")[0], "reuse")


class TestReviewContract(unittest.TestCase):
    D = docs("Operations analyst who built three Power BI dashboards.", [f"{PV}:job-01"],
             [("Northgate's shift supervisors use my three Power BI dashboards every day.", [f"{PV}:job-01"]),
              ("I would welcome the chance to talk.", [])])

    def full(self, verdict1="supported", findings=()):
        return review([cov("resume", "summary", "supported", [f"{PV}:job-01"]),
                       cov("cover_letter", "paragraphs[0]", verdict1, [f"{PV}:job-01"]),
                       cov("cover_letter", "paragraphs[1]", "no_factual_claim")], findings)

    def test_valid_paraphrase_and_grammar_only_rewrite_are_clear(self):
        self.assertEqual(validate_review(self.full(), {}, self.D, PROFILE, "r")[:3], ("clear", [], []))

    def test_contributed_rewritten_as_led_and_an_added_audience_are_blocked(self):
        led = finding("paragraphs[0]", "use my three Power BI dashboards", "inflated_responsibility", "responsibility",
                      f"{PV}:proj-01", "led by the inbound operations manager")
        self.assertEqual(validate_review(self.full("finding", [led]), {}, self.D, PROFILE, "r")[0], "blocked")
        added = finding("paragraphs[0]", "every day", "unsupported_claim", "audience")
        self.assertEqual(validate_review(self.full("finding", [added]), {}, self.D, PROFILE, "r")[0], "blocked")

    def test_invalid_outputs_are_named_and_kept(self):
        no_cov = json.dumps({"findings": [], "summary": "x"})
        s, _, problems, _ = validate_review(no_cov, {}, self.D, PROFILE, "r")
        self.assertEqual(s, "invalid")
        self.assertIn("coverage is missing", problems[0])
        skipped = review([cov("resume", "summary", "supported", [f"{PV}:job-01"])])
        self.assertIn("missing: cover_letter paragraphs[0]", " ".join(validate_review(skipped, {}, self.D, PROFILE, "r")[2]))
        flagged = finding("paragraphs[0]", "every day", "unsupported_claim", "audience")
        s, fs, problems, _ = validate_review(self.full("supported", [flagged]), {}, self.D, PROFILE, "r")
        self.assertEqual(s, "invalid")
        self.assertEqual(len(fs), 1)  # the finding is returned (kept as unaccepted output), not discarded
        self.assertIn("but a finding is reported there", " ".join(problems))
        no_refs = review([cov("resume", "summary", "supported"), cov("cover_letter", "paragraphs[0]", "supported", [f"{PV}:job-01"]),
                          cov("cover_letter", "paragraphs[1]", "no_factual_claim")])
        self.assertIn("must name the refs", " ".join(validate_review(no_refs, {}, self.D, PROFILE, "r")[2]))

    def test_the_judge_gets_no_scout_conclusion_or_preparer_justification(self):
        req = build_request("m", POSTING, PROFILE, self.D, 100)
        payload = json.loads(req["input"][0]["content"])
        self.assertEqual(set(payload), {"posting", "profile_version", "evidence", "documents"})
        p = payload["documents"][1]["passages"][0]
        self.assertEqual(set(p), {"location", "text", "writer_cited_refs"})  # citations are labelled claims, not proof
        self.assertIn("claims to check, not proof", req["instructions"])

    def test_the_three_call_limit_is_unchanged(self):
        from aiapply import live
        self.assertEqual(live.MAX_REVIEWS, 3)

    def test_expected_outcomes_were_recorded_first(self):
        data = json.loads((REPO_ROOT / "evals/evidence_review_mechanics.json").read_text(encoding="utf-8"))
        self.assertTrue(data["written_before_running"])
        self.assertEqual(len(data["cases"]), 12)


if __name__ == "__main__":
    unittest.main()
