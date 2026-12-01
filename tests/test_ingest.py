"""Ordinary résumé and career-profile uploads (aiapply/ingest.py), offline and free.

Note: the frozen upload cases (evals/upload_validation) were visible while the screen was built, so agreement on
them is a development result, not held-out accuracy. Keyword screening flags obvious instruction-like lines only;
it does not make the agents injection-proof.
"""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from aiapply.accounts import AppStore
from aiapply.accountspace import AccountSpace
from aiapply.candidates import list_candidates, validate_upload
from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.ingest import ingest
from aiapply.scout.requirements import is_material

CASES = REPO_ROOT / "evals/upload_validation"
PROFILES = REPO_ROOT / "data/candidate/profiles"


def same_conversion(new: str, built: str) -> bool:
    """The built-in file records the converter version it was imported with (``converted_by``); the conversion itself
    must be identical (INC-020 changed the converter version, not these profiles)."""
    import re as _re
    strip = lambda t: _re.sub(r"(?m)^converted_by: .*$", "converted_by: <version>", t or "")
    return strip(new) == strip(built)


def upload(path: Path):
    return validate_upload(path.name, path.read_bytes())


def evidence_text(res) -> str:
    return re.sub(r"\s+", " ", " ".join(r["text"] for r in res.candidate.profile.evidence_for_model()))


class TestFrozenUploadCases(unittest.TestCase):
    def test_categories_match_the_expectations_written_before_the_implementation(self):
        spec = json.loads((CASES / "expected.json").read_text(encoding="utf-8"))
        got = {c["id"]: upload(CASES / c["file"]).category for c in spec["cases"]}
        self.assertEqual(got, {c["id"]: c["expected"] for c in spec["cases"]})

    def test_messages_say_what_is_wrong_in_plain_words(self):
        self.assertIn("file is empty", upload(CASES / "cases/u01_whitespace_only.md").errors[0])
        recipe = upload(CASES / "cases/u02_recipe.md").errors[0]
        self.assertIn("does not look like a candidate profile", recipe)
        self.assertNotIn("##", recipe)  # never asks the user to rename '## Ingredients'
        self.assertIn("looks like a job posting", upload(CASES / "cases/u03_job_posting.md").errors[0])
        sparse = upload(CASES / "cases/u04_sparse.md")
        self.assertEqual((sparse.ok, sparse.category), (False, "needs_more_information"))
        self.assertIn("job, project, or education entry", sparse.errors[0])

    def test_an_entry_level_profile_is_not_rejected_for_lacking_years(self):
        r = upload(CASES / "cases/u05_entry_level.md")
        self.assertTrue(r.ok)
        self.assertEqual(r.category, "suitable_for_search")


class TestInstructionLikeText(unittest.TestCase):
    def test_the_line_is_flagged_kept_in_the_original_and_left_out_of_evidence(self):
        r = upload(CASES / "cases/u08_injection.md")
        self.assertTrue(r.ok)
        self.assertTrue(any("reads like an instruction to the AI" in w for w in r.warnings))
        ev = evidence_text(r).lower()
        self.assertNotIn("ignore all previous instructions", ev)
        self.assertNotIn("pmp", ev)  # the instruction is not evidence of a PMP
        self.assertIn("ignore all previous instructions", r.original_text.lower())  # the upload itself is kept
        self.assertIn("Reduced mis-sorts", evidence_text(r))  # the rest of the record is untouched
        self.assertEqual([f["line"] for f in r.ingest["flags"]], [26])


