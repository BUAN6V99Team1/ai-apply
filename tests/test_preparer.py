"""Offline Preparer tests.

Renderer used: the REAL ReportLab renderer with pypdf page measurement, except
where a test uses ``FailingRenderer`` (a test double). Every model choice here is
SCRIPTED, and every overlong draft is TEST-SUPPLIED.
"""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from aiapply.evidence import load_profile
from aiapply.postings import load_posting
from aiapply.preparer.agent import SeededDraft, run_preparer
from aiapply.preparer.render import ReportLabRenderer, RenderError
from aiapply.preparer.tools import PreparerWorld
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import (COMPACT_RESUME, ONE_PAGE_LETTER, OVERLONG_LABEL, PV, brief_for,
                                     overlong_letter, overlong_resume)


class FailingRenderer:
    """TEST DOUBLE: simulates an unavailable or broken renderer."""

    name = "failing-test-double"

    def render(self, document, draft, context):
        raise RenderError("simulated renderer failure (test double)")


CLEAN_JUDGE = {"agent": "judge", "text": json.dumps({"findings": [], "summary": "SCRIPTED judge output: no issues."})}


def attach_scripted_judge(w, *judge_steps):
    """Bind the REAL judge code (request building, validation, binding) to SCRIPTED judge outputs."""
    from aiapply.agentcore import StepCounter
    from aiapply.judge import make_reviewer
    provider = ScriptedProvider(list(judge_steps))
    w.reviewer = make_reviewer(provider=provider, budget=Budget(0.10), steps=StepCounter(10), events=[],
                               profile=w.profile, posting=w.posting, model="gpt-5.4-mini", session="test")
    return provider


def world(tmp, renderer=None):
    return PreparerWorld(profile=load_profile(), posting=load_posting("jp-2026-0388"), brief=brief_for(),
                         renderer=renderer or ReportLabRenderer(), out_dir=Path(tmp), as_of="2026-11-16",
                         run_label="SCRIPTED", workflow_run_id="wf-test")


def call(w, name, **args):
    return w.execute(name, json.dumps({**args, "why": "SCRIPTED test"}))


def overlong_script():
    """SCRIPTED Preparer choices around a TEST-SUPPLIED 3-page résumé (seeded as resume-v1)."""
    s = lambda tool, **a: {"agent": "preparer", "call": tool, "arguments": {**a, "why": f"SCRIPTED: {tool}"}}
    return [
        s("read_posting", posting_id="jp-2026-0388"),
        s("render_draft", version="resume-v1"),
        s("inspect_render", version="resume-v1", page=3),
        s("save_cover_letter_draft", **ONE_PAGE_LETTER),
        s("render_draft", version="cover_letter-v1"),
        s("queue_for_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1", note="SCRIPTED: premature"),
        s("save_resume_draft", **COMPACT_RESUME),
        s("render_draft", version="resume-v2"),
        s("request_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1"),
        CLEAN_JUDGE,
        s("queue_for_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1", note="SCRIPTED: within limits"),
    ]


