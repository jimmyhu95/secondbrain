import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from secondbrain_learner.config import LearnerConfig
from secondbrain_learner.learner import MemoryLearner
from secondbrain_learner.memory_state import LearningState


class FakeMcp:
    def __init__(self, remote_results=None, documents=None, document_pages=None):
        self.saved = []
        self.recall_calls = []
        self.document_list_calls = []
        self.document_get_calls = []
        self.remote_results = remote_results if remote_results is not None else {"results": []}
        self.documents = documents or {}
        self.document_pages = document_pages or {}

    def recall(self, query, scope=None):
        self.recall_calls.append({"query": query, "scope": scope})
        return self.remote_results

    def save(self, content, scope):
        self.saved.append({"content": content, "scope": scope})
        return {"id": f"saved-{len(self.saved)}"}

    def document_get(self, document_id):
        self.document_get_calls.append(document_id)
        return self.documents[document_id]

    def document_list(self, limit=None, page=None):
        page = page or 1
        self.document_list_calls.append({"limit": limit, "page": page})
        return self.document_pages.get(page, {"memories": [], "pagination": {"currentPage": page, "limit": limit, "totalItems": 0, "totalPages": 1}})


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
                "content": "OPENAI_API_KEY=example-secret-value",
                "confidence": 0.99,
            },
            {
                "type": "weak",
                "scope": "global:user-profile",
                "content": "Maybe user likes unverified guesses.",
                "confidence": 0.2,
            },
        ]


class EmptyLlm:
    def distill(self, summaries):
        return []


class RecordingLlm:
    def __init__(self):
        self.summaries = None

    def distill(self, summaries):
        self.summaries = summaries
        return []


class FailingLlm:
    def distill(self, summaries):
        raise RuntimeError("provider unavailable")


class ExistingMemoryMcp(FakeMcp):
    def recall(self, query, scope=None):
        self.recall_calls.append({"query": query, "scope": scope})
        if scope == "global:agent-rules" and "verify server state" in query:
            return {
                "results": [
                    {
                        "documentId": "existing-1",
                        "chunks": [
                            {
                                "content": json.dumps(
                                    {
                                        "schema": "learned_memory.v1",
                                        "scope": "global:agent-rules",
                                        "content": "Agent must verify server state before claiming deployment success.",
                                    }
                                )
                            }
                        ],
                    }
                ]
            }
        return {"results": []}


def write_processed_remote_documents(data_dir, document_ids):
    state_dir = Path(data_dir) / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "processed_remote_documents.json").write_text(
        json.dumps(document_ids),
        encoding="utf-8",
    )


