import subprocess
import sys
import unittest


class CliTest(unittest.TestCase):
    def test_help_mentions_run_once(self):
        result = subprocess.run(
            [sys.executable, "-m", "secondbrain_learner", "--help"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0)
        self.assertIn("run-once", result.stdout)
        self.assertIn("eval-recall", result.stdout)


if __name__ == "__main__":
    unittest.main()
