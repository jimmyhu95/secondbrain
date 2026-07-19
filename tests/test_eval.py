import unittest

from secondbrain_learner.eval import DEFAULT_RECALL_CASES, evaluate_recall


class FakeRecallMcp:
    def __init__(self, responses=None, fail_scopes=None):
        self.responses = responses or {}
        self.fail_scopes = set(fail_scopes or [])
        self.calls = []

    def recall(self, query, scope=None):
        self.calls.append({"query": query, "scope": scope})
        if scope in self.fail_scopes:
            raise RuntimeError("recall unavailable")
        return self.responses.get(scope, {"results": []})


class RecallEvalTest(unittest.TestCase):
    def test_evaluates_recall_cases_with_pass_fail_counts(self):
        mcp = FakeRecallMcp(
            {
                "global:agent-rules": {
                    "results": [{"chunks": [{"content": "Conversations are not uploaded automatically; user approval is required."}]}]
                },
                "project:secondbrain": {
                    "results": [{"chunks": [{"content": "SecondBrain is deployed under /opt/secondbrain in containers."}]}]
                },
            }
        )

        report = evaluate_recall(
            mcp,
            cases=[
                {
                    "id": "auto_upload",
                    "query": "Do agents automatically upload conversations?",
                    "scope": "global:agent-rules",
                    "expected_any": ["not uploaded automatically"],
                },
                {
                    "id": "deployment",
                    "query": "Where is SecondBrain deployed?",
                    "scope": "project:secondbrain",
                    "expected_any": ["/opt/secondbrain"],
                },
                {
                    "id": "missing",
                    "query": "What are the user's durable preferences?",
                    "scope": "global:user-preferences",
                    "expected_any": ["prefers"],
                },
            ],
        )

        self.assertEqual(report["total"], 3)
        self.assertEqual(report["passed"], 2)
        self.assertFalse(report["cases"][2]["passed"])

    def test_marks_recall_errors_as_failed_cases(self):
        mcp = FakeRecallMcp(fail_scopes={"global:agent-rules"})

        report = evaluate_recall(
            mcp,
            cases=[
                {
                    "id": "auto_upload",
                    "query": "Do agents automatically upload conversations?",
                    "scope": "global:agent-rules",
                    "expected_any": ["not uploaded automatically"],
                }
            ],
        )

        self.assertEqual(report["passed"], 0)
        self.assertIn("recall unavailable", report["cases"][0]["error"])

    def test_matches_unicode_escape_keywords(self):
        mcp = FakeRecallMcp(
            {
                "global:agent-rules": {
                    "results": [{"chunks": [{"content": "\u5bf9\u8bdd\u4e0d\u4f1a\u81ea\u52a8\u4e0a\u4f20\uff0c\u9700\u8981\u7528\u6237\u660e\u786e\u8981\u6c42\u3002"}]}]
                }
            }
        )

        report = evaluate_recall(
            mcp,
            cases=[
                {
                    "id": "auto_upload",
                    "query": "agent \u662f\u5426\u4f1a\u81ea\u52a8\u4e0a\u4f20\u5bf9\u8bdd\uff1f",
                    "scope": "global:agent-rules",
                    "expected_any": ["\u4e0d\u4f1a\u81ea\u52a8"],
                }
            ],
        )

        self.assertEqual(report["passed"], 1)

    def test_default_recall_cases_use_stable_ascii_queries_for_text_index(self):
        cases = {case["id"]: case for case in DEFAULT_RECALL_CASES}

        self.assertIn("not uploaded automatically", cases["auto_upload"]["query"])
        self.assertIn("containerized private deployments", cases["user_preferences"]["query"])

    def test_default_cases_reject_generic_keyword_only_results(self):
        mcp = FakeRecallMcp(
            {
                "global:learning-digest": {"results": [{"chunks": [{"content": "An MCP service exists."}]}]},
                "global:agent-rules": {
                    "results": [{"chunks": [{"content": "Content is not uploaded automatically."}]}]
                },
                "project:secondbrain": {"results": [{"chunks": [{"content": "A container is deployed."}]}]},
                "global:user-preferences": {"results": [{"chunks": [{"content": "The user prefers tools."}]}]},
            }
        )

        report = evaluate_recall(mcp)

        self.assertEqual(report["passed"], 0)


if __name__ == "__main__":
    unittest.main()
