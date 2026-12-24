import unittest
from unittest import mock

import stop


class StopTests(unittest.TestCase):
    def test_finds_servers_bound_to_loopback_and_lan_interfaces(self):
        netstat = "\n".join(
            (
                "  TCP    127.0.0.1:8770    0.0.0.0:0    LISTENING    1234",
                "  TCP    0.0.0.0:8771      0.0.0.0:0    LISTENING    5678",
                "  TCP    0.0.0.0:8080      0.0.0.0:0    LISTENING    9012",
            )
        )
        with mock.patch.object(stop.subprocess, "check_output", return_value=netstat), mock.patch.object(
            stop, "is_python", return_value=True
        ):
            self.assertEqual(stop.scan_ports(), {1234, 5678})


if __name__ == "__main__":
    unittest.main()
