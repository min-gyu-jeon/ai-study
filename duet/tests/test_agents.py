import os
import subprocess
import unittest
from unittest.mock import MagicMock, patch

import agents


class AgentTests(unittest.TestCase):
    def test_parse_json(self):
        for response in ('{"ok":true}', '설명입니다. {"ok":true}  \n',
                         '설명\n```json\n{"ok":true}\n```\n',
                         '```javascript\n{"ok":true}\n```',
                         '```JSON\n{"ok":true}\n```', '```\n{"ok":true}\n```'):
            with self.subTest(response=response):
                self.assertEqual(agents.parse_json(response), {"ok": True})

    def test_invalid_json(self):
        for response in ('[{"ok":true}]', '설명 [{"ok":true}]',
                         '{"ok":true} 추가', '```json\n{}\n``` extra',
                         '{"number":NaN}', '', '```json\n[]\n```'):
            with self.subTest(response=response), self.assertRaises(agents.AgentError):
                agents.parse_json(response)

    def test_cli_arguments_and_environment(self):
        keys = ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY",
                "ANTHROPIC_AUTH_TOKEN")
        env = dict.fromkeys(keys, "test")
        env.update(DUET_CLI_TIMEOUT="5", GITHUB_TOKEN="test", AWS_SECRET_ACCESS_KEY="test",
                   PATH="/bin", LC_ALL="C", XDG_CONFIG_HOME="/tmp/config", https_proxy="proxy")
        allowed = {"PATH", "LC_ALL", "XDG_CONFIG_HOME", "https_proxy"}
        for provider, expected in (
            ("claude", ["claude", "-p", "--tools", "", "--no-session-persistence",
                        "--output-format", "text", "--strict-mcp-config", "--model", "test-model"]),
            ("codex", ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                       "--sandbox", "read-only", "--model", "test-model", "-"]),
        ):
            process = self.process(0, "prompt contains 429 and rate limit")
            with self.subTest(provider=provider), patch.dict(os.environ, env, clear=True), patch(
                "agents.subprocess.Popen", return_value=process
            ) as spawn:
                self.assertEqual(agents.call({"provider": provider, "model": "test-model"},
                                             "prompt"), "{}")
                self.assertEqual(spawn.call_args.args[0], expected)
                kwargs = spawn.call_args.kwargs
                process.communicate.assert_called_once_with("prompt", timeout=5)
                self.assertEqual(kwargs["env"], {key: env[key] for key in allowed})
                self.assertTrue(kwargs["start_new_session"])
                self.assertFalse(os.path.exists(kwargs["cwd"]))

    @staticmethod
    def process(code, stderr):
        process = MagicMock()
        process.__enter__.return_value = process
        process.returncode = code
        process.communicate.return_value = ("{}", stderr)
        return process

    def test_rate_limit(self):
        with patch("agents.subprocess.Popen", return_value=self.process(1, "Rate limit exceeded")):
            with self.assertRaisesRegex(agents.AgentError, "한도"):
                agents.call({"provider": "codex"}, "prompt")

    def test_timeout_kills_group_then_collects(self):
        process = self.process(1, "")
        process.communicate.side_effect = [subprocess.TimeoutExpired("codex", 1), ("", "")]
        with patch("agents.subprocess.Popen", return_value=process), patch("agents.os.killpg") as kill:
            with self.assertRaisesRegex(agents.AgentError, "시간 초과"):
                agents.call({"provider": "codex"}, "prompt")
        kill.assert_called_once_with(process.pid, agents.signal.SIGKILL)
        process.communicate.assert_called_with()

    def test_deeply_nested_json(self):
        response = '{"items":' + '[' * 10_000 + '0' + ']' * 10_000 + '}'
        with self.assertRaisesRegex(agents.AgentError, "중첩"):
            agents.parse_json(response)


    def test_failure_redacts_secrets_and_reads_stdout(self):
        for output, expected in (
            ("quota exceeded", "한도"),
            ("Your session expired", "인증"),
            ("request failed for person@example.com; API key=short123 sk-example-key Authorization: Bearer short456", "request failed"),
        ):
            process = self.process(1, "")
            process.communicate.return_value = (output, "")
            with patch("agents.subprocess.Popen", return_value=process):
                with self.assertRaisesRegex(agents.AgentError, expected) as raised:
                    agents.call({"provider": "codex"}, "prompt")
            for secret in ("person@example.com", "short123", "sk-example-key", "short456"):
                self.assertNotIn(secret, str(raised.exception))

    def test_status_discards_raw_output(self):
        def probe(command, **kwargs):
            self.assertEqual(kwargs["timeout"], 15)
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            if command[1] == "--version":
                stdout, stderr, code = "1.2.3 person@example.com sk-example-key", "", 0
            elif command[0] == "claude":
                stdout, stderr, code = '{"loggedIn":true,"email":"person@example.com","key":"sk-example-key"}', "", 0
            else:
                stdout, stderr, code = "", "Not logged in person@example.com sk-example-key", 1
            return subprocess.CompletedProcess(command, code, stdout, stderr)

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test"}), patch(
            "agents.subprocess.run", side_effect=probe
        ):
            self.assertEqual(agents.status(), [
                {"provider": "claude", "installed": True, "logged_in": True, "version": "1.2.3"},
                {"provider": "codex", "installed": True, "logged_in": False, "version": "1.2.3"},
            ])
        with patch("agents.subprocess.run", side_effect=FileNotFoundError):
            self.assertTrue(all(not item["installed"] and item["logged_in"] is None
                                for item in agents.status()))
