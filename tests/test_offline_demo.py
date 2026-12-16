"""The default demo must not open sockets or need model credentials."""

import io
import socket
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from support_agent.demo import main


class OfflineDemoTest(unittest.TestCase):
    def test_default_demo_with_network_denied(self):
        output = io.StringIO()
        with (
            patch.object(socket, "socket", side_effect=AssertionError("network forbidden")),
            patch.object(
                socket, "create_connection", side_effect=AssertionError("network forbidden")
            ),
            patch.object(sys, "argv", ["support-demo"]),
            redirect_stdout(output),
        ):
            main()
        transcript = output.getvalue()
        self.assertIn("await_human", transcript)
        self.assertIn("simulated", transcript)
        self.assertIn("already_processed", transcript)
        self.assertIn("receipt", transcript)


if __name__ == "__main__":
    unittest.main()
