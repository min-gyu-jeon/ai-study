"""승인한 Python 소스만 일회용 컨테이너에 전달합니다."""
import json
import os
import selectors
import subprocess
import tempfile
import threading
import time
import uuid

import projects

IMAGE = "nvcr.io/nvidia/pytorch:21.11-py3"
LIMIT = 30
MAX_OUTPUT = 65536
slot = threading.Lock()


def source_for(target):
    if not isinstance(target, dict) or not target.get("version"):
        raise ValueError("저장한 파일을 다시 열고 실행하세요.")
    path, _, notebook, info = projects.load(target)
    if notebook is not None:
        if notebook["cells"][target.get("cell", 0)]["cell_type"] != "code":
            raise ValueError("Python 코드 셀만 실행할 수 있습니다.")
    elif path.suffix != ".py":
        raise ValueError("Python 파일 또는 코드 셀을 선택하세요.")
    if not info["source"].strip():
        raise ValueError("실행할 코드가 없습니다.")
    return info["source"]


def run_python(source):
    name = "mingyu-check-" + uuid.uuid4().hex
    # 호스트 디렉터리, 로그인 정보, Docker 소켓을 컨테이너에 전달하지 않습니다.
    command = [
        "docker", "run", "--pull=never", "--rm", "-i", "--name", name,
        "--network", "none", "--read-only", "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--pids-limit", "64", "--cpus", "2", "--memory", "2g", "--memory-swap", "2g",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m", "--workdir", "/tmp",
        "--log-driver", "none", "-e", "HOME=/tmp", "-e", "NVIDIA_VISIBLE_DEVICES=void",
        "--entrypoint", "/usr/bin/timeout", IMAGE, "-k", "2", str(LIMIT),
        "python3", "-u", "-B", "-"
    ]
    started = time.monotonic()
    output = bytearray()
    reason = ""
    # stdin을 파일로 전달해 긴 소스 전송과 출력 수집이 서로 막히지 않게 합니다.
    with tempfile.TemporaryFile() as src, selectors.DefaultSelector() as poll:
        src.write(source.encode("utf-8"))
        src.seek(0)
        proc = subprocess.Popen(command, stdin=src, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            poll.register(proc.stdout, selectors.EVENT_READ)
            while True:
                remaining = LIMIT + 15 - (time.monotonic() - started)
                if remaining <= 0 or not poll.select(remaining):
                    reason = "실행 시간 초과"
                    break
                block = os.read(proc.stdout.fileno(), 8192)
                if not block:
                    proc.wait(timeout=5)
                    break
                output.extend(block)
                if len(output) > MAX_OUTPUT:
                    reason = "출력 64 KiB 초과"
                    break
        except subprocess.TimeoutExpired:
            reason = "컨테이너 종료 시간 초과"
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
                try:
                    subprocess.run(["docker", "rm", "-f", name], timeout=6,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except subprocess.TimeoutExpired:
                    pass
            proc.stdout.close()
    code = proc.returncode
    if not reason:
        reason = {0: "정상 종료", 124: "실행 시간 초과", 125: "Docker 시작 실패",
                  137: "강제 종료 · 메모리 또는 시간 제한 확인"}.get(code, "Python 실행 실패")
    return dict(ok=code == 0 and reason == "정상 종료", code=code, reason=reason,
                output=output[:MAX_OUTPUT].decode("utf-8", "replace"),
                seconds=round(time.monotonic()-started, 2), image=IMAGE, limit=LIMIT)


def verify(target, logs):
    if not slot.acquire(blocking=False):
        raise ValueError("다른 실행이 끝난 뒤 다시 시도하세요.")
    try:
        source = source_for(target)
        result = run_python(source)
        logs.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = logs / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex + ".json")
        result.update(target=target, log=str(path))
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    finally:
        slot.release()