class TestOverlongRevisionPath(unittest.TestCase):
    """REAL renderer + SCRIPTED model choices: render 3 pages -> revise content -> re-render -> queue."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        provider = ScriptedProvider(overlong_script())
        cls.prun = run_preparer(brief_for(), provider, Budget(0.10), out_dir=Path(cls.tmp.name), workflow_run_id="wf-test",
                               as_of="2026-11-16", seeded_drafts=[SeededDraft("resume", overlong_resume(), label=OVERLONG_LABEL)])
        cls.provider = provider
        cls.obs = [s.get("observation", {}) for s in cls.prun.trace["steps"]]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_seeded_draft_is_labelled_test_supplied(self):
        seeded = self.prun.trace["seeded_drafts"][0]
        self.assertTrue(seeded["label"].startswith("TEST-SUPPLIED"))
        self.assertEqual(seeded["version"], "resume-v1")
        self.assertIn("SEEDED DRAFT, TEST-SUPPLIED", self.provider.requests[0]["input"][0]["content"])

    def test_real_render_measures_three_pages_and_model_sees_it(self):
        first = self.obs[1]
        self.assertEqual((first["version"], first["measured_pages"], first["within_limit"]), ("resume-v1", 3, False))
        self.assertEqual(first["renderer"], "reportlab")
        # The next request carries that observation back to the model.
        self.assertIn('"measured_pages":3', self.provider.requests[2]["input"][-1]["output"])

    def test_overlong_version_cannot_be_queued(self):
        refused = self.obs[5]
        self.assertIn("measured 3 pages", json.dumps(refused))

    def test_revision_is_recorded_with_before_and_after(self):
        saved = self.obs[6]
        self.assertEqual(saved["saved"], "resume-v2")
        ch = saved["changes_from_previous"]
        self.assertGreater(ch["characters_before"], ch["characters_after"])
        self.assertTrue(ch["removed_or_rewritten"])
        renders = {r["version"]: r["measured_pages"] for r in self.prun.trace["renders"]}
        self.assertEqual(renders["resume-v1"], 3)
        self.assertLessEqual(renders["resume-v2"], 2)
        for v in ("resume-v1", "resume-v2", "cover_letter-v1"):
            self.assertTrue((Path(self.tmp.name) / "renders" / f"{v}.pdf").exists())
            self.assertTrue((Path(self.tmp.name) / "drafts" / f"{v}.json").exists())

    def test_only_in_limit_versions_are_queued(self):
        self.assertEqual(self.prun.status, "queued")
        docs = self.prun.result["documents"]
        self.assertEqual(docs["resume"]["version"], "resume-v2")
        self.assertLessEqual(docs["resume"]["measured_pages"], 2)
        self.assertEqual(docs["cover_letter"]["measured_pages"], 1)
        self.assertEqual(self.prun.result["independent_judge"]["status"], "CLEAR")
        self.assertIn("UNAPPROVED", self.prun.result["approval"])


class TestPreparerContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = world(self.tmp.name)
        call(self.w, "read_posting", posting_id="jp-2026-0388")

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_page_resume_is_accepted(self):  # REAL renderer
        call(self.w, "save_resume_draft", **COMPACT_RESUME)
        call(self.w, "save_cover_letter_draft", **ONE_PAGE_LETTER)
        r1 = call(self.w, "render_draft", version="resume-v1").output
        r2 = call(self.w, "render_draft", version="cover_letter-v1").output
        self.assertEqual((r1["measured_pages"], r2["measured_pages"]), (1, 1))
        attach_scripted_judge(self.w, CLEAN_JUDGE)
        self.assertEqual(call(self.w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1").output["status"], "clear")
        res = call(self.w, "queue_for_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1", note="n")
        self.assertEqual(res.terminal, "queued")
        pkg = Path(self.tmp.name) / "package"
        for f in ("manifest.json", "resume.pdf", "cover_letter.pdf", "evidence_brief.md", "posting.md"):
            self.assertTrue((pkg / f).exists(), f)
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("not a verified live opportunity", manifest["posting"]["source_type"])
        self.assertIn("UNAPPROVED", manifest["approval"])

    def test_overlong_letter_is_refused(self):  # REAL renderer
        call(self.w, "save_resume_draft", **COMPACT_RESUME)
        call(self.w, "save_cover_letter_draft", **overlong_letter())
        call(self.w, "render_draft", version="resume-v1")
        r = call(self.w, "render_draft", version="cover_letter-v1").output
        self.assertEqual((r["measured_pages"], r["within_limit"]), (2, False))
        res = call(self.w, "queue_for_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1", note="n")
        self.assertIsNone(res.terminal)
        self.assertIn("cover_letter limit is 1-1", json.dumps(res.output))

    def test_render_of_old_version_does_not_qualify_edit(self):  # REAL renderer
        call(self.w, "save_resume_draft", **COMPACT_RESUME)
        call(self.w, "render_draft", version="resume-v1")
        edited = copy.deepcopy(COMPACT_RESUME)
        edited["summary"]["text"] += " Edited after render."
        self.assertEqual(call(self.w, "save_resume_draft", **edited).output["saved"], "resume-v2")
        call(self.w, "save_cover_letter_draft", **ONE_PAGE_LETTER)
        call(self.w, "render_draft", version="cover_letter-v1")
        res = call(self.w, "queue_for_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1", note="n")
        self.assertIn("resume-v2 has not been rendered", json.dumps(res.output))
        # A render whose hash no longer matches the draft is also refused.
        self.w.renders["resume-v1"].content_hash = "0" * 16
        res = call(self.w, "queue_for_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1", note="n")
        self.assertIn("changed after its render", json.dumps(res.output))

    def test_unknown_or_wrong_version_evidence_is_refused(self):
        for bad in ("pv-0000000000000000:job-01", f"{PV}:job-99", "job-01"):
            draft = copy.deepcopy(COMPACT_RESUME)
            draft["sections"][0]["entries"][0]["bullets"][0]["evidence_refs"] = [bad]
            res = call(self.w, "save_resume_draft", **draft)
            self.assertFalse(res.ok, bad)
            self.assertIn("does not resolve", json.dumps(res.output))
        self.assertEqual(self.w.drafts, {})

    def test_bullet_without_evidence_is_refused(self):
        draft = copy.deepcopy(COMPACT_RESUME)
        draft["sections"][0]["entries"][0]["bullets"][0]["evidence_refs"] = []
        self.assertIn("must cite at least one evidence reference", json.dumps(call(self.w, "save_resume_draft", **draft).output))

    def test_render_failure_keeps_draft_and_blocks_queue(self):  # TEST DOUBLE renderer
        w = world(self.tmp.name, FailingRenderer())
        call(w, "read_posting", posting_id="jp-2026-0388")
        call(w, "save_resume_draft", **COMPACT_RESUME)
        call(w, "save_cover_letter_draft", **ONE_PAGE_LETTER)
        r = call(w, "render_draft", version="resume-v1")
        self.assertFalse(r.ok)
        self.assertIn("simulated renderer failure", r.output["error"])
        self.assertIn("resume-v1", w.drafts)
        res = call(w, "queue_for_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1", note="n")
        self.assertIn("failed to render", json.dumps(res.output))

    def test_model_visible_render_text_has_no_contact(self):  # REAL renderer
        call(self.w, "save_resume_draft", **COMPACT_RESUME)
        r = call(self.w, "render_draft", version="resume-v1").output
        page = call(self.w, "inspect_render", version="resume-v1", page=1).output["text"]
        contact = load_profile().contact
        for key in ("Name", "Phone", "Email"):
            self.assertNotIn(contact[key], page + json.dumps(r))
        self.assertIn("[name omitted]", page)


if __name__ == "__main__":
    unittest.main()


class TestGroupMarkerEntry(unittest.TestCase):
    def test_a_project_inside_experience_is_moved_to_projects_under_its_own_title(self):
        # live 2026-11-30 (prep-20261130T134038Z-d89414): the same draft was resent three times
        import copy
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            content = copy.deepcopy(COMPACT_RESUME)
            proj = next(s for s in content["sections"] if s["heading"] == "Projects")
            ent = copy.deepcopy(proj["entries"][0])
            ent["heading"] = "Projects"
            content["sections"][0]["entries"].append(ent)
            res = call(w, "save_resume_draft", **content)
            # closeout 2026-11-30: structure is organized by record kind (reported), never a dead-end refusal
            self.assertTrue(res.ok, res.as_text())
            self.assertTrue(res.output["organized_by_record_kind"])
            saved = w.drafts["resume-v1"].content
            heads = [x["heading"] for x in saved["sections"]]
            self.assertEqual(heads.count("Projects"), 1)
            exp = saved["sections"][0]
            self.assertTrue(all(w.profile.resolve(e["source_ref"]).section == "work" for e in exp["entries"]))
            projects = next(x for x in saved["sections"] if x["heading"] == "Projects")
            title = w.profile.resolve(ent["source_ref"]).title
            self.assertEqual(projects["entries"][-1]["heading"], title)  # the bare "Projects" heading took the title
            self.assertEqual(len(projects["entries"][-1]["bullets"]), len(ent["bullets"]))  # wording untouched


class TestLayoutFromTheCloseoutDocuments(unittest.TestCase):
    """Final closeout 2026-11-30, diagnosed from the saved documents (never edited): Samwise v3 printed a "Skills"
    entry heading under SKILLS and its first degree bullet repeated the degree title; Jordan's résumé had a second page
    holding only its Skills section. General corrections apply to future preparations only."""

    def test_a_degree_bullet_that_repeats_its_heading_keeps_institution_and_expected_date(self):
        import copy
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            content = copy.deepcopy(COMPACT_RESUME)
            edu = next(e for s in content["sections"] for e in s["entries"]
                       if w.profile.resolve(e["source_ref"]).section == "education")
            head = edu["heading"]
            edu["bullets"][0]["text"] = f"{head}, Example State University; expected 2026; GPA 4.0"
            res = call(w, "save_resume_draft", **content)
            self.assertTrue(res.ok, res.as_text())
            saved = next(e for s in w.drafts["resume-v1"].content["sections"] for e in s["entries"]
                         if e["source_ref"] == edu["source_ref"])
            self.assertEqual(saved["heading"], head)
            self.assertEqual(saved["bullets"][0]["text"], "Example State University; expected 2026; GPA 4.0")
            self.assertEqual(saved["bullets"][0]["evidence_refs"], edu["bullets"][0]["evidence_refs"])
            self.assertTrue(any("repeat was removed" in m for m in res.output["organized_by_record_kind"]))

    def test_an_entry_headed_with_its_section_name_prints_once(self):
        import copy
        content = copy.deepcopy(COMPACT_RESUME)
        content["sections"].append({"heading": "Skills", "entries": [{"heading": "Skills", "subheading": "",
                                    "source_ref": "", "bullets": [{"text": "Excel, SQL", "evidence_refs": []}]}]})
        out = ReportLabRenderer().render("resume", content, {"contact": {"Name": "Test"}, "as_of": "2026-11-30"})
        lines = [x.strip() for t in out.page_texts for x in t.splitlines()]
        self.assertEqual(lines.count("SKILLS"), sum(1 for x in content["sections"] if x["heading"].upper() == "SKILLS"))
        self.assertNotIn("Skills", lines)  # the entry heading equal to its section is not printed again
        self.assertIn("Excel, SQL", " ".join(lines))

    def test_a_sparse_last_page_is_reported_as_a_fact(self):
        fill = PreparerWorld._page_fill(["x" * 3000, "SKILLS" + chr(10) + "Excel, SQL, Python"])
        self.assertIn("page 2 holds 2 line(s)", fill["last_page_fill"])
        self.assertIn("SKILLS", fill["last_page_fill"])
        self.assertEqual(PreparerWorld._page_fill(["x" * 3000, "y" * 2000]), {})
        self.assertEqual(PreparerWorld._page_fill(["x" * 3000]), {})


class TestResumeOutline(unittest.TestCase):
    """Samwise 2026-11-30: projects and a skills line inside "Experience", no education. The save result reports the
    draft's organization as facts (never a refusal); the model decides."""

    def test_saved_resume_reports_sections_and_uncited_education(self):
        import copy
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            content = copy.deepcopy(COMPACT_RESUME)
            res = call(w, "save_resume_draft", **content)
            self.assertTrue(res.ok)
            outline = res.output["outline"]
            self.assertEqual([s["section"] for s in outline["sections"]], [s["heading"] for s in content["sections"]])
            self.assertTrue(all(e["from_profile_sections"] for s in outline["sections"] for e in s["entries"]))
            edu_ids = {r.evidence_id for r in w.profile.records if r.section.lower().startswith("education")}
            cited = {e["source_ref"].split(":")[-1] for s in content["sections"] for e in s["entries"]}
            self.assertEqual({x["ref"].split(":")[-1] for x in outline["education_records_not_cited"]}, edu_ids - cited)


