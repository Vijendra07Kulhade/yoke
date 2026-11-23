import json
import unittest
from unittest.mock import MagicMock

from yoke.app.config import Settings
from yoke.provider import Message, ModelError, ModelRequest, ToolCall
from yoke.providers.ollama import OllamaProvider
from yoke.tools.builtin import create_builtin_registry
from yoke.providers.transport import HttpResponse


def wire(message, **metadata):
    return HttpResponse(200, json.dumps({"done": True, "message": message, **metadata}).encode())


class OllamaToolsTests(unittest.TestCase):
    def setUp(self):
        self.transport = MagicMock()
        self.provider = OllamaProvider(Settings("model"), transport=self.transport)
        self.tools = create_builtin_registry().definitions()

    def test_schemas_calls_and_result_feedback_use_ollama_format(self):
        self.transport.post.side_effect = [
            HttpResponse(200, b'{"capabilities":["completion","tools"]}'),
            wire(
                {
                    "role": "assistant",
                    "thinking": "continuation metadata",
                    "tool_calls": [
                        {"function": {"name": "count_words", "arguments": {"text": "hi"}}}
                    ],
                }
            ),
            wire({"role": "assistant", "content": "one word"}),
        ]
        request = ModelRequest((Message("user", "Count hi"),), tools=self.tools)
        response = self.provider.complete(request)
        self.assertEqual(response.tool_calls, (ToolCall("count_words", {"text": "hi"}),))
        chat = json.loads(self.transport.post.call_args.kwargs["body"])
        self.assertEqual(chat["tools"][0]["type"], "function")
        self.assertIn("parameters", chat["tools"][0]["function"])
        self.provider.complete(
            ModelRequest(
                (
                    *request.messages,
                    Message(
                        "assistant",
                        "",
                        tool_calls=response.tool_calls,
                        reasoning=response.reasoning,
                    ),
                    Message("tool", '{"word_count":1}', tool_name="count_words"),
                ),
                tools=self.tools,
            )
        )
        feedback = json.loads(self.transport.post.call_args.kwargs["body"])
        self.assertEqual(
            feedback["messages"][-1],
            {"role": "tool", "content": '{"word_count":1}', "tool_name": "count_words"},
        )
        self.assertEqual(
            feedback["messages"][-2]["tool_calls"][0]["function"]["arguments"], {"text": "hi"}
        )
        self.assertEqual(feedback["messages"][-2]["thinking"], "continuation metadata")
        self.assertEqual(
            sum(call.args[0].endswith("/api/show") for call in self.transport.post.call_args_list),
            1,
        )

    def test_unsupported_model_stops_before_chat(self):
        self.transport.post.return_value = HttpResponse(200, b'{"capabilities":["completion"]}')
        with self.assertRaisesRegex(ModelError, "does not advertise tool"):
            self.provider.complete(ModelRequest.from_prompt("hello", tools=self.tools))
        self.assertEqual(self.transport.post.call_count, 1)
        self.assertTrue(self.transport.post.call_args.args[0].endswith("/api/show"))

    def test_malformed_capability_response_fails_closed(self):
        for body in (b"{}", b"not-json", b'{"capabilities":"tools"}'):
            with self.subTest(body=body):
                self.transport.post.return_value = HttpResponse(200, body)
                with self.assertRaises(ModelError):
                    self.provider.complete(ModelRequest.from_prompt("hello", tools=self.tools))

    def test_malformed_tool_call_is_not_executed_or_parsed_from_prose(self):
        self.transport.post.side_effect = [
            HttpResponse(200, b'{"capabilities":["tools"]}'),
            wire(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"arguments": {}}}],
                }
            ),
        ]
        with self.assertRaises(ModelError):
            self.provider.complete(ModelRequest.from_prompt("hello", tools=self.tools))

    def test_unsolicited_calls_are_rejected_on_text_only_path(self):
        self.transport.post.return_value = wire(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "count_words", "arguments": {"text": "hi"}}},
                ],
            }
        )
        with self.assertRaisesRegex(ModelError, "not enabled"):
            self.provider.complete(ModelRequest.from_prompt("hello"))

    def test_nonfinite_arguments_are_rejected_as_invalid_json(self):
        self.transport.post.side_effect = [
            HttpResponse(200, b'{"capabilities":["tools"]}'),
            HttpResponse(
                200,
                b'{"done":true,"message":{"role":"assistant","content":"",'
                b'"tool_calls":[{"function":{"name":"count_words","arguments":{"text":NaN}}}]}}',
            ),
        ]
        with self.assertRaisesRegex(ModelError, "invalid JSON"):
            self.provider.complete(ModelRequest.from_prompt("hello", tools=self.tools))
