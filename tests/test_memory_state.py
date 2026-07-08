import json
import tempfile
import unittest
from pathlib import Path

from secondbrain_learner.memory_state import LearningState


class LearningStateTest(unittest.TestCase):
    def test_updates_memory_block_versions_and_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = LearningState(Path(tmp))

            state.apply_saved_memories(
                [
                    {
                        "type": "rule",
                        "scope": "global:agent-rules",
                        "content": "Agents must verify server state before deployment claims.",
                        "confidence": 0.95,
                    }
                ],
                inputs=[{"source": "local", "id": "summary.json", "session_id": "s1"}],
            )

            data = json.loads((Path(tmp) / "state" / "memory_blocks.json").read_text(encoding="utf-8"))
            block = data["blocks"]["global:agent-rules"]
            self.assertEqual(block["version"], 1)
            self.assertEqual(block["entries"][0]["content"], "Agents must verify server state before deployment claims.")
            self.assertEqual(block["entries"][0]["sources"][0]["session_id"], "s1")

    def test_appends_preference_timeline_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = LearningState(Path(tmp))

            state.apply_saved_memories(
                [
                    {
                        "type": "preference",
                        "scope": "global:user-preferences",
                        "content": "User prefers local embedding sidecars over cloud embedding APIs.",
                        "confidence": 0.93,
                    }
                ],
                inputs=[{"source": "remote", "id": "doc-1", "session_id": "s2"}],
            )

            timeline = json.loads((Path(tmp) / "state" / "preference_timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(len(timeline["events"]), 1)
            self.assertEqual(timeline["events"][0]["status"], "active")
            self.assertEqual(timeline["events"][0]["source_session_id"], "s2")

    def test_detects_embedding_preference_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = LearningState(Path(tmp))
            state.apply_saved_memories(
                [
                    {
                        "type": "project_state",
                        "scope": "project:secondbrain",
                        "content": "SecondBrain uses a local bge-small-zh-v1.5 embedding sidecar.",
                        "confidence": 0.95,
                    }
                ],
                inputs=[],
            )

            reason = state.conflict_reason(
                {
                    "type": "project_state",
                    "scope": "project:secondbrain",
                    "content": "SecondBrain uses Gemini embedding API.",
                    "confidence": 0.95,
                }
            )

            self.assertIn("embedding provider conflict", reason)


if __name__ == "__main__":
    unittest.main()
