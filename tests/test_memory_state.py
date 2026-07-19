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

    def test_writes_real_user_profile_from_memory_blocks_and_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = LearningState(Path(tmp))
            state.apply_saved_memories(
                [
                    {
                        "type": "fact",
                        "scope": "global:user-profile",
                        "content": "User operates private AI infrastructure.",
                        "confidence": 0.94,
                    },
                    {
                        "type": "preference",
                        "scope": "global:user-preferences",
                        "content": "User prefers Chinese explanations.",
                        "confidence": 0.96,
                    },
                    {
                        "type": "rule",
                        "scope": "global:agent-rules",
                        "content": "Agent must verify live server state before claiming success.",
                        "confidence": 0.98,
                    },
                    {
                        "type": "project_state",
                        "scope": "project:secondbrain",
                        "content": "SecondBrain uses a daily background learner.",
                        "confidence": 0.95,
                    },
                ],
                inputs=[{"source": "remote", "id": "summary-1", "session_id": "session-1"}],
            )

            profile = state.write_user_profile()

            self.assertEqual(profile["schema"], "user_profile.v1")
            self.assertEqual(profile["user_facts"][0]["content"], "User operates private AI infrastructure.")
            self.assertEqual(profile["preferences"][0]["content"], "User prefers Chinese explanations.")
            self.assertEqual(
                profile["agent_rules"][0]["content"],
                "Agent must verify live server state before claiming success.",
            )
            self.assertEqual(
                profile["project_context"]["secondbrain"][0]["content"],
                "SecondBrain uses a daily background learner.",
            )
            self.assertEqual(profile["recent_changes"][0]["source_session_id"], "session-1")
            self.assertTrue((Path(tmp) / "state" / "user_profile.json").exists())

    def test_user_profile_deduplicates_entries_and_preserves_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = LearningState(Path(tmp))
            memory = {
                "type": "preference",
                "scope": "global:user-preferences",
                "content": "User prefers concise Chinese explanations.",
                "confidence": 0.90,
            }
            state.apply_saved_memories([memory], inputs=[{"source": "remote", "id": "summary-1"}])
            state.apply_saved_memories(
                [{**memory, "content": "  User prefers concise Chinese explanations.  ", "confidence": 0.96}],
                inputs=[{"source": "remote", "id": "summary-2"}],
            )

            profile = state.write_user_profile()

            self.assertEqual(len(profile["preferences"]), 1)
            self.assertEqual(profile["preferences"][0]["confidence"], 0.96)
            self.assertEqual(
                {source["id"] for source in profile["preferences"][0]["sources"]},
                {"summary-1", "summary-2"},
            )

    def test_invalid_memory_state_does_not_overwrite_existing_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            state_dir.mkdir(parents=True)
            (state_dir / "memory_blocks.json").write_text('{"blocks":', encoding="utf-8")
            existing = {"schema": "user_profile.v1", "generated_at": "existing"}
            profile_path = state_dir / "user_profile.json"
            profile_path.write_text(json.dumps(existing), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "memory_blocks.json"):
                LearningState(Path(tmp)).write_user_profile()

            self.assertEqual(json.loads(profile_path.read_text(encoding="utf-8")), existing)


if __name__ == "__main__":
    unittest.main()