class MemoryLearnerTest(unittest.TestCase):
    def make_config(self, data_dir, dry_run=False, max_summaries=10):
        return LearnerConfig(
            mcp_url="https://mcp.example/",
            mcp_bearer_token="token",
            openai_base_url="https://llm.example",
            openai_api_key="key",
            openai_model="gpt-test",
            data_dir=Path(data_dir),
            window_hours=24,
            max_summaries=max_summaries,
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

    def test_report_date_uses_beijing_timezone(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixed_utc_now = datetime(2026, 7, 8, 19, 30, tzinfo=timezone.utc)

            class FixedDateTime:
                @classmethod
                def now(cls, tz=None):
                    if tz is None:
                        return fixed_utc_now.replace(tzinfo=None)
                    return fixed_utc_now.astimezone(tz)

            learner = MemoryLearner(self.make_config(tmp), mcp=FakeMcp(), llm=EmptyLlm())

            with patch("secondbrain_learner.learner.datetime", FixedDateTime):
                report = learner.run_once()

            self.assertEqual(report["date"], "2026-07-09")
            self.assertTrue((Path(tmp) / "reports" / "2026-07-09.json").exists())

    def test_dry_run_does_not_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps({"schema": "session_summary.v1", "session_id": "local"}),
                encoding="utf-8",
            )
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

    def test_uses_candidate_memories_from_summary_without_llm_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "session_id": "local",
                        "candidate_memories": [
                            {
                                "type": "preference",
                                "scope": "global:user-preferences",
                                "content": "User prefers user-controlled memory uploads.",
                                "confidence": 0.9,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(len(mcp.saved), 1)
            self.assertIn("user-controlled memory uploads", mcp.saved[0]["content"])
            self.assertEqual(len(report["errors"]), 0)

    def test_uses_remote_session_summary_candidate_memories(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote_results = {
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
            mcp = FakeMcp(remote_results=remote_results)
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(len(mcp.saved), 1)
            self.assertEqual(mcp.saved[0]["scope"], "global:agent-rules")
            self.assertIn("verify server state", mcp.saved[0]["content"])
            self.assertEqual(report["input_count"], 1)

    def test_fetches_full_remote_document_when_search_chunk_is_partial_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            full_summary = {
                "schema": "session_summary.v1",
                "session_id": "remote-large-session",
                "candidate_memories": [
                    {
                        "type": "architecture",
                        "scope": "project:secondbrain",
                        "content": "SecondBrain learner should fetch full remote documents before parsing summaries.",
                        "confidence": 0.95,
                    }
                ],
            }
            remote_results = {
                "results": [
                    {
                        "documentId": "remote-large-1",
                        "chunks": [
                            {"content": '{"schema":"session_summary.v1","candidate_memories":['}
                        ],
                    }
                ]
            }
            mcp = FakeMcp(
                remote_results=remote_results,
                documents={"remote-large-1": {"content": json.dumps(full_summary)}},
            )
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(report["input_count"], 1)
            self.assertEqual(len(mcp.saved), 1)
            self.assertIn("fetch full remote documents", mcp.saved[0]["content"])

    def test_discovers_remote_session_summaries_from_document_list_when_recall_returns_false_positives(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = {
                "schema": "session_summary.v1",
                "session_id": "remote-list-session",
                "candidate_memories": [
                    {
                        "type": "preference",
                        "scope": "global:user-preferences",
                        "content": "User wants daily learner to scan document_list for approved summaries.",
                        "confidence": 0.93,
                    }
                ],
            }
            remote_results = {
                "results": [
                    {
                        "documentId": "learned-memory-1",
                        "chunks": [
                            {
                                "content": json.dumps(
                                    {
                                        "schema": "learned_memory.v1",
                                        "content": "Agents save user-approved session_summary.v1 summaries.",
                                    }
                                )
                            }
                        ],
                    }
                ]
            }
            mcp = FakeMcp(
                remote_results=remote_results,
                document_pages={
                    1: {
                        "memories": [{"id": "summary-list-1", "title": "session summary"}],
                        "pagination": {"currentPage": 1, "limit": 25, "totalItems": 1, "totalPages": 1},
                    }
                },
                documents={
                    "learned-memory-1": {"content": json.dumps({"schema": "learned_memory.v1", "content": "not a summary"})},
                    "summary-list-1": {"content": json.dumps(summary)},
                },
            )
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(report["input_count"], 1)
            self.assertEqual(len(mcp.saved), 1)
            self.assertIn("scan document_list", mcp.saved[0]["content"])
            self.assertGreaterEqual(len(mcp.document_list_calls), 1)
            self.assertIn("summary-list-1", mcp.document_get_calls)
            self.assertEqual(report["run_status"], "learned")
            self.assertEqual(report["discovery"]["session_summaries_found"], 1)
            self.assertEqual(report["discovery"]["session_summaries_pending"], 1)
            self.assertEqual(report["discovery"]["session_summaries_unparsed"], 0)
            processed = json.loads(
                (Path(tmp) / "state" / "processed_remote_documents.json").read_text(encoding="utf-8")
            )
            self.assertIn("summary-list-1", processed)

    def test_reports_idle_when_all_session_summaries_are_already_processed(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = {
                "schema": "session_summary.v1",
                "session_id": "already-processed-session",
                "candidate_memories": [],
            }
            remote_results = {
                "results": [
                    {
                        "documentId": "learned-memory-1",
                        "chunks": [
                            {
                                "content": json.dumps(
                                    {
                                        "schema": "learned_memory.v1",
                                        "content": "Agents may save session_summary.v1 documents.",
                                    }
                                )
                            }
                        ],
                    }
                ]
            }
            mcp = FakeMcp(
                remote_results=remote_results,
                document_pages={
                    1: {
                        "memories": [
                            {"id": "learned-memory-1", "title": "agent rule"},
                            {"id": "summary-processed-1", "title": "session summary"},
                        ],
                        "pagination": {"currentPage": 1, "limit": 25, "totalItems": 2, "totalPages": 1},
                    }
                },
                documents={
                    "learned-memory-1": {
                        "content": json.dumps(
                            {
                                "schema": "learned_memory.v1",
                                "content": "Agents may save session_summary.v1 documents.",
                            }
                        )
                    },
                    "summary-processed-1": {"content": json.dumps(summary)},
                },
            )
            write_processed_remote_documents(tmp, ["summary-processed-1"])
            alert_path = Path(tmp) / "alerts" / "2026-07-13.json"
            alert_path.parent.mkdir(parents=True, exist_ok=True)
            alert_path.write_text('{"alerts":[{"code":"stale"}]}', encoding="utf-8")
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            with patch("secondbrain_learner.learner._report_date", return_value="2026-07-13"):
                report = learner.run_once()

            self.assertEqual(report["run_status"], "idle")
            self.assertEqual(report["input_count"], 0)
            self.assertEqual(report["discovery"]["recall_candidates"], 1)
            self.assertEqual(report["discovery"]["session_summaries_found"], 1)
            self.assertEqual(report["discovery"]["session_summaries_processed"], 1)
            self.assertEqual(report["discovery"]["session_summaries_pending"], 0)
            self.assertEqual(report["discovery"]["session_summaries_unparsed"], 0)
            self.assertEqual(report["alerts"], [])
            self.assertFalse(alert_path.exists())

    def test_warns_when_credible_session_summary_cannot_be_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            mcp = FakeMcp(
                document_pages={
                    1: {
                        "memories": [{"id": "malformed-summary-1", "title": "session summary"}],
                        "pagination": {"currentPage": 1, "limit": 25, "totalItems": 1, "totalPages": 1},
                    }
                },
                documents={
                    "malformed-summary-1": {"content": '{"schema":"session_summary.v1"'},
                },
            )
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(report["run_status"], "warning")
            self.assertEqual(report["discovery"]["session_summaries_unparsed"], 1)
            self.assertEqual(report["alerts"][0]["code"], "summary_candidates_unparsed")

    def test_document_list_counts_all_pages_after_learning_limit_is_reached(self):
        with tempfile.TemporaryDirectory() as tmp:
            first_summary = {"schema": "session_summary.v1", "session_id": "first"}
            second_summary = {"schema": "session_summary.v1", "session_id": "second"}
            mcp = FakeMcp(
                document_pages={
                    1: {
                        "memories": [{"id": "summary-page-1", "title": "session summary"}],
                        "pagination": {"currentPage": 1, "limit": 25, "totalItems": 2, "totalPages": 2},
                    },
                    2: {
                        "memories": [{"id": "summary-page-2", "title": "session summary"}],
                        "pagination": {"currentPage": 2, "limit": 25, "totalItems": 2, "totalPages": 2},
                    },
                },
                documents={
                    "summary-page-1": {"content": json.dumps(first_summary)},
                    "summary-page-2": {"content": json.dumps(second_summary)},
                },
            )
            learner = MemoryLearner(self.make_config(tmp, dry_run=True, max_summaries=1), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(report["input_count"], 1)
            self.assertEqual(report["discovery"]["listed_documents"], 2)
            self.assertEqual(report["discovery"]["session_summaries_found"], 2)
            self.assertEqual(report["discovery"]["session_summaries_pending"], 2)

    def test_document_list_discovery_runs_when_recall_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = {
                "schema": "session_summary.v1",
                "session_id": "remote-list-after-recall-error",
                "candidate_memories": [
                    {
                        "type": "rule",
                        "scope": "global:agent-rules",
                        "content": "Learner should still scan document_list when recall is unavailable.",
                        "confidence": 0.93,
                    }
                ],
            }

            class RecallFailingMcp(FakeMcp):
                def recall(self, query, scope=None):
                    self.recall_calls.append({"query": query, "scope": scope})
                    raise RuntimeError("recall unavailable")

            mcp = RecallFailingMcp(
                document_pages={
                    1: {
                        "memories": [{"id": "summary-list-2", "title": "session summary"}],
                        "pagination": {"currentPage": 1, "limit": 25, "totalItems": 1, "totalPages": 1},
                    }
                },
                documents={"summary-list-2": {"content": json.dumps(summary)}},
            )
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(report["input_count"], 1)
            self.assertEqual(len(mcp.saved), 1)
            self.assertIn("recall is unavailable", mcp.saved[0]["content"])
            self.assertGreaterEqual(report["mcp_stats"]["errors"], 1)

    def test_does_not_reprocess_remote_summary_document_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            full_summary = {
                "schema": "session_summary.v1",
                "session_id": "remote-repeat-session",
                "candidate_memories": [
                    {
                        "type": "rule",
                        "scope": "global:agent-rules",
                        "content": "Remote session summaries should only be learned once.",
                        "confidence": 0.95,
                    }
                ],
            }
            remote_results = {
                "results": [
                    {
                        "documentId": "remote-repeat-1",
                        "chunks": [{"content": '{"schema":"session_summary.v1"'}],
                    }
                ]
            }
            documents = {"remote-repeat-1": {"content": json.dumps(full_summary)}}
            first_mcp = FakeMcp(remote_results=remote_results, documents=documents)
            first = MemoryLearner(self.make_config(tmp), mcp=first_mcp, llm=EmptyLlm())

            first_report = first.run_once()

            second_mcp = FakeMcp(remote_results=remote_results, documents=documents)
            second = MemoryLearner(self.make_config(tmp), mcp=second_mcp, llm=EmptyLlm())
            second_report = second.run_once()

            self.assertEqual(first_report["input_count"], 1)
            self.assertEqual(len(first_mcp.saved), 1)
            self.assertEqual(second_report["input_count"], 0)
            self.assertEqual(second_mcp.saved, [])

    def test_does_not_reprocess_local_inbox_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "session_id": "local-repeat-session",
                        "candidate_memories": [
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Local inbox summaries should only be learned once.",
                                "confidence": 0.95,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            first_mcp = FakeMcp()
            first = MemoryLearner(self.make_config(tmp), mcp=first_mcp, llm=EmptyLlm())

            first_report = first.run_once()

            second_mcp = FakeMcp()
            second = MemoryLearner(self.make_config(tmp), mcp=second_mcp, llm=EmptyLlm())
            second_report = second.run_once()

            self.assertEqual(first_report["input_count"], 1)
            self.assertEqual(len(first_mcp.saved), 1)
            self.assertEqual(second_report["input_count"], 0)
            self.assertEqual(second_mcp.saved, [])
            state = json.loads((Path(tmp) / "state" / "processed_local_inbox.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state), 1)

    def test_report_tracks_inputs_and_mcp_llm_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps({"schema": "session_summary.v1", "session_id": "local-audit"}),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=FakeLlm())

            report = learner.run_once()

            self.assertEqual(report["inputs"][0]["source"], "local")
            self.assertEqual(report["inputs"][0]["session_id"], "local-audit")
            self.assertGreaterEqual(report["mcp_stats"]["recall_calls"], 1)
            self.assertEqual(report["mcp_stats"]["save_calls"], 1)
            self.assertTrue(report["llm"]["called"])
            self.assertEqual(report["llm"]["input_count"], 1)
            self.assertEqual(report["llm"]["candidate_count"], 3)

    def test_llm_failure_writes_error_report_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps({"schema": "session_summary.v1", "session_id": "local"}),
                encoding="utf-8",
            )
            learner = MemoryLearner(self.make_config(tmp, dry_run=True), mcp=FakeMcp(), llm=FailingLlm())

            report = learner.run_once()

            self.assertEqual(report["saved"], [])
            self.assertEqual(report["errors"], ["provider unavailable"])
            self.assertTrue((Path(tmp) / "reports" / f"{report['date']}.json").exists())
            alert_path = Path(tmp) / "alerts" / f"{report['date']}.json"
            self.assertTrue(alert_path.exists())
            alert = json.loads(alert_path.read_text(encoding="utf-8"))
            self.assertEqual(alert["alerts"][0]["code"], "learner_errors")

    def test_redacts_summaries_before_llm_distillation(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "session_id": "local",
                        "facts": ["Google key " + "AIzaSy" + ("A" * 33)],
                        "candidate_memories": [
                            {
                                "type": "secret",
                                "scope": "global:user-profile",
                                "content": "OPENAI_API_KEY=example-secret-value",
                                "confidence": 0.95,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            llm = RecordingLlm()
            learner = MemoryLearner(self.make_config(tmp, dry_run=True), mcp=FakeMcp(), llm=llm)

            report = learner.run_once()

            self.assertNotIn("AIzaSy", json.dumps(llm.summaries))
            self.assertNotIn("example-secret-value", json.dumps(llm.summaries))
            self.assertEqual(len(report["rejected"]), 1)

    def test_deduplicates_near_duplicate_candidates_in_same_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "candidate_memories": [
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Agents must save only user-approved distilled summaries, never raw transcripts.",
                                "confidence": 0.93,
                            },
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Agents must save only user approved distilled summaries and never raw transcripts.",
                                "confidence": 0.91,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(len(mcp.saved), 1)
            self.assertEqual(len(report["deduped"]), 1)
            self.assertEqual(report["deduped"][0]["reason"], "near duplicate in batch")

    def test_deduplication_keeps_highest_confidence_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "candidate_memories": [
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Agent must verify server state before claiming deployment success.",
                                "confidence": 0.61,
                            },
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Agent must verify server state before claiming deployment success.",
                                "confidence": 0.95,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(len(mcp.saved), 1)
            self.assertIn('"confidence": 0.95', mcp.saved[0]["content"])
            self.assertEqual(report["review"], [])
            self.assertEqual(len(report["deduped"]), 1)

    def test_skips_candidate_when_existing_memory_is_similar(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "candidate_memories": [
                            {
                                "type": "rule",
                                "scope": "global:agent-rules",
                                "content": "Agent must verify server state before claiming deployment success.",
                                "confidence": 0.95,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mcp = ExistingMemoryMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(mcp.saved, [])
            self.assertEqual(len(report["deduped"]), 1)
            self.assertEqual(report["deduped"][0]["reason"], "similar existing memory")
            self.assertGreaterEqual(len(mcp.recall_calls), 2)

    def test_updates_memory_state_after_saved_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "session_id": "state-session",
                        "candidate_memories": [
                            {
                                "type": "preference",
                                "scope": "global:user-preferences",
                                "content": "User prefers private local embedding for SecondBrain.",
                                "confidence": 0.95,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            learner = MemoryLearner(self.make_config(tmp), mcp=FakeMcp(), llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(len(report["saved"]), 1)
            self.assertEqual(report["state"]["updated_blocks"][0]["scope"], "global:user-preferences")
            blocks = json.loads((Path(tmp) / "state" / "memory_blocks.json").read_text(encoding="utf-8"))
            self.assertEqual(blocks["blocks"]["global:user-preferences"]["version"], 1)
            timeline = json.loads((Path(tmp) / "state" / "preference_timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(timeline["events"][0]["source_session_id"], "state-session")

    def test_routes_memory_conflicts_to_review_without_saving(self):
        with tempfile.TemporaryDirectory() as tmp:
            LearningState(Path(tmp)).apply_saved_memories(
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
            inbox = Path(tmp) / "inbox"
            inbox.mkdir(parents=True)
            (inbox / "summary.json").write_text(
                json.dumps(
                    {
                        "schema": "session_summary.v1",
                        "session_id": "conflict-session",
                        "candidate_memories": [
                            {
                                "type": "project_state",
                                "scope": "project:secondbrain",
                                "content": "SecondBrain uses Gemini embedding API.",
                                "confidence": 0.95,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            mcp = FakeMcp()
            learner = MemoryLearner(self.make_config(tmp), mcp=mcp, llm=EmptyLlm())

            report = learner.run_once()

            self.assertEqual(mcp.saved, [])
            self.assertEqual(report["review"][0]["reason"], "memory conflict: embedding provider conflict")


if __name__ == "__main__":
    unittest.main()
