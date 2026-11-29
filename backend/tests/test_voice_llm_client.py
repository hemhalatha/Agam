import unittest
import sys
import types
from pathlib import Path

voice_package = types.ModuleType("app_retell")
voice_package.__path__ = [str(Path(__file__).resolve().parents[1] / "app-retell")]
sys.modules.setdefault("app_retell", voice_package)

from app_retell.custom_types import Utterance
from app_retell.voice_llm_client import VoiceLlmClient


class VoiceLlmClientTests(unittest.TestCase):
    def test_transcript_conversion_returns_latest_turn_without_model_client(self):
        client = VoiceLlmClient()
        transcript = [
            Utterance(role="user", content="Find homes in Pune"),
            Utterance(role="agent", content="What is your budget?"),
            Utterance(role="user", content="Under 80 lakh"),
        ]

        self.assertEqual(
            client.convert_transcript_to_message(transcript), "Under 80 lakh"
        )
        self.assertFalse(hasattr(client, "client"))

    def test_initial_message_keeps_retell_response_shape(self):
        response = VoiceLlmClient().draft_begin_message()

        self.assertEqual(response.response_type, "response")
        self.assertEqual(response.response_id, 0)
        self.assertTrue(response.content_complete)


if __name__ == "__main__":
    unittest.main()
