import unittest
from dataclasses import FrozenInstanceError

from yoke.provider import Message, ModelRequest


class RequestTests(unittest.TestCase):
    def test_prompt_becomes_a_user_message(self):
        self.assertEqual(ModelRequest.from_prompt("hello").messages, (Message("user", "hello"),))

    def test_messages_are_an_immutable_snapshot(self):
        messages = [Message("system", "Be brief."), Message("user", "hello")]
        request = ModelRequest(messages)
        messages.clear()
        self.assertEqual(len(request.messages), 2)
        with self.assertRaises(FrozenInstanceError):
            request.messages[0].content = "changed"

    def test_rejects_invalid_messages(self):
        for role, content in (("tool", "text"), ("user", ""), ("user", "  "), ("user", 1)):
            with self.subTest(role=role, content=content), self.assertRaises(ValueError):
                Message(role, content)

    def test_rejects_empty_or_untyped_request(self):
        for messages in ((), ("raw text",)):
            with self.subTest(messages=messages), self.assertRaises(ValueError):
                ModelRequest(messages)


if __name__ == "__main__":
    unittest.main()
