import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BrandingTest(unittest.TestCase):
    def test_deployment_assets_use_secondbrain_names(self):
        service = ROOT / "deploy" / "secondbrain-learner.service"
        timer = ROOT / "deploy" / "secondbrain-learner.timer"
        env = ROOT / "deploy" / "secondbrain-learner.env.example"
        dockerfile = ROOT / "Dockerfile.secondbrain-learner"

        for path in (service, timer, env, dockerfile):
            self.assertTrue(path.exists(), f"{path} should exist")

        service_text = service.read_text(encoding="utf-8")
        timer_text = timer.read_text(encoding="utf-8")

        self.assertIn("SecondBrain daily learner", service_text)
        self.assertIn("/opt/secondbrain/learning", service_text)
        self.assertIn("secondbrain-learner:latest", service_text)
        self.assertIn("secondbrain-learner.service", timer_text)

    def test_user_docs_use_secondbrain_branding(self):
        manual = (ROOT / "docs" / "secondbrain-agent-manual.md").read_text(encoding="utf-8")
        usage = (ROOT / "docs" / "secondbrain-learner-usage.md").read_text(encoding="utf-8")

        self.assertIn("SecondBrain", manual)
        self.assertIn("SecondBrain", usage)
        self.assertIn('"secondbrain"', manual)
        self.assertNotIn("Mymemory", manual)
        self.assertNotIn("Mymemory", usage)
        self.assertNotIn("private-supermemory", manual)
        self.assertNotIn("Private Supermemory", usage)


if __name__ == "__main__":
    unittest.main()
