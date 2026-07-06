import unittest

from secondbrain_learner.mcp_client import McpClient


class RecordingMcpClient(McpClient):
    def __init__(self):
        super().__init__("https://mcp.example/", "token")
        self.calls = []

    def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return {"ok": True}


class McpClientTest(unittest.TestCase):
    def test_uses_secondbrain_tool_names(self):
        client = RecordingMcpClient()

        client.save("hello", "project:test")
        client.recall("hello", scope="project:test")
        client.document_list()

        self.assertEqual(client.calls[0][0], "secondbrain_save")
        self.assertEqual(client.calls[1][0], "secondbrain_recall")
        self.assertEqual(client.calls[2][0], "secondbrain_document_list")


if __name__ == "__main__":
    unittest.main()
