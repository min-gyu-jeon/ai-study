import subprocess
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

import checks


class CheckTests(unittest.TestCase):
    def test_output_tail(self):
        script = "import sys; print('첫' * 21000, flush=True); print('끝', file=sys.stderr)"
        command = shlex.join([sys.executable, "-c", script])
        with tempfile.TemporaryDirectory() as root:
            result = checks.run_check(root, command)
        self.assertEqual(result, {"command": command, "code": 0,
                                  "output": "첫" * 19997 + "\n끝\n"})

    def test_timeout(self):
        with tempfile.TemporaryDirectory() as root:
            result = checks.run_check(root, "echo start; sleep 30 & wait", timeout=0.2)
        self.assertEqual(result["code"], -1)
        self.assertIn("start", result["output"])
        self.assertTrue(result["output"].endswith("시간 초과"))

    def test_stdin_is_devnull_and_environment_is_filtered(self):
        command = 'if read value; then exit 3; fi; test -z "${DUET_TEST_SECRET+x}"'
        with tempfile.TemporaryDirectory() as root, patch.dict(
            "os.environ", {"DUET_TEST_SECRET": "secret"}
        ), patch("checks.subprocess.Popen", wraps=subprocess.Popen) as spawn:
            result = checks.run_check(root, command)
        self.assertEqual(result["code"], 0)
        self.assertEqual(spawn.call_args.kwargs["stdin"], subprocess.DEVNULL)
