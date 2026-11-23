import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from yoke.tools.cli import main


class ToolCliTests(unittest.TestCase):
    def run_cli(self, arguments):
        with patch.dict("os.environ", {}, clear=True), redirect_stdout(io.StringIO()) as output:
            status = main(arguments)
        return status, json.loads(output.getvalue())

    def test_list_needs_no_model_configuration(self):
        status, result = self.run_cli(["list"])
        self.assertEqual(status, 0)
        self.assertEqual(len(result), 2)

    def test_count_words_cli(self):
        status, result = self.run_cli(["run", "count_words", '{"text":"hello local tools"}'])
        self.assertEqual(status, 0)
        self.assertEqual(result["data"], {"word_count": 3})

    def test_time_cli(self):
        status, result = self.run_cli(["run", "get_current_time", '{"timezone":"UTC"}'])
        self.assertEqual(status, 0)
        self.assertTrue(result["success"])
        self.assertEqual(result["data"]["timezone"], "UTC")

    def test_invalid_json_and_unknown_tool_are_structured(self):
        for name, arguments, code in (
            ("count_words", "not json", "invalid_arguments"),
            ("unknown", "{}", "unknown_tool"),
            ("count_words", "[]", "invalid_arguments"),
            ("", "{}", "unknown_tool"),
            ("", "not json", "invalid_arguments"),
            ("  ", "{}", "unknown_tool"),
        ):
            with self.subTest(name=name, arguments=arguments):
                status, result = self.run_cli(["run", name, arguments])
                self.assertEqual(status, 1)
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], code)
