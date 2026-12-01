"""Samwise Gamgee demonstration profile: import, line-level evidence, and two contrasting SCRIPTED selections.

The Preparer and Scout choices come from tests/samwise_fixture.py (written by a test author). These tests check the
mechanics (import fidelity, addressable lines with their context, line-level plans and citations, real page counts,
the plan/citation release check), not model reasoning or tailoring quality. No model call; no key.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.candidates import get_candidate
from aiapply.evidence import REPO_ROOT, parse_profile
from aiapply.ingest import ingest
from aiapply.live import Workspace
from tests import samwise_fixture as fx

SOURCE = REPO_ROOT / "data/candidate/profiles/samwise_gamgee_resume_profile.md"
PW = "correct horse battery staple"


class TestImport(unittest.TestCase):
    def test_source_is_the_recorded_commit_and_the_built_in_is_its_normal_conversion(self):
        import hashlib
        entry = next(c for c in json.loads((REPO_ROOT / "data/candidate/candidates.json").read_text(encoding="utf-8"))
                     ["candidates"] if c["candidate_id"] == "samwise-gamgee")
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), entry["source"]["sha256"])
        r = ingest(SOURCE.read_text(encoding="utf-8"))
        self.assertEqual(r.category, "suitable_for_search")
        from tests.test_ingest import same_conversion
        self.assertTrue(same_conversion(r.canonical_text, (REPO_ROOT / entry["path"]).read_text(encoding="utf-8")))
        self.assertTrue(any("not used as evidence" in n for n in r.notes))  # front-matter fields are named

    def test_no_information_is_lost_and_no_contact_detail_is_evidence(self):
        src = SOURCE.read_text(encoding="utf-8")
        prof = get_candidate("samwise-gamgee").profile
        evidence = json.dumps(prof.evidence_for_model(), ensure_ascii=False)
        for secret in ("555-0147", "samwise.gamgee@example.com", "Smithsonian", "use_mode", "resume_rag_profile"):
            self.assertNotIn(secret, evidence)
        self.assertEqual(prof.contact.get("Name"), "Samwise Gamgee")
        canon = (REPO_ROOT / "data/candidate/profiles/samwise_gamgee.md").read_text(encoding="utf-8")
        body = src.split("## Education", 1)[1]  # everything after the front matter and contact header
        for raw in body.split("\n"):
            core = raw.strip().lstrip("-#*• ").strip()
            if core and core != "Professional experience":  # section names are normalised, content is not
                self.assertIn(core, canon, raw)
        sections = {r.section for r in prof.records}
        self.assertEqual(sections, {"education", "work", "project", "skill"})
        self.assertEqual(sum(r.section == "project" for r in prof.records), 12)

    def test_the_front_matter_and_contact_header_rules_leave_other_profiles_unchanged(self):
        for path in ("renata_okafor_career_profile.txt", "renata_okafor_resume.txt"):
            text = (REPO_ROOT / "data/candidate/profiles" / path).read_text(encoding="utf-8")
            from aiapply.ingest import INGEST_VERSION  # the converter version changed (INC-020); the conversion did not
            self.assertIn(f"converted_by: {INGEST_VERSION}\n", ingest(text).canonical_text)
        self.assertEqual(get_candidate("renata-okafor").profile.version,
                         parse_profile((REPO_ROOT / "data/candidate/profiles/renata_okafor.md")
                                       .read_text(encoding="utf-8")).version)


class TestLineRefs(unittest.TestCase):
    def setUp(self):
        self.prof = get_candidate("samwise-gamgee").profile

    def test_each_accomplishment_is_addressable_with_its_context(self):
        rec = self.prof.resolve(f"{self.prof.version}:job-02.9")
        self.assertIn("Pinecrest Beverage Systems — IT Administrator & Production Engineer", rec.text)
        self.assertIn("Dates: 2017–2024", rec.text)
        self.assertIn("Designed the production facility layout", rec.text)
        self.assertNotIn("Microsoft 365", rec.text)  # only that accomplishment
        course = self.prof.resolve(f"{self.prof.version}:edu-02.8").text
        self.assertIn("University of Texas at Dallas; completed 2018", course)  # institution and date kept
        self.assertIn("Systems Operations Management (SYSM 6334)", course)
        data = self.prof.resolve(f"{self.prof.version}:proj-03.1").text
        self.assertIn("Generated an eight-week production dataset", data)  # generated stays generated
        with self.assertRaises(KeyError):
            self.prof.get("job-02.99")

    def test_preparer_and_judge_views_give_line_refs_without_duplicating_text(self):
        view = {r["evidence_id"]: r for r in self.prof.evidence_with_items()}
        job = view["job-02"]
        self.assertNotIn("text", job)
        self.assertEqual(len(job["lines"]), 10)
        self.assertEqual(job["lines"][8]["ref"], f"{self.prof.version}:job-02.9")
        self.assertIn("text", view["skill-01"])  # a one-line record keeps its text
        from aiapply.judge import build_request
        from aiapply.postings import Posting
        req = build_request("gpt-5.4-mini", Posting("p", "t", "e", "l", "", "", "test", "text"), self.prof, {}, 100)
        self.assertIn(f"{self.prof.version}:job-02.9", json.dumps(req["input"]))

    def test_the_plan_check_covers_lines_by_their_own_entry_or_their_record(self):
        from aiapply.preparer.tools import PreparerWorld
        pv = self.prof.version

        def problems(plan_items, cited):
            content = {"summary": {"text": "x", "evidence_refs": []}, "sections": [{"heading": "E", "entries": [
                {"heading": "h", "subheading": "", "source_ref": cited[0], "bullets": [
                    {"text": "x", "evidence_refs": cited[1:]}]}]}]}
            ns = SimpleNamespace(evidence_plans=[{"version": "plan-v1", "items": plan_items}], require_plan=True,
                                 profile=self.prof, drafts={"r": SimpleNamespace(document="resume", content=content)})
            return PreparerWorld._plan_problems(ns, "r", "missing")
        rec = [{"evidence_ref": f"{pv}:job-02", "decision": "condense"}]
        # citing a line while the plan decides the record only as a whole: the record's decision covers the line
        # (closeout 2026-11-30: granularity alone is not refused)
        self.assertEqual(problems(rec, [f"{pv}:job-02", f"{pv}:job-02.9"]), [])
        lines = rec + [{"evidence_ref": f"{pv}:job-02.{n}", "decision": "include" if n == 9 else "omit"}
                       for n in range(3, 11)]
        self.assertEqual(problems(lines, [f"{pv}:job-02", f"{pv}:job-02.9"]), [])  # its own line entry covers it
        self.assertIn("marks omit", problems(lines, [f"{pv}:job-02", f"{pv}:job-02.3"])[0])  # a left-out line
        self.assertIn("does not list", " | ".join(problems([], [f"{pv}:job-02", f"{pv}:job-02.9"])))


class TestLineContextAndBypass(unittest.TestCase):
    def setUp(self):
        self.prof = get_candidate("samwise-gamgee").profile
        self.pv = self.prof.version

    def test_a_selected_project_line_keeps_qualifications_stated_on_other_lines(self):
        cases = {"proj-03.4": "Generated an eight-week production dataset",  # generated data
                 "proj-02.3": "rather than claiming validated hydrodynamic performance",  # unvalidated result
                 "proj-06.4": "Created a six-month event dataset",  # created data; the line itself says hypotheses
                 "proj-01.2": "Contributed to the University of New Hampshire ROV team",  # a team contribution
                 "proj-07.2": "multi-class image-classification course project",  # coursework
                 "edu-01.5": "expected 2026"}  # a degree not yet completed
        for ref, wording in cases.items():
            text = self.prof.resolve(f"{self.pv}:{ref}").text
            self.assertIn(wording, text, ref)
            self.assertIn(f"Selected line ({ref}):", text)
        work = self.prof.resolve(f"{self.pv}:job-02.9").text  # a job keeps where/when, not unrelated duties
        self.assertIn("Dates: 2017–2024", work)
        self.assertNotIn("Microsoft 365", work)
        self.assertIn("under senior engineer review", self.prof.resolve(f"{self.pv}:job-03.4").text)

    def test_citing_the_parent_record_cannot_bypass_a_line_omission(self):
        from aiapply.preparer.tools import PreparerWorld
        pv, prof = self.pv, self.prof
        layout = prof.items("job-02")[8][1]  # job-02.9, the line-layout accomplishment

        def problems(plan_items, bullets):
            content = {"summary": {"text": "x", "evidence_refs": []}, "sections": [{"heading": "E", "entries": [
                {"heading": "h", "subheading": "", "source_ref": f"{pv}:job-02", "bullets": bullets}]}]}
            ns = SimpleNamespace(evidence_plans=[{"version": "plan-v1", "items": plan_items}], require_plan=True,
                                 profile=prof, drafts={"r": SimpleNamespace(document="resume", content=content)})
            return " | ".join(PreparerWorld._plan_problems(ns, "r", "missing"))
        plan = [{"evidence_ref": f"{pv}:job-02", "decision": "condense"},
                {"evidence_ref": f"{pv}:job-02.9", "decision": "omit"},
                {"evidence_ref": f"{pv}:job-02.8", "decision": "include"}]
        self.assertEqual(problems(plan, [{"text": prof.items("job-02")[7][1], "evidence_refs": [f"{pv}:job-02.8"]}]), "")
        via_parent = problems(plan, [{"text": layout, "evidence_refs": [f"{pv}:job-02"]}])
        self.assertIn("as a whole record", via_parent)
        self.assertIn("repeat", via_parent)  # the omitted line's own text is caught too
        reworded = problems(plan, [{"text": "Laid out the bottling line.", "evidence_refs": [f"{pv}:job-02"]}])
        self.assertIn("as a whole record", reworded)
        whole = [{"evidence_ref": f"{pv}:job-02", "decision": "include"}]  # no line entries: the record may be cited
        self.assertEqual(problems(whole, [{"text": layout, "evidence_refs": [f"{pv}:job-02"]}]), "")


class TestBaselineWithoutComparator(unittest.TestCase):
    def test_the_experiment_harness_dry_run_builds_baselines_and_skips_the_paid_comparator(self):
        """SCRIPTED dry run of evals/samwise_live/run_live_preparations.py (no key, no ledger)."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "run_live_preparations", REPO_ROOT / "evals/samwise_live/run_live_preparations.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = Path(tempfile.mkdtemp(prefix="aiapply-samwise-dry-"))
        self.addCleanup(shutil.rmtree, out, True)
        env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY" and not k.startswith("AIAPPLY_")}
        env["AIAPPLY_NO_DOTENV"] = "1"
        with mock.patch.dict(os.environ, env, clear=True):
            r = mod.run("dry-run", out)
        self.assertEqual([a["status"] for a in r["attempts"]], ["queued", "queued"])
        for a in r["attempts"]:
            d = Path(a["out_dir"])
            self.assertEqual(json.loads((d / "comparison.json").read_text(encoding="utf-8"))["status"],
                             "not_run_not_requested")
            base = json.loads((d / "baseline/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(base.get("model_calls", 0), 0)


class TestTwoContrastingSelections(unittest.TestCase):
    """SCRIPTED (tests/samwise_fixture.py): the mechanics of two different selections, not their quality."""

    @classmethod
    def setUpClass(cls):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY",) and not k.startswith("AIAPPLY_")}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.samwise_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.samwise_fixture:sources", AIAPPLY_NO_DOTENV="1",
                   AIAPPLY_COMPARISON_SEED="1", AIAPPLY_FIXTURE_COMPARE="A")
        cls.patch = mock.patch.dict(os.environ, env, clear=True)
        cls.patch.start()
        cls.root = Path(tempfile.mkdtemp(prefix="aiapply-samwise-"))
        app = AppStore(cls.root)
        app.add_account("alice", PW, "Alice")
        cls.w = Workspace(app, app.sign_in("alice", PW)[0])
        chk = cls.w.check_upload(SOURCE.name, SOURCE.read_bytes())
        cls.upload_status = (chk.status, chk.profile_id)
        cls.pid = chk.profile_id
        cls.w.find_jobs(cls.pid)
        rows = {r["posting_id"]: r for r in cls.w.recommendations(cls.pid)}
        cls.runs = {pid: cls.w.prepare(cls.pid, rows[pid]["search_dir"], pid) for pid in (fx.ANALYTICS, fx.PRODUCTION)}

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        shutil.rmtree(cls.root, ignore_errors=True)

    def plans(self, pid):
        return self.w.comparison(self.pid, self.runs[pid]["run_id"])["evidence_plans"]

    def manifest(self, pid):
        return json.loads((Path(self.runs[pid]["out_dir"]) / "preparer-1/package/manifest.json").read_text(encoding="utf-8"))

    def test_the_upload_opens_the_built_in_profile_and_both_jobs_are_queued(self):
        self.assertEqual(self.upload_status, ("identical", "samwise-gamgee"))
        for pid, r in self.runs.items():
            self.assertEqual(r["status"], "queued", (pid, r.get("detail")))

    def test_real_page_counts_drive_a_second_plan_within_two_pages(self):
        for pid in self.runs:
            t = json.loads((Path(self.runs[pid]["out_dir"]) / "trace.json").read_text(encoding="utf-8"))
            pages = {e["result"]["version"]: e["result"]["measured_pages"] for e in t["timeline"]
                     if e.get("kind") == "observation" and e.get("tool") == "render_draft"}
            self.assertGreater(pages["resume-v1"], 2, pid)
            self.assertLessEqual(pages["resume-v2"], 2, pid)
            self.assertEqual(pages["cover_letter-v1"], 1)
            p = self.plans(pid)
            self.assertEqual([x["version"] for x in p], ["plan-v1", "plan-v2"])
            self.assertTrue(any(c["from"] == "include" and c["to"] == "omit" for c in p[1]["changes"]))
            self.assertTrue(all("Dropped to fit two pages" in x["reason"] for x in p[1]["items"]
                                if any(c["evidence_ref"] == x["evidence_ref"] and c["to"] == "omit"
                                       for c in p[1]["changes"])))

    def test_the_two_jobs_select_different_accomplishments_with_job_specific_reasons(self):
        latest = {pid: {x["evidence_ref"].split(":")[1]: x for x in self.plans(pid)[-1]["items"]} for pid in self.runs}
        a, b = latest[fx.ANALYTICS], latest[fx.PRODUCTION]
        self.assertEqual((a["job-02.9"]["decision"], b["job-02.9"]["decision"]), ("omit", "include"))  # line layout
        self.assertEqual((a["job-01.3"]["decision"], b["job-01.3"]["decision"]), ("include", "omit"))  # extraction
        self.assertEqual((a["proj-03"]["decision"], b["proj-03"]["decision"]), ("omit", "include"))  # SPC project
        self.assertEqual((a["proj-06"]["decision"], b["proj-06"]["decision"]), ("include", "omit"))  # funnel project
        self.assertEqual((a["job-02"]["decision"], b["job-02"]["decision"]), ("condense", "include"))
        self.assertNotEqual(a["job-02"]["reason"], b["job-02"]["reason"])
        for plan in (a, b):
            self.assertTrue(all(x["reason"] for x in plan.values()))
            self.assertTrue(any("." in k for k in plan))  # line-level entries
        cited = {pid: {r.split(":")[1] for d in self.manifest(pid)["documents"].values() for r in d["evidence_refs"]}
                 for pid in self.runs}
        self.assertIn("job-02.9", cited[fx.PRODUCTION])
        self.assertNotIn("job-02.9", cited[fx.ANALYTICS])
        self.assertIn("job-01.3", cited[fx.ANALYTICS])
        for pid, plan in ((fx.ANALYTICS, a), (fx.PRODUCTION, b)):  # nothing cited that the plan leaves out
            for ref in cited[pid]:
                d = plan.get(ref, {}).get("decision") or plan.get(ref.split(".")[0], {}).get("decision")
                self.assertIn(d, ("include", "condense"), (pid, ref))

    def test_coursework_and_generated_data_keep_their_wording(self):
        prof = get_candidate("samwise-gamgee").profile
        for pid in self.runs:
            resume = json.loads((Path(self.runs[pid]["out_dir"]) / "preparer-1/package/resume.json")
                                .read_text(encoding="utf-8"))
            for sec in resume["content"]["sections"] if "content" in resume else resume["sections"]:
                for ent in sec["entries"]:
                    for b in ent["bullets"]:
                        for ref in b["evidence_refs"]:
                            eid = ref.split(":")[1]
                            if "." in eid:  # a selected line is quoted exactly: courses stay courses
                                self.assertEqual(b["text"], dict(prof.items(eid.split(".")[0]))[eid], eid)
        text = {pid: json.dumps(json.loads((Path(self.runs[pid]["out_dir"]) / "preparer-1/package/resume.json")
                                           .read_text(encoding="utf-8")), ensure_ascii=False) for pid in self.runs}
        self.assertIn("Generated an eight-week production dataset", text[fx.PRODUCTION])
        self.assertIn("Built a sourcing dataset", text[fx.PRODUCTION])
        self.assertIn("Created a six-month event dataset", text[fx.ANALYTICS])
        self.assertIn("(SYSM 6334)", text[fx.PRODUCTION])
        self.assertIn("(BUAN 6320)", text[fx.ANALYTICS])


if __name__ == "__main__":
    unittest.main()
