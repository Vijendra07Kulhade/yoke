import json
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from yoke.security.credentials import (
    BearerCredential,
    CredentialError,
    EnvironmentCredentialProvider,
    FakeCredentialProvider,
    redact_headers,
)


class CredentialTests(unittest.TestCase):
    def test_environment_provider_reads_current_value_and_hides_secrets(self):
        provider = EnvironmentCredentialProvider()
        with patch.dict("os.environ", {"GATEWAY_API_KEY": "first-secret"}, clear=True):
            first = provider.get()
            self.assertEqual(first.token, "first-secret")
        with patch.dict("os.environ", {"GATEWAY_API_KEY": "second-secret"}, clear=True):
            self.assertEqual(provider.get().token, "second-secret")
        self.assertNotIn("first-secret", repr(first))

    def test_fake_provider_can_issue_a_sequence_of_short_lived_credentials(self):
        now = datetime.now(UTC)
        first = BearerCredential("first-secret", expires_at=now + timedelta(minutes=1))
        second = BearerCredential("second-secret", expires_at=now + timedelta(minutes=2))
        provider = FakeCredentialProvider([first, second])
        self.assertEqual([provider.get(), provider.get(), provider.get()], [first, second, second])
        self.assertEqual(provider.calls, 3)
        with self.assertRaises(CredentialError):
            first.ensure_valid(now=now + timedelta(minutes=1))

    def test_missing_invalid_and_expired_credentials_fail_safely(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaises(CredentialError):
            EnvironmentCredentialProvider().get()
        for token in ("", "secret\r\ninjected", "secret value", "x" * 8193):
            with self.subTest(length=len(token)), self.assertRaises(CredentialError) as caught:
                BearerCredential(token)
            if token:
                self.assertNotIn(token, str(caught.exception))
        with self.assertRaises(CredentialError):
            BearerCredential("secret", expires_at=datetime.now())

    def test_header_redaction_masks_credentials_and_custom_values(self):
        headers = {
            "Authorization": "Bearer secret",
            "api-key": "other-secret",
            "X-Tenant-ID": "private-tenant",
            "Content-Type": "application/json",
        }
        redacted = redact_headers(headers)
        self.assertEqual(redacted["Authorization"], "[REDACTED]")
        self.assertEqual(redacted["X-Tenant-ID"], "[REDACTED]")
        self.assertNotIn("other-secret", json.dumps(redacted))
        self.assertEqual(headers["Authorization"], "Bearer secret")
