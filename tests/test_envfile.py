"""Local .env loading: values load, the real environment wins, the opt-out works, and Git ignores .env."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.envfile import ENV_PATH, load_local_env
from aiapply.evidence import REPO_ROOT


class TestEnvFile(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp(prefix="aiapply-env-"))
        self.addCleanup(shutil.rmtree, d, True)
        self.path = d / ".env"
        self.path.write_text("AIAPPLY_TEST_DUMMY=from-file\nAIAPPLY_TEST_OTHER=file-only\n", encoding="utf-8")

    def env(self, **extra):
        base = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_TEST_") and k != "AIAPPLY_NO_DOTENV"}
        return mock.patch.dict(os.environ, {**base, **extra}, clear=True)

    def test_file_values_load(self):
        with self.env():
            self.assertTrue(load_local_env(self.path))
            self.assertEqual(os.environ["AIAPPLY_TEST_DUMMY"], "from-file")

    def test_existing_environment_variable_takes_precedence(self):
        with self.env(AIAPPLY_TEST_DUMMY="from-host"):
            load_local_env(self.path)
            self.assertEqual(os.environ["AIAPPLY_TEST_DUMMY"], "from-host")
            self.assertEqual(os.environ["AIAPPLY_TEST_OTHER"], "file-only")

    def test_opt_out_and_missing_file(self):
        with self.env(AIAPPLY_NO_DOTENV="1"):
            self.assertFalse(load_local_env(self.path))
            self.assertNotIn("AIAPPLY_TEST_DUMMY", os.environ)
        with self.env():
            self.assertFalse(load_local_env(self.path.parent / "absent.env"))

    def test_path_is_the_repository_root_and_git_ignores_it(self):
        self.assertEqual(ENV_PATH, REPO_ROOT / ".env")
        import shutil
        if not (REPO_ROOT / ".git").exists() or shutil.which("git") is None:  # e.g. a container built from an archive
            self.skipTest("not a Git checkout")
        out = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO_ROOT)
        self.assertEqual(out.returncode, 0)
        out = subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=REPO_ROOT)
        self.assertNotEqual(out.returncode, 0)


if __name__ == "__main__":
    unittest.main()
