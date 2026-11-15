"""Offline tests for saved postings and the separated expected outcomes."""

import pathlib
import shutil
import tempfile
import unittest
from dataclasses import fields
from pathlib import Path
from unittest import mock

from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.expectations import load_expectations
from aiapply.postings import (
    DEFAULT_JOBS_DIR,
    RUNTIME_FIELDS,
    Posting,
    PostingFormatError,
    list_posting_ids,
    load_all_postings,
    load_posting,
    parse_posting,
)

EVALS_DIR = REPO_ROOT / "evals"
LABEL_WORDS = ("prepare", "skip", "clarify", "strong", "fit", "mismatch", "unresolved", "expected")


class TestPostingFixtures(unittest.TestCase):
    def test_three_postings_load_with_matching_ids(self):
        postings = load_all_postings()
        self.assertEqual(len(postings), 3)
        for posting in postings:
            self.assertRegex(posting.posting_id, r"^jp-\d{4}-\d{4}$")
            self.assertEqual(posting.source, "synthetic")
            self.assertGreater(len(posting.text), 500)

    def test_ids_and_filenames_carry_no_label(self):
        for pid in list_posting_ids():
            for word in LABEL_WORDS:
                self.assertNotIn(word, pid.lower())

    def test_posting_object_has_only_runtime_fields(self):
        self.assertEqual({f.name for f in fields(Posting)}, set(RUNTIME_FIELDS) | {"text"})

    def test_posting_text_does_not_contain_answer_key_text(self):
        expectations = load_expectations()
        postings = {p.posting_id: p for p in load_all_postings()}
        for case in expectations["cases"]:
            text = postings[case["posting_id"]].text
            self.assertNotIn(case["rationale"][:60], text)
            self.assertNotIn("expected_action", text)

    def test_loading_postings_never_reads_evals(self):
        opened = []
        real_read_text = pathlib.Path.read_text

        def spy(self, *args, **kwargs):
            opened.append(Path(self).resolve())
            return real_read_text(self, *args, **kwargs)

        with mock.patch.object(pathlib.Path, "read_text", spy):
            load_all_postings()
        self.assertTrue(opened)
        for path in opened:
            self.assertNotIn(EVALS_DIR.resolve(), path.parents)

    def test_postings_load_when_evals_are_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp) / "jobs"
            shutil.copytree(DEFAULT_JOBS_DIR, jobs)
            self.assertEqual(len(load_all_postings(jobs)), 3)

    def test_label_key_in_frontmatter_is_rejected(self):
        raw = load_posting("jp-2026-0388")  # sanity: real file loads
        self.assertTrue(raw.text)
        text = (DEFAULT_JOBS_DIR / "jp-2026-0388.md").read_text(encoding="utf-8")
        poisoned = text.replace("source: synthetic\n", "source: synthetic\nexpected_action: prepare\n")
        with self.assertRaises(PostingFormatError):
            parse_posting(poisoned)

    def test_mismatched_file_name_is_rejected(self):
        text = (DEFAULT_JOBS_DIR / "jp-2026-0388.md").read_text(encoding="utf-8")
        with self.assertRaises(PostingFormatError):
            parse_posting(text, expected_id="jp-2026-0001")


class TestExpectedOutcomes(unittest.TestCase):
    def setUp(self):
        self.exp = load_expectations()
        self.profile = load_profile()

    def test_one_case_per_posting(self):
        self.assertEqual(sorted(c["posting_id"] for c in self.exp["cases"]), list_posting_ids())

    def test_pinned_profile_version_matches_current_profile(self):
        # If this fails, the profile changed: re-review every expectation, then update the pin.
        self.assertEqual(self.exp["profile_version"], self.profile.version)

    def test_every_evidence_ref_resolves_in_pinned_version(self):
        for case in self.exp["cases"]:
            for item in case["requirement_assessments"]:
                for ref in item["evidence_refs"]:
                    self.profile.resolve(ref)

    def test_actions_and_statuses_use_declared_vocabulary(self):
        actions = set(self.exp["action_vocabulary"])
        statuses = set(self.exp["requirement_status_vocabulary"])
        for case in self.exp["cases"]:
            self.assertIn(case["expected_action"], actions)
            self.assertIn(case["expected_action"], case["acceptable_actions"])
            self.assertTrue(set(case["acceptable_actions"]) <= actions)
            self.assertTrue(case["rationale"].strip())
            for item in case["requirement_assessments"]:
                self.assertIn(item["status"], statuses)
                if item["status"] in ("met", "contradicted"):
                    self.assertTrue(item["evidence_refs"], item["requirement"])

    def test_cases_cover_fit_mismatch_and_unresolved(self):
        by_action = {c["expected_action"]: c for c in self.exp["cases"]}
        self.assertEqual(set(by_action), {"prepare", "skip", "clarify"})
        unresolved = by_action["clarify"]
        self.assertIn("clarify", unresolved["acceptable_actions"])
        self.assertTrue(unresolved["clarifying_question"].strip())
        statuses = {a["status"] for a in unresolved["requirement_assessments"]}
        self.assertIn("not_established", statuses)
        self.assertNotIn("contradicted", statuses)
        # Revised in M1a: the mismatch rests on unestablished requirements, not a contradiction,
        # because the profile never claims to be a complete work history.
        skip_statuses = [a["status"] for a in by_action["skip"]["requirement_assessments"]]
        self.assertNotIn("met", skip_statuses)
        self.assertGreaterEqual(skip_statuses.count("not_established"), 2)

    def test_label_revisions_were_made_before_any_model_run(self):
        for revision in self.exp.get("revisions", []):
            self.assertTrue(revision["why"].strip())
            self.assertIs(revision["made_before_any_model_run"], True)


if __name__ == "__main__":
    unittest.main()
