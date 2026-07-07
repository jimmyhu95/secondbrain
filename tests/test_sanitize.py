import unittest

from secondbrain_learner.sanitize import redact_sensitive, sensitivity_reasons


class SanitizeTest(unittest.TestCase):
    def test_redacts_common_secret_shapes(self):
        text = "token=abc123 OPENAI_API_KEY=example-api-key-value password: example-password cookie=example-cookie-value"
        redacted = redact_sensitive(text)

        self.assertNotIn("abc123", redacted)
        self.assertNotIn("example-api-key-value", redacted)
        self.assertNotIn("example-password", redacted)
        self.assertNotIn("example-cookie-value", redacted)
        self.assertIn("token=REDACTED", redacted)
        self.assertIn("OPENAI_API_KEY=REDACTED", redacted)

    def test_reports_sensitive_reasons(self):
        reasons = sensitivity_reasons("private_key=abc\nAuthorization: Bearer secret")

        self.assertIn("secret-like field", reasons)
        self.assertIn("bearer token", reasons)


if __name__ == "__main__":
    unittest.main()