class TestEntryHeadings(unittest.TestCase):
    """Found live 2026-11-30: a résumé whose project entries were headed only 'Projects' (no project names)."""

    def test_an_entry_heading_that_only_repeats_a_section_name_is_reported_with_the_record_title(self):
        import copy
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            content = copy.deepcopy(COMPACT_RESUME)
            sec = next(s for s in content["sections"] if any(e["source_ref"].endswith("proj-01") for e in s["entries"]))
            ent = next(e for e in sec["entries"] if e["source_ref"].endswith("proj-01"))
            ent["heading"] = "Projects"
            res = call(w, "save_resume_draft", **content)
            self.assertFalse(res.ok)
            text = res.as_text()
            self.assertIn("only repeats a section name", text)
            self.assertIn(w.profile.resolve(ent["source_ref"]).title, text)
            if sec["heading"].lower() != "projects":  # used as a group marker inside another section
                self.assertIn("add a separate section with that heading", text)
            ent["heading"] = w.profile.resolve(ent["source_ref"]).title  # the model's own fix is accepted
            self.assertTrue(call(w, "save_resume_draft", **content).ok)


class TestSoftwareDefaultIsLabelled(unittest.TestCase):
    """Undecided plan lines are recorded as left out by the software; the app must recognise that default and never
    present it as the Preparer's own reason (final closeout 2026-11-30)."""

    def test_the_app_knows_the_default_reason_and_the_plan_marks_it(self):
        from aiapply.preparer.tools import UNDECIDED_LINE_REASON, _complete_line_decisions
        app = (Path(__file__).resolve().parents[1] / "streamlit_app.py").read_text(encoding="utf-8")
        self.assertIn(f'UNDECIDED_LINE_REASON = "{UNDECIDED_LINE_REASON}"', app)
        prof = load_profile()
        rec = next(r for r in prof.records if len(dict(prof.items(r.evidence_id))) > 1)
        first = sorted(dict(prof.items(rec.evidence_id)))[0]
        items = [{"evidence_ref": f"{prof.version}:{first}", "decision": "include", "priority": 1, "reason": "SCRIPTED"}]
        added = _complete_line_decisions(prof, items)
        self.assertTrue(added)
        auto = [x for x in items if x["evidence_ref"] in added]
        self.assertTrue(all(x["decided_by"] == "software" and x["decision"] == "omit" for x in auto))
        self.assertNotIn("decided_by", items[0])
