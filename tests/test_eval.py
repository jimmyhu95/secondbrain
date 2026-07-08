import unittest

from secondbrain_learner.eval import evaluate_recall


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


if __name__ == "__main__":
    unittest.main()
