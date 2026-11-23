import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from yoke.tools.builtin import create_builtin_registry


class BuiltinToolTests(unittest.TestCase):
    def setUp(self):
        self.registry = create_builtin_registry()

    def test_count_words_uses_whitespace(self):
        for text, count in (
            ("", 0),
            ("  ", 0),
            ("one two\nthree\tfour", 4),
            ("hello, world!", 2),
            ("café 你好", 2),
            ("don't-stop", 1),
        ):
            with self.subTest(text=text):
                result = self.registry.execute("count_words", {"text": text})
                self.assertTrue(result.success)
                self.assertEqual(result.data, {"word_count": count})

    def test_current_time_converts_to_requested_zone(self):
        fixed = datetime(2026, 11, 21, 12, 30, tzinfo=UTC)
        with patch("yoke.tools.builtin.datetime") as clock:
            clock.now.side_effect = lambda zone: fixed.astimezone(zone)
            utc = self.registry.execute("get_current_time", {"timezone": "UTC"})
            pacific = self.registry.execute("get_current_time", {"timezone": "America/Los_Angeles"})
        self.assertTrue(utc.success)
        self.assertEqual(utc.data["datetime"], "2026-11-21T12:30:00+00:00")
        self.assertEqual(
            pacific.data,
            {"timezone": "America/Los_Angeles", "datetime": "2026-11-21T04:30:00-08:00"},
        )

    def test_invalid_timezone_has_a_clear_error(self):
        for name in ("Not/A_Real_Zone", "", "/etc/passwd", "../secret"):
            with self.subTest(timezone=name):
                result = self.registry.execute("get_current_time", {"timezone": name})
                self.assertFalse(result.success)
                self.assertEqual(result.error.code, "invalid_arguments")

    def test_listing_does_not_execute_tools(self):
        with patch("yoke.tools.builtin.datetime") as clock:
            self.assertEqual(
                {schema["name"] for schema in self.registry.schemas()},
                {"count_words", "get_current_time"},
            )
        clock.now.assert_not_called()
