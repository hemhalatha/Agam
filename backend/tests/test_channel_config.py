import os
import unittest
from unittest.mock import patch

from src.util.channel_config import calling_enabled, messaging_enabled


class ChannelConfigTests(unittest.TestCase):
    def test_messaging_is_disabled_without_twilio_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(messaging_enabled())

    def test_messaging_is_enabled_only_with_both_twilio_credentials(self):
        with patch.dict(
            os.environ, {"TWILIO_ACCOUNT_SID": "AC123"}, clear=True
        ):
            self.assertFalse(messaging_enabled())

        with patch.dict(
            os.environ,
            {"TWILIO_ACCOUNT_SID": "AC123", "TWILIO_AUTH_TOKEN": "token"},
            clear=True,
        ):
            self.assertTrue(messaging_enabled())

    def test_calling_is_disabled_without_retell_key(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(calling_enabled())

    def test_calling_is_enabled_with_retell_key(self):
        with patch.dict(os.environ, {"RETELL_API_KEY": "key"}, clear=True):
            self.assertTrue(calling_enabled())


if __name__ == "__main__":
    unittest.main()
