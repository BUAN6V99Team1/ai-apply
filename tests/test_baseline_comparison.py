"""Rule-based baseline, blinded comparison, and the model-recorded evidence plan (offline; SCRIPTED model outputs).

These tests check mechanics: what is generated, from which inputs, what is recorded, and what is never sent. They do
not measure live evidence-selection quality, Judge or comparison accuracy, or resistance to prompt injection.
"""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from aiapply import comparison
from aiapply.baseline import BASELINE_VERSION, build, generate, rank_postings
from aiapply.evidence import load_profile
from aiapply.postings import load_posting
from aiapply.preparer.render import ReportLabRenderer
from tests import live_fixture
from tests.test_live_service import Base

DANA = "dana-whitcombe"


class Prep(Base):
    def prepare(self, compare="A", seed="1", **env):
        self.search()
        a = self.w.recommendations(DANA)[0]
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_COMPARE": compare, "AIAPPLY_COMPARISON_SEED": seed, **env}):
            r = self.w.prepare(DANA, a["search_dir"], a["posting_id"])
        return r, a

    def trace(self, r):
        return json.loads((Path(r["out_dir"]) / "trace.json").read_text(encoding="utf-8"))


class TestBaselineInPreparation(Prep):
    def test_both_approaches_get_the_same_inputs_and_the_baseline_comes_first(self):
        r, a = self.prepare()
        self.assertEqual(r["status"], "queued")
        c = self.w.comparison(DANA, r["run_id"])
        b = c["baseline"]
        self.assertEqual((b["status"], b["model_calls"], b["baseline_version"]), ("completed", 0, BASELINE_VERSION))
        t = self.trace(r)
        kinds = [e["kind"] for e in t["timeline"]]  # this run's events only
        self.assertLess(kinds.index("baseline"), kinds.index("tool_call"))  # generated before the Preparer started
        review = next(e for e in t["timeline"] if e.get("kind") == "review")
        fp = c["comparison"]["fingerprints"]
        self.assertEqual(fp["additional_evidence_sha256"], review["reviewed"]["additional_evidence_sha256"])
        self.assertEqual(fp["additional_evidence_sha256"], b["inputs"]["additional_evidence_sha256"])
        self.assertEqual((fp["profile_version"], b["inputs"]["profile_version"]),
                         (review["reviewed"]["profile_version"],) * 2)
        for d in ("resume", "cover_letter"):
            self.assertTrue(b["documents"][d]["within_limit"])

    def test_the_baseline_does_not_depend_on_the_agents_work(self):
        r, a = self.prepare()
        bdir = Path(self.w.comparison(DANA, r["run_id"])["baseline_dir"])
        prof = load_profile()
        posting = self._posting(a)
        snap = self._snapshot(a)
        alone = build(prof, snap, posting)
        self.assertEqual(json.loads((bdir / "resume.json").read_text(encoding="utf-8")), alone[0])
        self.assertEqual(json.loads((bdir / "cover_letter.json").read_text(encoding="utf-8")), alone[1])

    def _posting(self, a):
        from aiapply.workspace import _posting_for
        entry = json.loads((Path(a["search_dir"]) / a["brief_file"]).read_text(encoding="utf-8"))
        return _posting_for(entry)[0]

    def _snapshot(self, a):
        from aiapply.memory import MemoryStore
        p = self._posting(a)
        return MemoryStore(self.w._space()).additional_evidence(DANA, p.posting_id, p.text)

    def test_reopening_and_reusing_never_regenerates_or_calls_a_model(self):
        r, a = self.prepare()
        n = self.provider_calls()
        for _ in range(3):
            self.w.comparison(DANA, r["run_id"])  # browsing reads files only
        self.assertEqual(self.provider_calls(), n)
        from aiapply.workspace import _baseline_for
        cache = self.w._space().root / "baselines"
        self.assertEqual(len(list(cache.iterdir())), 1)  # stored once for these exact inputs
        again = _baseline_for(self.root / "copy", load_profile(), self._snapshot(a), self._posting(a), None,
                              "2026-11-28", cache)
        self.assertTrue(again["reused"])  # same profile version, evidence snapshot, posting text and rules
        self.assertEqual(self.provider_calls(), n)

    def test_historical_runs_have_no_baseline(self):
        self.search()
        rows = self.w.history(DANA)
        prep_runs = [x for x in rows if x["kind"] == "preparation"]
        self.assertEqual(prep_runs, [])  # nothing is backfilled for runs that never prepared


