import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BrandingTest(unittest.TestCase):
    def test_deployment_assets_use_mymemory_names(self):
        service = ROOT / "deploy" / "mymemory-learner.service"
        timer = ROOT / "deploy" / "mymemory-learner.timer"
        env = ROOT / "deploy" / "mymemory-learner.env.example"
        dockerfile = ROOT / "Dockerfile.mymemory-learner"

        for path in (service, timer, env, dockerfile):
            self.assertTrue(path.exists(), f"{path} should exist")

        service_text = service.read_text(encoding="utf-8")
        timer_text = timer.read_text(encoding="utf-8")

        self.assertIn("Mymemory daily learner", service_text)
        self.assertIn("/opt/mymemory/learning", service_text)
        self.assertIn("mymemory-learner:latest", service_text)
        self.assertIn("mymemory-learner.service", timer_text)

    def test_user_docs_use_mymemory_branding(self):
        manual = (ROOT / "docs" / "mymemory-agent-manual.md").read_text(encoding="utf-8")
        usage = (ROOT / "docs" / "mymemory-learner-usage.md").read_text(encoding="utf-8")

        self.assertIn("Mymemory", manual)
        self.assertIn("Mymemory", usage)
        self.assertNotIn("private-supermemory", manual)
        self.assertNotIn("Private Supermemory", usage)


if __name__ == "__main__":
    unittest.main()
