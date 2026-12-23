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
