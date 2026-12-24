"""Run user-configured project checks."""
import os
import subprocess
import tempfile

import agents


def run_check(root: str, command: str, timeout: int = 180, *, on_start=None) -> dict:
    with tempfile.TemporaryFile() as output:
        with subprocess.Popen(
            ["/bin/sh", "-c", command], cwd=root, stdout=output,
            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env=agents.safe_env(), start_new_session=True,
        ) as process:
            suffix = ""
            try:
                if on_start:
                    on_start(process)
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                code = -1
                suffix = "\n시간 초과"
            finally:
                agents.kill_group(process)
                process.wait()
                if on_start:
                    on_start(None)
        # Four bytes per UTF-8 code point cover the requested character tail.
        size = output.seek(0, os.SEEK_END)
        start = output.seek(max(0, size - 80_004))
        tail = output.read(size - start).decode("utf-8", errors="replace")
    return {"command": command, "code": code, "output": (tail + suffix)[-20_000:]}
