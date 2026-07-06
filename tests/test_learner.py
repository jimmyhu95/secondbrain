import json
import tempfile
import unittest
from pathlib import Path

from memory_learner.config import LearnerConfig
from memory_learner.learner import MemoryLearner


class FakeMcp:
    def __init__(self):
        self.saved = []

    def recall(self, query, scope=None):
        return {
            "results": [
                {
                    "documentId": "remote-1",
                    "chunks": [
                        {
                            "content": json.dumps(
                                {
                                    "schema": "session_summary.v1",
                                    "session_id": "remote-session",
                                    "candidate_memories": [
                                        {
                                            "type": "rule",
                                            "scope": "global:agent-rules",
                                            "content": "Agent should verify server state before claiming deployment success.",
                                            "confidence": 0.91,
                                        }
                                    ],
                                }
                            )
                        }
                    ],
                }
            ]
        }

    def save(self, content, scope):
        self.saved.append({"content": content, "scope": scope})
        return {"id": f"saved-{len(self.saved)}"}


class FakeLlm:
    def distill(self, summaries):
        return [
            {
                "type": "preference",
                "scope": "global:user-preferences",
                "content": "User prefers containerized deployments.",
                "confidence": 0.92,
            },
            {
                "type": "secret",
                "scope": "global:user-profile",
                "content": "OPENAI_API_KEY=sk-secret",
                "confidence": 0.99,
            },
            {
                "type": "weak",
                "scope": "global:user-profile",
                "content": "Maybe user likes unverified guesses.",
                "confidence": 0.2,
            },
        ]


class MemoryLearnerTest(unittest.TestCase):
    def make_config(self, data_dir, dry_run=False):
        return LearnerConfig(
            mcp_url="https://mcp.example/",
            mcp_bearer_token="token",
            openai_base_url="https://llm.example",
            openai_api_key="key",
            openai_model="gpt-test",
            data_dir=Path(data_dir),
            window_hours=24,
            max_summaries=10,
            auto_save_confidence=0.85,
            review_confidence=0.6,
            dry_run=dry_run,
            delete_enabled=False,
        )

    def test_saves_safe_candidates_and_writes_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps({"schema": "session_summary.v1", "session_id": "local"}),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=FakeLlm())

            report = learner.run_once()

            self.assertEqual(len(mcp.saved), 1)
            self.assertEqual(mcp.saved[0]["scope"], "global:user-preferences")
            self.assertIn("User prefers containerized deployments.", mcp.saved[0]["content"])
            self.assertEqual(len(report["review"]), 1)
            self.assertEqual(len(report["rejected"]), 1)
            self.assertTrue((Path(tmp) / "reports" / f"{report['date']}.md").exists())
            self.assertTrue((Path(tmp) / "reports" / f"{report['date']}.json").exists())
            self.assertTrue((Path(tmp) / "review" / f"{report['date']}.json").exists())

    def test_dry_run_does_not_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp, dry_run=True), mcp=mcp, llm=FakeLlm())

            report = learner.run_once()

            self.assertEqual(mcp.saved, [])
            self.assertEqual(len(report["saved"]), 1)
            self.assertTrue(report["dry_run"])

    def test_reads_utf8_bom_jsonl_inbox_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.jsonl").write_text(
                '\ufeff{"schema":"session_summary.v1","session_id":"bom"}\n',
                encoding="utf-8",
            )
            learner = MemoryLearner(self.make_config(tmp, dry_run=True), mcp=FakeMcp(), llm=FakeLlm())

            report = learner.run_once()

            self.assertGreaterEqual(report["input_count"], 1)


if __name__ == "__main__":
    unittest.main()
