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

    def test_redacts_raw_api_key_shapes_without_field_names(self):
        text = "google=" + "AIzaSy" + ("A" * 33) + " openai=" + "sk-" + ("B" * 48)

        redacted = redact_sensitive(text)
        reasons = sensitivity_reasons(text)

        self.assertNotIn("AIzaSy", redacted)
        self.assertNotIn("sk-" + ("B" * 48), redacted)
        self.assertIn("raw api key", reasons)


if __name__ == "__main__":
    unittest.main()
