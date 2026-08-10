from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import requests

from src.notifications.slack_notifier import (
    _build_failure_message,
    _send_safely,
)


class SlackNotifierSecurityTest(unittest.TestCase):
    def test_failure_message_redacts_urls_and_secret_assignments(self) -> None:
        secret = "test-secret-value"
        context = {
            "exception": RuntimeError(
                "request failed at "
                f"https://example.test/path?api_key={secret} "
                f"password={secret}"
            )
        }

        message = _build_failure_message(context)

        self.assertNotIn(secret, message)
        self.assertNotIn("https://example.test", message)
        self.assertIn("<redacted-url>", message)
        self.assertIn("password=<redacted>", message)

    @patch("src.notifications.slack_notifier.send_slack_message")
    def test_slack_transport_error_does_not_print_webhook_url(
        self,
        send_slack_message_mock,
    ) -> None:
        webhook_url = "https://hooks.slack.test/services/test-secret"
        send_slack_message_mock.side_effect = requests.ConnectionError(
            f"Failed to connect to {webhook_url}"
        )
        output = io.StringIO()

        with redirect_stdout(output):
            _send_safely("test message")

        self.assertNotIn(webhook_url, output.getvalue())
        self.assertIn("error_type=ConnectionError", output.getvalue())


if __name__ == "__main__":
    unittest.main()
