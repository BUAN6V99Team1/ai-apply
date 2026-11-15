"""Offline tests for the evidence loader (no network, no API key)."""

import tempfile
import unittest
from pathlib import Path

from aiapply.evidence import (
    DEFAULT_PROFILE_PATH,
    CandidateProfile,
    EvidenceRef,
    ProfileFormatError,
    load_profile,
    parse_profile,
)

PROFILE_TEXT = DEFAULT_PROFILE_PATH.read_text(encoding="utf-8")


class TestLoadSyntheticProfile(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile()

    def test_loads_every_section_as_records(self):
        sections = {r.section for r in self.profile.records}
        self.assertEqual(sections, {"education", "work", "project", "skill"})
        self.assertEqual(
            self.profile.ids(),
            ["edu-01", "edu-02", "job-01", "job-02", "proj-01", "proj-02", "proj-03",
             "skill-01", "skill-02", "skill-03", "skill-04", "skill-05"],
        )

    def test_ids_are_unique(self):
        ids = self.profile.ids()
        self.assertEqual(len(ids), len(set(ids)))

    def test_record_keeps_full_text_including_supported_accomplishment(self):
        job = self.profile.get("job-01")
        self.assertTrue(job.text.startswith("### Northgate Regional Distribution"))
        self.assertIn("from 118 to 131", job.text)

    def test_team_project_records_contribution_not_leadership(self):
        text = self.profile.get("proj-01").text
        self.assertIn("led by the inbound operations manager", text)
        self.assertIn("Contribution:", text)

    def test_credential_is_absent_from_evidence(self):
        blob = " ".join(r.text.lower() for r in self.profile.records)
        for term in ("six sigma", "green belt", "certif"):
            self.assertNotIn(term, blob)


class TestContactSeparation(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile()

    def test_contact_fields_parsed_separately(self):
        self.assertEqual(set(self.profile.contact), {"Name", "Phone", "Email", "Location"})

    def test_no_identifying_contact_value_in_model_evidence(self):
        payload = repr(self.profile.evidence_for_model())
        for key in ("Name", "Phone", "Email"):
            self.assertNotIn(self.profile.contact[key], payload)
        self.assertNotIn("Contact", {r["section"] for r in self.profile.evidence_for_model()})

    def test_model_evidence_has_only_record_fields(self):
        for item in self.profile.evidence_for_model():
            self.assertEqual(set(item), {"evidence_id", "section", "title", "text"})

    def test_contact_value_leaking_into_evidence_is_rejected(self):
        leaked = PROFILE_TEXT.replace(
            "- Maintained the weekly on-time delivery KPI report",
            "- Reach me at dana.whitcombe@example.com. Maintained the weekly on-time delivery KPI report",
        )
        with self.assertRaises(ProfileFormatError):
            parse_profile(leaked)


class TestProfileVersion(unittest.TestCase):
    def test_repeated_loads_give_same_version(self):
        versions = {load_profile().version for _ in range(3)}
        self.assertEqual(len(versions), 1)
        self.assertRegex(versions.pop(), r"^pv-[0-9a-f]{16}$")

    def test_crlf_and_lf_files_give_same_version(self):
        lf = parse_profile(PROFILE_TEXT.replace("\r\n", "\n"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "crlf.md"
            path.write_bytes(PROFILE_TEXT.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
            crlf = load_profile(path)
        self.assertEqual(lf.version, crlf.version)

    def test_evidence_edit_changes_version(self):
        base = parse_profile(PROFILE_TEXT)
        edited = parse_profile(PROFILE_TEXT.replace("from 118 to 131", "from 118 to 133"))
        self.assertNotEqual(base.version, edited.version)
        self.assertEqual(base.ids(), edited.ids())

    def test_contact_edit_does_not_change_version(self):
        base = parse_profile(PROFILE_TEXT)
        edited = parse_profile(PROFILE_TEXT.replace("614-555-0142", "614-555-0199"))
        self.assertEqual(base.version, edited.version)

    def test_reordering_records_changes_version(self):
        a = "### Senior Capstone: Pick-Area Layout Simulation"
        b = "### Supplier Lead-Time Variability Analysis"
        start_a, start_b = PROFILE_TEXT.index(a), PROFILE_TEXT.index(b)
        end_b = PROFILE_TEXT.index("## Skills")
        swapped = (
            PROFILE_TEXT[:start_a]
            + PROFILE_TEXT[start_b:end_b].rstrip("\n") + "\n\n"
            + PROFILE_TEXT[start_a:start_b]
            + PROFILE_TEXT[end_b:]
        )
        base, moved = parse_profile(PROFILE_TEXT), parse_profile(swapped)
        self.assertNotEqual(base.version, moved.version)
        self.assertNotEqual(base.get("proj-02").title, moved.get("proj-02").title)


class TestEvidenceRefs(unittest.TestCase):
    def test_ref_round_trips_and_resolves(self):
        profile = load_profile()
        ref = profile.ref("proj-01")
        self.assertEqual(EvidenceRef.parse(str(ref)), ref)
        self.assertEqual(profile.resolve(str(ref)).evidence_id, "proj-01")

    def test_ref_from_other_version_is_refused(self):
        old: CandidateProfile = parse_profile(PROFILE_TEXT)
        new = parse_profile(PROFILE_TEXT.replace("from 118 to 131", "from 118 to 133"))
        with self.assertRaises(LookupError):
            new.resolve(old.ref("job-01"))

    def test_unknown_id_is_refused(self):
        profile = load_profile()
        with self.assertRaises(KeyError):
            profile.resolve(f"{profile.version}:job-99")


class TestStrictFormat(unittest.TestCase):
    def test_unknown_section_rejected(self):
        with self.assertRaises(ProfileFormatError):
            parse_profile(PROFILE_TEXT.replace("## Projects", "## Side projects"))

    def test_duplicate_section_rejected(self):
        with self.assertRaises(ProfileFormatError):
            parse_profile(PROFILE_TEXT + "\n## Projects\n\n### Extra\n\n- text\n")

    def test_stray_text_before_records_rejected(self):
        with self.assertRaises(ProfileFormatError):
            parse_profile(PROFILE_TEXT.replace("## Work experience\n", "## Work experience\nLoose line.\n"))


if __name__ == "__main__":
    unittest.main()