class TestComparisonOutcomes(Prep):
    def outcome(self, compare, seed="1"):
        r, _ = self.prepare(compare, seed)
        return r, self.w.comparison(DANA, r["run_id"])["comparison"]

    def test_agent_win_baseline_win_tie_and_neither(self):
        expected = {("A", "1"): "agentic", ("B", "1"): "baseline", ("A", "0"): "baseline", ("tie", "1"): "tie",
                    ("neither", "1"): "neither_acceptable"}
        for (out, seed), want in expected.items():
            with self.subTest(outcome=out, seed=seed):
                self.setUp()
                r, c = self.outcome(out, seed)
                self.assertEqual((c["status"], c["preferences"]), ("completed", {"resume": want, "cover_letter": want}))
                self.assertIsNone(c["preferred"])  # no pair-level verdict is derived from the two documents
                self.assertEqual(r["status"], "queued")  # the comparison never changes the application result

    def test_each_document_gets_its_own_verdict_reasons_and_examples(self):
        r, c = self.outcome("A/tie", "1")
        self.assertEqual(c["preferences"], {"resume": "agentic", "cover_letter": "tie"})
        self.assertEqual((c["rubric_version"], c["output_format"]), (comparison.COMPARISON_RUBRIC_VERSION, "per-document-2026-11-29"))
        for doc in ("resume", "cover_letter"):
            self.assertTrue(c["reasons"][doc])
            self.assertTrue(c["examples"][doc] and c["examples"][doc][0]["approach"] in ("agentic", "baseline"))
            self.assertEqual(set(c["factually_acceptable"][doc]), {"agentic", "baseline"})

    def test_an_example_that_is_not_in_the_document_invalidates_the_comparison(self):
        from aiapply import comparison as comp
        pairs = {s: {"resume": {"summary": {"text": "Built weekly SQL reports.", "evidence_refs": []}, "sections": []},
                     "cover_letter": {"paragraphs": [{"text": "I am applying for the role.", "evidence_refs": []}]}}
                 for s in ("A", "B")}
        ok = {"factually_acceptable": True, "unsupported_claims": [], "scores": {k: 4 for k in comp.CRITERIA}}
        doc = {"A": ok, "B": ok, "preference": "A", "reasons": ["A is clearer."],
               "examples": [{"side": "A", "excerpt": "Built weekly SQL reports", "point": "concrete"}]}
        good = {"resume": doc, "cover_letter": {**doc, "examples": [{"side": "B", "excerpt": "applying for the role",
                                                                      "point": "direct"}]}}
        self.assertEqual(comp.validate(json.dumps(good), pairs)[1], [])
        bad = json.loads(json.dumps(good))
        bad["resume"]["examples"][0]["excerpt"] = "Led a team of ten"
        self.assertIn("example 1 excerpt does not occur", " ".join(comp.validate(json.dumps(bad), pairs)[1]))
        bad = json.loads(json.dumps(good))
        bad["cover_letter"]["reasons"] = []
        self.assertTrue(comp.validate(json.dumps(bad), pairs)[1])  # a verdict needs at least one reason
        bad = json.loads(json.dumps(good))
        bad["resume"]["A"]["factually_acceptable"] = False
        self.assertIn("not factually acceptable", " ".join(comp.validate(json.dumps(bad), pairs)[1]))

    def test_invalid_and_failed_comparisons_are_recorded_not_repaired(self):
        r, c = self.outcome("invalid")
        self.assertEqual(c["status"], "invalid")
        self.assertTrue(c["problems"])
        self.setUp()
        r, c = self.outcome("none")  # the scripted provider has no step: the request fails before sending
        self.assertEqual(c["status"], "failed")
        self.assertEqual(r["status"], "queued")

    def test_blinded_input_and_correct_mapping(self):
        r, c = self.outcome("A", seed="0")
        self.assertEqual(c["order"], {"A": "baseline", "B": "agentic"})
        req = live_fixture.CALLS[-1]["provider"].requests[-1]
        self.assertIn("compare two application document pairs", req["instructions"][:80])
        body = req["input"][0]["content"].lower()
        for word in ("agentic", "rule-based", "preparer", "no model", "baseline (", '"approach"', '"order"'):
            self.assertNotIn(word, body)  # ("baseline" alone occurs in Dana's evidence: "baseline dwell-time")
        self.assertEqual(sorted(json.loads(req["input"][0]["content"])["pairs"]), ["A", "B"])
        self.assertEqual(c["preferences"]["resume"], "baseline")  # "A" maps back through the recorded order

    def test_insufficient_budget_skips_the_comparison_and_keeps_the_application(self):
        from aiapply import comparison as comp
        with mock.patch.object(comp, "MAX_OUTPUT_TOKENS", 10_000_000):  # its reservation cannot fit any balance
            r, c = self.outcome("A")
        self.assertEqual(r["status"], "queued")
        self.assertEqual((c["status"], c["detail"]), ("not_run_budget", "Comparison not run: spending limit reached."))

    def test_a_failed_preparation_is_an_operational_failure_not_a_comparison(self):
        r, _ = self.prepare(AIAPPLY_FIXTURE_JUDGE="blocked")
        c = self.w.comparison(DANA, r["run_id"])["comparison"]
        self.assertEqual(c["status"], "not_run_missing_documents")
        self.assertIn("agentic", c["detail"])


