import importlib
import os
import sys
import types
import unittest
from unittest.mock import Mock, patch


class GroqModelFactoryTests(unittest.TestCase):
    def test_uses_groq_key_and_configured_model(self):
        provider = types.ModuleType("langchain_openai")
        provider.ChatOpenAI = Mock(return_value="groq-model")
        with patch.dict(sys.modules, {"langchain_openai": provider}), patch.dict(
            os.environ,
            {
                "GROQ_API_KEY": "test-key",
                "GROQ_MODEL": "openai/gpt-oss-test",
                "GROQ_BASE_URL": "https://example.test/v1",
                "GROQ_TIMEOUT_SECONDS": "12",
            },
            clear=True,
        ), patch("dotenv.load_dotenv", return_value=False):
            sys.modules.pop("src.util.llm", None)
            module = importlib.import_module("src.util.llm")

            model = module.create_chat_model()

        self.assertEqual(model, "groq-model")
        provider.ChatOpenAI.assert_called_once_with(
            model="openai/gpt-oss-test",
            api_key="test-key",
            base_url="https://example.test/v1",
            timeout=12.0,
            max_retries=1,
        )

    def test_raises_clear_error_when_groq_key_is_missing(self):
        provider = types.ModuleType("langchain_openai")
        provider.ChatOpenAI = Mock()
        with patch.dict(sys.modules, {"langchain_openai": provider}), patch.dict(
            os.environ, {}, clear=True
        ), patch("dotenv.load_dotenv", return_value=False):
            sys.modules.pop("src.util.llm", None)
            module = importlib.import_module("src.util.llm")

            with self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY"):
                module.create_chat_model()

        provider.ChatOpenAI.assert_not_called()


if __name__ == "__main__":
    unittest.main()
