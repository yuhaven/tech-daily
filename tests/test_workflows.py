"""Guard the GitHub Pages workflow against the deploy races seen in production."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAILY = (ROOT / ".github/workflows/daily.yml").read_text(encoding="utf-8")
CHECKS = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")


class PagesWorkflow(unittest.TestCase):
    def test_daily_deploy_waits_for_its_own_artifact(self):
        self.assertIn("cancel-in-progress: false", DAILY)
        self.assertIn("needs: build", DAILY)
        self.assertIn("github-pages-${GITHUB_RUN_ATTEMPT}", DAILY)
        self.assertIn("artifact_name: ${{ needs.build.outputs.artifact_name }}", DAILY)
        self.assertIn("Wait for Pages artifact", DAILY)
        self.assertIn("environment:", DAILY)
        self.assertIn("name: github-pages", DAILY)
        self.assertGreaterEqual(DAILY.count("uses: actions/deploy-pages@v5"), 3)
        self.assertIn("timeout-minutes: 25", DAILY)
        self.assertIn("pages: write", DAILY)
        self.assertIn("id-token: write", DAILY)
        self.assertIn("actions: read", DAILY)

    def test_snapshot_commit_stays_in_the_build_job(self):
        build, deploy = DAILY.split("\n  deploy:\n", 1)
        self.assertIn("Commit daily snapshot", build)
        self.assertIn("git push", build)
        self.assertIn("publish_snapshot", build)
        self.assertNotIn("Commit daily snapshot", deploy)
        self.assertIn("upload-pages-artifact@v5", build)
        self.assertNotIn("upload-pages-artifact", deploy)

    def test_pull_request_checks_stay_bounded_and_offline(self):
        self.assertIn("pull_request:", CHECKS)
        self.assertIn("timeout-minutes: 10", CHECKS)
        self.assertIn("python -m unittest discover -s tests -v", CHECKS)
        self.assertIn("node --check web/reader.js", CHECKS)
        self.assertIn("python scripts/generate_site.py", CHECKS)
        self.assertIn("git diff --exit-code --stat -- index.html", CHECKS)
        self.assertNotIn("deploy-pages", CHECKS)
        self.assertNotIn("pages: write", CHECKS)


if __name__ == "__main__":
    unittest.main()