class TestNoInAppPreferenceForm(Prep):
    """The in-app "Your own assessment" form was removed (2026-11-30): nothing collects or reads those records."""

    def test_no_submission_path_and_nothing_reads_old_rows(self):
        r, _ = self.prepare("A")
        self.assertFalse(hasattr(self.w, "record_comparison_feedback"))
        from aiapply.accountspace import AccountSpace
        self.assertFalse(hasattr(AccountSpace, "add_comparison_feedback"))
        self.assertFalse(hasattr(AccountSpace, "comparison_feedback"))
        space = self.w._space()
        with space.conn() as c:  # an older row (if any existed) stays inert
            c.execute("INSERT INTO comparison_feedback(profile_id, run_id, verdict, preferred, explanation, saw_judge, "
                      "username, created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (DANA, r["run_id"], "disagree", "baseline", "old note", 1, "alice", "2026-11-29T00:00:00Z"))
        out = self.w.comparison(DANA, r["run_id"])
        self.assertNotIn("feedback", out)
        self.assertNotIn("old note", json.dumps(out, default=str))
        app_src = (Path(__file__).resolve().parents[1] / "streamlit_app.py").read_text(encoding="utf-8")
        for gone in ("Your own assessment", "Save my assessment", "Compared with the reviewer's verdict"):
            self.assertNotIn(gone, app_src)


class TestEvidencePlan(Prep):
    def test_the_plan_is_recorded_by_the_model_and_matches_the_citations(self):
        r, _ = self.prepare()
        plans = self.w.comparison(DANA, r["run_id"])["evidence_plans"]
        self.assertEqual([p["version"] for p in plans], ["plan-v1"])
        t = self.trace(r)
        call = next(e for e in t["timeline"] if e.get("kind") == "tool_call" and e.get("tool") == "record_evidence_plan")
        self.assertEqual(call["actor"], "preparer model")  # a model tool call, not a UI reconstruction
        decisions = {x["evidence_ref"]: x["decision"] for x in plans[0]["items"]}
        pkg = json.loads((Path(r["out_dir"]) / "preparer-1/package/manifest.json").read_text(encoding="utf-8"))
        cited = {ref for d in pkg["documents"].values() for ref in d["evidence_refs"]}
        self.assertTrue(cited and all(decisions.get(ref) in ("include", "condense") for ref in cited))


class TestPlanChangesAfterPageLimit(unittest.TestCase):
    def test_a_measured_overflow_leads_to_a_new_plan_version_and_omitted_refs_cannot_be_cited(self):
        import tempfile
        from aiapply.preparer.tools import PreparerWorld
        from tests.preparer_fixtures import brief_for, overlong_resume
        OVERLONG = overlong_resume()
        prof, posting = load_profile(), load_posting("jp-2026-0388")
        tmp = tempfile.mkdtemp(prefix="aiapply-plan-")
        w = PreparerWorld(profile=prof, posting=posting, brief=brief_for(), renderer=ReportLabRenderer(),
                          out_dir=Path(tmp), as_of="2026-11-28", run_label="SCRIPTED", workflow_run_id="wf",
                          require_plan=True)
        pv = prof.version
        refs = sorted({r for s in OVERLONG["sections"] for e in s["entries"] for b in e["bullets"]
                       for r in b["evidence_refs"]} | set(OVERLONG["summary"]["evidence_refs"]))
        call = lambda name, **kw: w.execute(name, json.dumps({**kw, "why": "SCRIPTED"}))  # noqa: E731
        v1 = call("record_evidence_plan", items=[{"evidence_ref": r, "decision": "include", "priority": 2,
                                                  "reason": "SCRIPTED: relevant."} for r in refs], change_note="")
        self.assertEqual(v1.output["saved"], "plan-v1")
        self.assertTrue(call("save_resume_draft", **OVERLONG).ok)
        measured = call("render_draft", version="resume-v1").output
        self.assertGreater(measured["measured_pages"], 2)  # real rendering, over the limit
        drop = f"{pv}:proj-03"
        v2 = call("record_evidence_plan", change_note="SCRIPTED: the résumé measured over two pages; drop the "
                                                      "least relevant project.",
                  items=[{"evidence_ref": r, "decision": "omit" if r == drop else "include", "priority": 2,
                          "reason": "SCRIPTED: least relevant here." if r == drop else "SCRIPTED: relevant."}
                         for r in refs])
        self.assertEqual(v2.output["changes"], [{"evidence_ref": drop, "from": "include", "to": "omit",
                                                 "priority_from": 2, "priority_to": 2, "reason": "SCRIPTED: least relevant here."}])
        self.assertEqual([p["version"] for p in w.evidence_plans], ["plan-v1", "plan-v2"])  # both kept
        problems = w._plan_problems("resume-v1", "cover_letter-v1")
        self.assertTrue(any(drop in p and "marks omit" in p for p in problems))  # the old draft still cites it


class TestDiscoveryComparison(Base):
    def test_a_search_gets_a_zero_model_ranking_labelled_as_keyword_matching(self):
        r = self.search()
        d = self.w.discovery_comparison(DANA, r["run_id"])
        self.assertEqual(d["model_calls"], 0)
        self.assertIn("not a verified qualification assessment", d["label"])
        self.assertTrue(all("scout_disposition" in x and "rule_match" in x for x in d["read_subset"]["ranking"]))
        self.assertIn("cannot measure discovery quality", d["read_subset"]["scope"])
        self.assertIn("no labelled reference answers", d["note"])

    def test_the_listing_level_ranking_covers_the_whole_initial_pool_independent_of_the_scout(self):
        from tests.live_fixture import NORTH_POSTINGS, SOUTH_POSTINGS
        r = self.search()
        d = self.w.discovery_comparison(DANA, r["run_id"])
        ll = d["listing_level"]
        self.assertEqual(ll["listings"], len(NORTH_POSTINGS) + len(SOUTH_POSTINGS) - 3)  # all U.S./unknown listings
        self.assertIn("title and location only", ll["scope"])
        self.assertEqual(d["discovery_rules_version"], "discovery-rules-2026-11-29")
        out = Path(self.w.run(r["run_id"])[1])
        pool = json.loads((out / "listing_pool.json").read_text(encoding="utf-8"))["listings"]
        self.assertEqual(len(pool), ll["listings"])
        self.assertFalse({"text", "content", "description"} & set(pool[0]))  # listing fields only
        # ranking from the pool alone equals the stored one: no Scout selection or verdict feeds it
        from aiapply.baseline import rank_listings
        self.assertEqual(rank_listings(load_profile(), pool)[:50], ll["top"])
        self.assertTrue(all(x["listing_rank"] for x in ll["scout_read"]))

    def test_the_comparison_adds_no_network_requests(self):
        from tests import live_fixture as lf
        clients = []
        real = lf.sources

        def counting(employers):
            reg, client = real(employers)
            clients.append(client)
            return reg, client
        with mock.patch.object(lf, "sources", counting):
            r = self.search()
        n = clients[0].requests
        out = Path(self.w.run(r["run_id"])[1])
        from aiapply.baseline import write_discovery_comparison
        pool = json.loads((out / "listing_pool.json").read_text(encoding="utf-8"))["listings"]
        write_discovery_comparison(load_profile(), out, pool)  # rerunning it reads saved files only
        self.assertEqual(clients[0].requests, n)

    def test_an_older_search_without_a_saved_pool_says_so(self):
        import tempfile
        from aiapply.baseline import write_discovery_comparison
        d = Path(tempfile.mkdtemp(prefix="aiapply-old-search-"))
        (d / "scout_session.json").write_text(json.dumps({"posting_snapshots": {
            "a": {"title": "Operations Analyst", "employer": "E", "text": "Requirements\n- SQL"}}}), encoding="utf-8")
        out = write_discovery_comparison(load_profile(), d)
        self.assertIsNone(out["listing_level"])
        self.assertIn("did not save its initial listing pool", out["listing_level_note"])

    def test_rank_postings_is_deterministic(self):
        snaps = {"a": {"title": "Operations Analyst", "employer": "E", "text": "Requirements\n- SQL and Power BI reporting"},
                 "b": {"title": "Nurse", "employer": "H", "text": "Requirements\n- RN license and ICU experience"}}
        one, two = rank_postings(load_profile(), snaps), rank_postings(load_profile(), snaps)
        self.assertEqual(one, two)
        self.assertEqual(one[0]["posting_id"], "a")


class TestBaselineRules(unittest.TestCase):
    def test_every_resume_bullet_is_an_original_evidence_line(self):
        prof, posting = load_profile(), load_posting("jp-2026-0388")
        resume, letter, sel = build(prof, None, posting)
        lines = {l[2:].strip() for r in prof.records for l in r.text.splitlines() if l.startswith("- ")}
        lines |= {__import__("re").sub(r"^-\s+\*\*.+?:\*\*\s*", "", r.text).strip() for r in prof.records
                  if r.section == "skill"}
        for s in resume["sections"]:
            for e in s["entries"]:
                for b in e["bullets"]:
                    self.assertIn(b["text"], lines)
        self.assertEqual(sel["baseline_version"], BASELINE_VERSION)

    def test_conflicting_or_short_answers_are_not_used(self):
        from aiapply.additional_evidence import Snapshot, item_text
        def item(ref, ans, status="active"):
            q = "Have you planned outbound labor for a distribution center?"
            return {"ref": ref, "memory_id": ref, "version": 1, "status": status, "topic": "labor", "question": q,
                    "answer": ans, "restriction": "", "text": item_text(q, ans, ""), "asked_for": {}}
        snap = Snapshot([item("ae:mem-aa@v1", "Yes"), item("ae:mem-bb@v1", "I planned outbound labor hours for two shifts weekly.", "conflicting")])
        resume, letter, sel = build(load_profile(), snap, load_posting("jp-2026-0388"))
        self.assertNotIn("ae:", json.dumps(resume) + json.dumps(letter))
        snap2 = Snapshot([item("ae:mem-cc@v1", "I planned outbound labor hours for two shifts every week.")])
        resume, letter, sel = build(load_profile(), snap2, load_posting("jp-2026-0388"))
        self.assertIn("ae:mem-cc@v1", json.dumps(letter))
        self.assertIn("I planned outbound labor hours for two shifts every week.", json.dumps(letter))
        self.assertNotIn("Have you planned outbound labor", json.dumps(resume) + json.dumps(letter))  # no Q/A markup


if __name__ == "__main__":
    unittest.main()


class TestBaselinePresentation(unittest.TestCase):
    """baseline-rules-2026-11-30: no raw title strings in the summary, no empty headings, relevance-gated
    certifications and courses, conservative answer handling."""

    def renata(self):
        from types import SimpleNamespace
        prof = load_profile("data/candidate/profiles/renata_okafor.md")
        post = SimpleNamespace(posting_id="fx-1", title="Distribution Operations Analyst II", employer="North Fixture Co",
                               text=live_fixture.description("Distribution Operations Analyst II", "North Fixture Co"))
        return prof, post, build(prof, None, post)

    def test_the_summary_names_roles_in_words_not_raw_title_strings(self):
        _, _, (resume, _, _) = self.renata()
        s = resume["summary"]["text"]
        self.assertNotIn(" | ", s)
        self.assertIn("Distribution Operations Manager at Granite Peak Retail", s)
        self.assertNotRegex(s, r"20\d\d")  # no dates copied from title lines

    def test_no_entry_is_a_heading_without_lines(self):
        _, _, (resume, _, _) = self.renata()
        for sec in resume["sections"]:
            for e in sec["entries"]:
                self.assertTrue(e["bullets"], e["heading"])
                self.assertNotEqual(e["heading"], sec["heading"])

    def test_certifications_and_courses_are_kept_only_when_relevant(self):
        prof, _, (_, _, sel) = self.renata()
        d = {x["ref"].split(":")[1]: x for x in sel["ranking"]}
        self.assertEqual(d["cert-02"]["decision"], "omit")  # OSHA card: no posting term, no certification asked for
        self.assertIn("certification sharing no", d["cert-02"]["rule"])
        self.assertNotEqual(d["cert-01"]["decision"], "omit")  # CSCP shares the supply-chain requirement
        self.assertNotEqual(d["edu-01"]["decision"], "omit")  # degrees always
        self.assertEqual(d["job-05"]["decision"], "omit")  # older, unrelated role

    def test_answers_are_rendered_only_when_affirmative_and_unhedged(self):
        from aiapply.baseline import answer_verdict
        cases = {"Yes": False, "Yes, Class II.": False, "No, it lapsed in 2019.": False,
                 "I have not configured WMS slotting rules myself at work.": False,
                 "Some experience with SQL reporting at my last two jobs.": False,
                 "I didn't lead it, but I booked inbound slots with carriers.": False,
                 "Yes. During the 2023 pilot I booked inbound slots with carrier dispatchers.": True}
        for a, ok in cases.items():
            stmt, why = answer_verdict(a)
            self.assertEqual(stmt is not None, ok, a)
            self.assertEqual(bool(why), not ok, a)

    def test_every_considered_answer_is_logged_with_its_question_and_reason(self):
        from types import SimpleNamespace
        prof, post, _ = self.renata()
        items = [{"ref": "ae:mem-a@v1", "status": "active", "question": "Do you hold a forklift certification?",
                  "answer": "Yes", "text": "Question: Do you hold a forklift certification?\nAnswer: Yes"}]
        snap = SimpleNamespace(items=items, sha256="x")
        _, _, sel = build(prof, snap, post)
        log = sel["answers"]
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["question"], "Do you hold a forklift certification?")
        self.assertFalse(log[0]["rendered"])
        self.assertIn("without the question", log[0]["note"])
