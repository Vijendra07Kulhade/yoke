import io
import unittest
from unittest.mock import patch

from yoke.providers.transport import HttpResponse, StdlibHttpTransport


class TransportTests(unittest.TestCase):
    def test_https_request_and_cleanup(self):
        with patch("yoke.providers.transport.HTTPSConnection") as connection_class:
            connection = connection_class.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.getheader.return_value = None
            response.read1.side_effect = io.BytesIO(b"reply").read
            result = StdlibHttpTransport().post(
                "https://localhost:1234/v1/chat?mode=text",
                body=b"request",
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
        self.assertEqual(result, HttpResponse(200, b"reply"))
        connection_class.assert_called_once_with("localhost", 1234, timeout=30)
        connection.request.assert_called_once_with(
            "POST",
            "/v1/chat?mode=text",
            body=b"request",
            headers={"Content-Type": "application/json"},
        )
        connection.close.assert_called_once()

    def test_read_failure_closes_connection(self):
        with patch("yoke.providers.transport.HTTPConnection") as connection_class:
            connection = connection_class.return_value
            connection.getresponse.return_value.status = 200
            connection.getresponse.return_value.read1.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                StdlibHttpTransport().post("http://localhost", body=b"", headers={}, timeout=1)
        connection.close.assert_called_once()

    def test_redirect_is_returned_without_following_it(self):
        with patch("yoke.providers.transport.HTTPConnection") as connection_class:
            connection = connection_class.return_value
            connection.getresponse.return_value.status = 302
            result = StdlibHttpTransport().post(
                "http://localhost",
                body=b"",
                headers={},
                timeout=1,
            )
        self.assertEqual(result, HttpResponse(302, b""))
        connection.request.assert_called_once()
        connection.getresponse.return_value.read1.assert_not_called()
        connection.close.assert_called_once()
