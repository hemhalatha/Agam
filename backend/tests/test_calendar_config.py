import os
import unittest
from unittest.mock import patch


class CalendarConfigTests(unittest.TestCase):
    def test_uses_the_explicit_calendar_id(self):
        from src.util.calendar_config import get_calendar_id

        with patch.dict(os.environ, {"GOOGLE_CALENDAR_ID": " team-calendar "}):
            self.assertEqual(get_calendar_id(), "team-calendar")

    def test_requires_a_calendar_instead_of_selecting_one_silently(self):
        from src.util.calendar_config import get_calendar_id

        for environment in ({}, {"GOOGLE_CALENDAR_ID": " "}):
            with self.subTest(environment=environment):
                with patch.dict(os.environ, environment, clear=True):
                    with self.assertRaisesRegex(RuntimeError, "GOOGLE_CALENDAR_ID"):
                        get_calendar_id()
