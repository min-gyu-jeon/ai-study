"""Agent CLI adapters and response parsing."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import signal
import subprocess
import tempfile


class AgentError(ValueError):
    pass


_mock = None


def set_mock(fn) -> None:
    global _mock
    _mock = fn


_ENV_KEYS = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TERM", "TMPDIR",
    "CODEX_HOME", "CLAUDE_CONFIG_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "NODE_EXTRA_CA_CERTS",
}


def safe_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items()
            if key in _ENV_KEYS or key.startswith(("LC_", "XDG_"))}


def kill_group(process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def call(agent: dict, prompt: str, *, on_start=None) -> str:
    provider = agent["provider"]
    if provider == "mock":
        if _mock is None:
            raise AgentError("모의 에이전트가 등록되지 않았습니다.")
        response = _mock(agent, prompt)
    else:
        if provider == "claude":
            command = ["claude", "-p", "--tools", "", "--no-session-persistence",
                       "--output-format", "text", "--strict-mcp-config"]
        elif provider == "codex":
            command = ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                       "--sandbox", "read-only"]
        else:
            raise AgentError("지원하지 않는 에이전트입니다.")
        if agent.get("model"):
            command.extend(["--model", agent["model"]])
        if provider == "codex":
            command.append("-")
        try:
            timeout = float(os.environ.get("DUET_CLI_TIMEOUT", "600"))
            if not 0 < timeout < float("inf"):
                raise ValueError
        except ValueError as exc:
            raise AgentError("DUET_CLI_TIMEOUT은 양수여야 합니다.") from exc
        try:
            with tempfile.TemporaryDirectory() as cwd:
                with subprocess.Popen(
                    command, cwd=cwd, env=safe_env(), stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                    errors="replace", start_new_session=True,
                ) as process:
                    try:
                        if on_start:
                            on_start(process)
                        response, stderr = process.communicate(prompt, timeout=timeout)
                    except BaseException:
                        kill_group(process)
                        process.communicate()
                        raise
                    finally:
                        if on_start:
                            on_start(None)
        except FileNotFoundError as exc:
            raise AgentError(f"{provider} CLI를 찾을 수 없습니다.") from exc
        except subprocess.TimeoutExpired as exc:
            raise AgentError(f"{provider} 응답 시간 초과") from exc
        except OSError as exc:
            raise AgentError(f"{provider} CLI를 실행할 수 없습니다.") from exc
        if process.returncode:
            raise AgentError(_failure(provider, process.returncode, response, stderr))
    if not isinstance(response, str) or not response.strip():
        raise AgentError("에이전트 응답이 비어 있습니다.")
    return response


def _failure(provider, code, stdout, stderr):
    output = stdout + "\n" + stderr
    if re.search(r"(?:usage|rate)[ _-]*limit|quota exceeded|too many requests|"
                 r"\b429\b|hit your limit|out of (?:usage|credits)", output, re.I):
        return f"{provider} 사용량 또는 요청 한도에 도달했습니다."
    if re.search(r"not logged in|login required|please (?:log|sign) in|"
                 r"unauthorized|\b401\b|(?:token|session|login|authentication).*expired|"
                 r"expired.*(?:token|session)", output, re.I):
        return f"{provider} 로그인이 필요하거나 인증이 만료되었습니다."
    output = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)
    line = next((line.strip() for line in reversed(output.splitlines()) if line.strip()), "")
    line = re.sub(r"[\w.+%'-]+@[\w.-]+", "[가림]", line)
    line = re.sub(
        r"\b(?:bearer|(?:api[ _-]?)?key|(?:access[ _-]?)?token|secret|password|authorization)"
        r"""["']*(?:\s*[:=]\s*|\s+)(?:bearer\s+)?["']*[^\s,;"']+|"""
        r"\b(?:sk|rk|pk)[_-][\w-]+|\b(?:gh[pousr]_|github_pat_|xox[baprs]-|AKIA|ASIA)[\w-]+|"
        r"\b[A-Za-z0-9_+/=-]{24,}\b",
        "[가림]", line, flags=re.I,
    )
    message = f"{provider} CLI가 실패했습니다 (종료 코드 {code})."
    return f"{message} {line[:200]}" if line else message


def _probe(provider, args):
    try:
        return subprocess.run(
            [provider, *args], env=safe_env(), timeout=15, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def status() -> list[dict]:
    with ThreadPoolExecutor(max_workers=4) as pool:
        probes = {
            provider: (pool.submit(_probe, provider, ["--version"]),
                       pool.submit(_probe, provider, auth))
            for provider, auth in (("claude", ["auth", "status"]), ("codex", ["login", "status"]))
        }
        result = []
        for provider, (version_probe, auth_probe) in probes.items():
            version, auth = version_probe.result(), auth_probe.result()
            number, logged_in = "", None
            if version is not None and version.returncode == 0:
                match = re.search(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])", version.stdout)
                if match:
                    number = match[1]
            if auth is not None:
                if provider == "claude":
                    try:
                        data = json.loads(auth.stdout)
                        if isinstance(data, dict) and type(data.get("loggedIn")) is bool:
                            logged_in = data["loggedIn"]
                    except (ValueError, RecursionError):
                        pass
                else:
                    output = auth.stdout + "\n" + auth.stderr
                    if re.search(r"^\s*not logged in\b", output, re.I | re.M):
                        logged_in = False
                    elif auth.returncode == 0 and re.search(r"^\s*logged in\b", output, re.I | re.M):
                        logged_in = True
            result.append({"provider": provider, "installed": version is not None or auth is not None,
                           "logged_in": logged_in, "version": number})
        return result


def _reject_constant(value):
    raise ValueError(value)


def parse_json(text: str) -> dict:
    decoder = json.JSONDecoder(parse_constant=_reject_constant)
    # Locate the first decodable container, including arrays so their nested
    # objects cannot be mistaken for the root.
    for match in re.finditer(r"```[^`\s]*[ \t]*\r?\n|[\[{]", text, re.IGNORECASE):
        fenced = match.group().startswith("```")
        source = text[(match.end() if fenced else match.start()):].lstrip()
        try:
            value, end = decoder.raw_decode(source)
        except RecursionError as exc:
            raise AgentError("JSON 응답의 중첩이 너무 깊습니다.") from exc
        except ValueError:
            if fenced or match.start() == len(text) - len(text.lstrip()):
                break
            continue
        tail = source[end:].strip()
        if isinstance(value, dict) and tail == ("```" if fenced else ""):
            return value
        break
    raise AgentError("응답은 뒤에 추가 텍스트가 없는 JSON 객체여야 합니다.")