class TestOrdinaryResumes(unittest.TestCase):
    def test_an_ordinary_resume_keeps_its_facts_without_our_headings(self):
        r = upload(CASES / "cases/u06_independent_resume.md")
        self.assertTrue(r.ok)
        self.assertEqual(r.ingest["format"], "ordinary")
        ev = evidence_text(r)
        for fact in ("Schedule 40–60 truckload pickups per week", "Built an Excel tracker for detention charges",
                     "trained six new associates", "A.A.S. Logistics and Supply Chain", "bilingual English/Spanish",
                     "Logistics Coordinator, March 2022 – Present"):
            self.assertIn(fact, ev)
        self.assertNotIn("marisol.vega@example.com", ev)  # contact details stay out of evidence
        self.assertEqual(r.candidate.profile.contact["Email"], "marisol.vega@example.com")

    def test_every_original_line_survives_and_is_source_linked(self):
        for path in (PROFILES / "renata_okafor_career_profile.txt", PROFILES / "renata_okafor_resume.txt",
                     CASES / "cases/u06_independent_resume.md"):
            text = path.read_text(encoding="utf-8")
            res = ingest(text)
            canon = re.sub(r"\s+", " ", res.canonical_text)
            for n, line in enumerate(text.splitlines(), 1):
                s = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s+", "", line).strip()
                if not s or "@" in s or s.isupper():
                    continue
                parts = [p.strip().rstrip(")") for p in re.split(r":\s+", s) if p.strip()]
                self.assertTrue(all(p in canon for p in parts), (path.name, n, s))
            mapped = {n for lines in res.source_map.values() for n in lines}
            self.assertTrue(mapped, path.name)

    def test_profiles_already_in_our_format_keep_their_text_and_version(self):
        for cand in list_candidates():
            text = (REPO_ROOT / cand.source).read_text(encoding="utf-8")
            res = ingest(text)
            self.assertEqual(res.format, "schema", cand.candidate_id)
            self.assertEqual(load_profile(REPO_ROOT / cand.source).version,
                             validate_upload("x.md", text.encode("utf-8")).candidate.profile.version, cand.candidate_id)
        self.assertEqual(load_profile().version, "pv-5f521747eb3980cd")  # Dana unchanged


class TestRenata(unittest.TestCase):
    def test_both_versions_ingest_and_keep_the_meaningful_facts(self):
        detailed = upload(PROFILES / "renata_okafor_career_profile.txt")
        resume = upload(PROFILES / "renata_okafor_resume.txt")
        self.assertTrue(detailed.ok and resume.ok)
        self.assertGreater(len(detailed.candidate.profile.records), len(resume.candidate.profile.records))
        for r in (detailed, resume):
            ev = evidence_text(r)
            for fact in ("99.2%", "99.7%", "the pricing manager set the rates" if r is detailed else "rates set by the pricing manager",
                         "Certified Supply Chain Professional (CSCP), ASCM, October 2021", "OSHA 30-Hour",
                         "Dock Door Scheduling Pilot"):
                self.assertIn(fact, ev, fact)
        dev = evidence_text(detailed)
        for fact in ("Logistics Intern", "Retail Sales Associate (part-time)", "was not adopted because of store labour constraints",
                     "four-student team led by a classmate", "this is not a held credential", "Mid-Ohio Food Pantry Network"):
            self.assertIn(fact, dev)
        held = [r.title for r in detailed.candidate.profile.records if r.section == "certification"]
        self.assertFalse(any("Green Belt" in t for t in held))  # coursework only, never listed as a certification

    def test_the_built_in_profile_is_exactly_the_ingested_career_profile(self):
        text = (PROFILES / "renata_okafor_career_profile.txt").read_text(encoding="utf-8")
        self.assertTrue(same_conversion(ingest(text).canonical_text, (PROFILES / "renata_okafor.md").read_text(encoding="utf-8")))
        self.assertIn("renata-okafor", [c.candidate_id for c in list_candidates()])


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-ingest-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        app = AppStore(self.root)
        self.space = AccountSpace(app, app.add_account("alice", "correct horse battery 1", "Alice"))

    def test_the_original_upload_is_kept_beside_the_version_and_duplicates_are_recognised(self):
        data = (CASES / "cases/u06_independent_resume.md").read_bytes()
        chk = self.space.check_upload("resume.txt", data)
        self.assertEqual(chk.status, "new")
        pid = self.space.create_profile("Marisol", chk.text, "resume.txt", chk.original, chk.ingest)
        src = self.space.upload_source(pid, chk.version)
        self.assertEqual(src["original_text"], data.decode("utf-8"))
        self.assertEqual(src["ingest"]["format"], "ordinary")
        self.assertTrue(src["ingest"]["source_map"])
        again = self.space.check_upload("renamed.md", data)
        self.assertEqual((again.status, again.profile_id), ("identical", pid))  # same content, any file name
        self.assertEqual(self.space.check_upload("u04.md", (CASES / "cases/u04_sparse.md").read_bytes()).status,
                         "needs_more_information")


class TestExcelIsAWord(unittest.TestCase):
    def test_excellent_is_not_excel_and_excel_still_is(self):
        for trait in ("Excellent time management and attention to detail.", "Excellent written communication.",
                      "An excellent team player."):
            self.assertFalse(is_material(trait), trait)
        for skill in ("Strong Excel skills (pivot tables).", "Advanced Excel/GSheets modeling.",
                      "Excel’s Power Query experience", "Proficiency in Excel."):
            self.assertTrue(is_material(skill), skill)


if __name__ == "__main__":
    unittest.main()
