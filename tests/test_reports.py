import json
import unittest

from secondbrain_learner.reports import render_markdown_report, report_to_json


class ReportsTest(unittest.TestCase):
    def test_renders_report_without_sensitive_values(self):
        report = {
            "date": "2026-07-06",
            "window_hours": 24,
            "input_count": 1,
            "saved": [
                {
                    "scope": "global:user-preferences",
                    "type": "preference",
                    "content": "pref",
                    "confidence": 0.91,
                }
            ],
            "review": [{"reason": "secret-like field", "content": "token=abc"}],
            "rejected": [{"reason": "bearer token", "content": "Authorization: Bearer abc"}],
            "startup_digest": ["Agent must verify server state."],
        }

        md = render_markdown_report(report)

        self.assertIn("Daily Learning Report", md)
        self.assertIn("global:user-preferences", md)
        self.assertIn("Agent Startup Digest", md)
        self.assertNotIn("token=abc", md)
        self.assertNotIn("Bearer abc", md)

    def test_json_report_is_serializable(self):
        payload = report_to_json({"date": "2026-07-06", "saved": []})

        self.assertEqual(json.loads(payload)["date"], "2026-07-06")

    def test_renders_deduped_items_and_warnings(self):
        report = {
            "date": "2026-07-08",
            "window_hours": 24,
            "input_count": 2,
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [
                {
                    "reason": "similar existing memory",
                    "scope": "global:agent-rules",
                    "content": "Agent must verify server state before claiming deployment success.",
                }
            ],
            "warnings": ["existing-memory recall failed for scope project:demo"],
            "startup_digest": [],
        }

        md = render_markdown_report(report)

        self.assertIn("Deduped", md)
        self.assertIn("similar existing memory", md)
        self.assertIn("Warnings", md)
        self.assertIn("existing-memory recall failed", md)

    def test_renders_inputs_and_runtime_stats(self):
        report = {
            "date": "2026-07-08",
            "window_hours": 24,
            "input_count": 1,
            "inputs": [{"source": "local", "id": "summary.json", "session_id": "local-audit"}],
            "mcp_stats": {"recall_calls": 2, "document_get_calls": 1, "save_calls": 1, "errors": 0},
            "llm": {"called": True, "input_count": 1, "candidate_count": 3},
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "warnings": [],
            "startup_digest": [],
        }

        md = render_markdown_report(report)

        self.assertIn("Inputs", md)
        self.assertIn("summary.json", md)
        self.assertIn("Runtime Stats", md)
        self.assertIn("MCP recall calls: 2", md)
        self.assertIn("LLM called: True", md)

    def test_renders_memory_state_updates_and_conflicts(self):
        report = {
            "date": "2026-07-08",
            "window_hours": 24,
            "input_count": 1,
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "warnings": [],
            "startup_digest": [],
            "state": {
                "updated_blocks": [
                    {
                        "scope": "global:user-preferences",
                        "version": 2,
                        "content": "User prefers private local embedding.",
                    }
                ],
                "timeline_events": [{"scope": "global:user-preferences"}],
                "conflicts": [
                    {
                        "reason": "memory conflict: embedding provider conflict",
                        "scope": "project:secondbrain",
                        "content": "SecondBrain uses Gemini embedding API.",
                    }
                ],
            },
        }

        md = render_markdown_report(report)

        self.assertIn("Memory State", md)
        self.assertIn("global:user-preferences", md)
        self.assertIn("version 2", md)
        self.assertIn("Timeline events: 1", md)
        self.assertIn("embedding provider conflict", md)

    def test_renders_run_status_and_discovery_counts(self):
        report = {
            "date": "2026-07-13",
            "run_status": "idle",
            "window_hours": 24,
            "input_count": 0,
            "discovery": {
                "scan_mode": "incremental",
                "document_gets_skipped_unchanged": 62,
                "recall_candidates": 10,
                "listed_documents": 66,
                "session_summaries_found": 4,
                "session_summaries_processed": 4,
                "session_summaries_pending": 0,
                "session_summaries_unparsed": 0,
                "session_ingests_normalized": 2,
            },
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "warnings": [],
            "startup_digest": [],
        }

        md = render_markdown_report(report)

        self.assertIn("Run status: idle", md)
        self.assertIn("Listed documents: 66", md)
        self.assertIn("Scan mode: incremental", md)
        self.assertIn("Unchanged document gets skipped: 62", md)
        self.assertIn("Session summaries processed: 4", md)
        self.assertIn("Session summaries pending: 0", md)
        self.assertIn("Session summaries unparsed: 0", md)
        self.assertIn("Markdown session ingests normalized: 2", md)

    def test_renders_daily_recall_evaluation(self):
        report = {
            "date": "2026-07-17",
            "run_status": "warning",
            "recall_eval": {"passed": 3, "total": 4, "cases": []},
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "warnings": [],
            "startup_digest": [],
        }

        md = render_markdown_report(report)

        self.assertIn("Recall evaluation: 3/4", md)

    def test_renders_compiled_profile_counts(self):
        report = {
            "date": "2026-07-17",
            "run_status": "idle",
            "profile": {
                "compiled": True,
                "user_fact_count": 1,
                "preference_count": 3,
                "agent_rule_count": 4,
                "project_count": 2,
                "recent_change_count": 5,
            },
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "warnings": [],
            "startup_digest": [],
        }

        md = render_markdown_report(report)

        self.assertIn("Compiled User Profile", md)
        self.assertIn("User facts: 1", md)
        self.assertIn("Preferences: 3", md)
        self.assertIn("Agent rules: 4", md)


if __name__ == "__main__":
    unittest.main()
