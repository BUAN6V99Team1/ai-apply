"""PDF profile upload (2026-11-30): a text-based PDF is read with pypdf and passed to the ordinary importer.

Uses the tracked fictional demonstration file data/demo/jordan_ellery_fictional_resume.pdf (an invented person,
labelled FICTIONAL TEST DATA inside the PDF). No model, no network."""

from __future__ import annotations

import io
import unittest
from pathlib import Path

from reportlab.pdfgen import canvas

from aiapply.candidates import pdf_text, validate_upload

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data/demo/jordan_ellery_fictional_resume.pdf"


class TestPdfUpload(unittest.TestCase):
    def setUp(self):
        self.res = validate_upload(DEMO.name, DEMO.read_bytes())

    def test_identity_and_contact_are_not_evidence(self):
        self.assertTrue(self.res.ok, self.res.errors)
        self.assertEqual(self.res.candidate.name, "Jordan Ellery")
        prof = self.res.candidate.profile
        self.assertEqual(prof.contact["Email"], "jordan.ellery@example.com")
        body = "\n".join(r.text for r in prof.records)
        for c in ("jordan.ellery@example.com", "614-555-0142"):
            self.assertNotIn(c, body)

    def test_work_education_skills_and_dates_survive(self):
        recs = {r.evidence_id: r for r in self.res.candidate.profile.records}
        jobs = [r for r in recs.values() if r.section == "work"]
        self.assertEqual(len(jobs), 3)
        self.assertIn("Mar 2022", jobs[0].text)
        self.assertIn("pick accuracy 99.2% -> 99.7%", jobs[0].text)  # a wrapped line is rejoined
        self.assertTrue(any("Supply Chain Management" in r.text and "May 2015" in r.text
                            for r in recs.values() if r.section == "education"))
        self.assertTrue(any("Power BI" in r.text for r in recs.values() if r.section == "skill"))
        self.assertTrue(any("exam NOT taken" in r.text for r in recs.values() if r.section == "certification"))

    def test_scanned_or_damaged_pdfs_are_refused_with_a_reason(self):
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        c.drawString(72, 720, "x")
        c.save()
        self.assertIsNone(pdf_text(buf.getvalue())[0])
        bad = validate_upload("broken.pdf", b"%PDF-1.4 not really")
        self.assertFalse(bad.ok)
        self.assertTrue(bad.errors)

    def test_same_content_gives_the_same_version(self):
        again = validate_upload("copy.pdf", DEMO.read_bytes())
        self.assertEqual(again.candidate.profile.version, self.res.candidate.profile.version)


if __name__ == "__main__":
    unittest.main()
