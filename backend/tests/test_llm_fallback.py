import unittest
from unittest.mock import Mock, patch

from src.util import llm


class ProviderFallbackTests(unittest.TestCase):
    def setUp(self):
        self.state = (
            patch.object(llm, "_groq_cooldown_until", 0.0),
            patch.object(llm, "_fallback_disabled", False),
        )
        for context in self.state:
            context.start()
            self.addCleanup(context.stop)

    def test_invalid_gemini_key_disables_repeated_fallback_and_retries_primary(self):
        primary = Mock()
        primary.invoke.side_effect = [
            RuntimeError("Groq rate limited"),
            "primary recovered",
        ]
        invalid_key = RuntimeError("Please pass a valid API key")
        invalid_key.status_code = 400
        invalid_key.body = {
            "error": {
                "code": 400,
                "message": "Please pass a valid API key",
                "status": "INVALID_ARGUMENT",
            }
        }
        fallback = Mock()
        fallback.invoke.side_effect = invalid_key
        wrapped = llm.with_provider_fallback(primary, fallback, "test")

        with patch.object(llm, "_is_retryable_groq_failure", return_value=(True, True, "rate_limit")):
            with self.assertRaisesRegex(RuntimeError, "valid API key"):
                wrapped.invoke({})
            self.assertEqual(wrapped.invoke({}), "primary recovered")

        self.assertEqual(primary.invoke.call_count, 2)
        fallback.invoke.assert_called_once()
        self.assertTrue(llm._fallback_disabled)
        self.assertEqual(llm._groq_cooldown_until, 0.0)


if __name__ == "__main__":
    unittest.main()
