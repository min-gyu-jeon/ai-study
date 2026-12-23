"""Run and persist a single Duet job at a time."""
import difflib
import threading
import time
import uuid

import agents
import checks
import prompts
import storage
import workspace


RISKY = (
    "conftest.py", "Makefile", "makefile", "GNUmakefile", "package.json",
    "setup.py", "setup.cfg", "pyproject.toml", "tox.ini", "noxfile.py",
    "sitecustomize.py", "usercustomize.py", "Dockerfile", "Justfile", "CMakeLists.txt",
)
_RISKY_SUFFIXES = (".sh", ".bash", ".pth", ".mk")

_TERMINAL = {"done", "failed", "cancelled"}
_lock = threading.Lock()
_active = None
_process = None
_cancelled = threading.Event()
_approved = threading.Event()
_awaiting_approval = False


class _Cancelled(Exception):
    pass


def is_risky(path: str) -> bool:
    return path.rsplit("/", 1)[-1] in RISKY or path.endswith(_RISKY_SUFFIXES)


def busy() -> bool:
    with _lock:
        return _active is not None


def start(root: str, task: str, team: list[dict], test_command: str) -> str:
    global _active
    with _lock:
        if _active is not None:
            raise ValueError("진행 중인 작업이 있습니다.")
        names = [member.get("name") for member in team]
        if not names or any(not isinstance(name, str) or not name.strip() for name in names):
            raise ValueError("이름이 있는 팀원이 필요합니다.")
        if len(set(names)) != len(names):
            raise ValueError("팀원 이름은 중복될 수 없습니다.")
        job_id = uuid.uuid4().hex
        now = time.time()
        job = {
            "id": job_id, "root": root, "task": task,
            "team": [dict(member) for member in team], "test_command": test_command,
            "state": "planning", "created": now, "updated": now, "steps": [],
            "changes": {}, "checks": [], "reviews": [], "repairs": 0, "approval": None,
            "events": [], "error": "",
        }
        _active = job_id
        _cancelled.clear()
        try:
            _record(job, team[0]["name"], "계획 시작")
            threading.Thread(target=_run, args=(job,), daemon=True).start()
        except BaseException:
            _active = None
            raise
        return job_id


def cancel(job_id: str) -> None:
    with _lock:
        if _active == job_id:
            _cancelled.set()
            if _process is not None:
                agents.kill_group(_process)
        else:
            storage.load_job(job_id)


def approve(job_id: str) -> None:
    with _lock:
        if (_active != job_id or not _awaiting_approval
                or _approved.is_set() or _cancelled.is_set()):
            raise ValueError("승인 대기 중인 작업이 아닙니다.")
        _approved.set()


def rollback(job_id: str) -> None:
    with _lock:
        if _active is not None:
            raise ValueError("진행 중인 작업이 있습니다.")
        job = storage.load_job(job_id)
        if job["state"] not in _TERMINAL:
            raise ValueError("끝난 작업만 되돌릴 수 있습니다.")
        root = job["root"]
        changes = job["changes"]
        current_contents = {}
        for path, change in changes.items():
            current = workspace.read_file(root, path)
            if current != change["after"] and (
                "pending_after" not in change or current != change["pending_after"]
            ):
                raise ValueError(f"외부 변경 감지 · {path}")
            current_contents[path] = current
        for path in reversed(current_contents):
            current, before = current_contents[path], changes[path]["before"]
            if before != current:
                workspace.write_file(root, path, current, before)
        _record(job, "시스템", "변경 사항 되돌림")


def _record(job, actor, message):
    job["events"].append([time.time(), actor, message])
    storage.save_job(job)


def _boundary():
    if _cancelled.is_set():
        raise _Cancelled


def _track_process(process):
    global _process
    with _lock:
        _process = process
        if process is not None and _cancelled.is_set():
            agents.kill_group(process)


def _request(agent, prompt, validate):
    retry = prompt
    for attempt in range(3):
        _boundary()
        try:
            response = agents.call(agent, retry, on_start=_track_process)
        except agents.AgentError:
            _boundary()
            raise
        try:
            return validate(agents.parse_json(response))
        except ValueError as exc:
            _boundary()
            if attempt == 2:
                raise
            retry = f"{prompt}\n이전 응답 오류: {exc}\n형식과 조건에 맞는 JSON 객체만 다시 반환하세요."


def _plan(data, members, root):
    steps = data.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 6:
        raise ValueError("계획에는 1~6개의 단계가 필요합니다.")
    result = []
    ids = set()
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("계획 단계는 JSON 객체여야 합니다.")
        step_id, name, title, paths = (step.get(key) for key in ("id", "agent", "title", "files"))
        if not isinstance(step_id, str) or not step_id.strip() or step_id in ids:
            raise ValueError("계획 단계 ID가 비어 있거나 중복되었습니다.")
        if not isinstance(name, str) or name not in members:
            raise ValueError("계획에 등록되지 않은 팀원이 있습니다.")
        if not isinstance(title, str) or not title.strip() or not isinstance(paths, list):
            raise ValueError("계획 단계에 제목과 파일 목록이 필요합니다.")
        for path in paths:
            if not isinstance(path, str):
                raise ValueError("파일 경로는 문자열이어야 합니다.")
            workspace.safe_path(root, path)
        ids.add(step_id)
        result.append({"id": step_id, "agent": name, "title": title,
                       "files": list(dict.fromkeys(paths)), "status": "pending", "summary": ""})
    return result


def _work(data, allowed, truncated):
    files, summary = data.get("files"), data.get("summary")
    if not isinstance(files, list) or not isinstance(summary, str):
        raise ValueError("작업 응답에 파일 목록과 요약이 필요합니다.")
    updates = {}
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("파일 항목은 JSON 객체여야 합니다.")
        path = item.get("path")
        if not isinstance(path, str) or path not in allowed:
            raise ValueError("배정 범위 밖의 파일은 수정할 수 없습니다.")
        if path in truncated:
            raise ValueError(f"파일이 커서 전체 내용을 전달하지 못했습니다 · {path}")
        if path in updates or "content" not in item:
            raise ValueError("파일 경로가 중복되었거나 내용이 누락되었습니다.")
        content = item["content"]
        if content is not None and not isinstance(content, str):
            raise ValueError("파일 내용은 문자열 또는 null이어야 합니다.")
        if content is not None:
            try:
                size = len(content.encode("utf-8"))
            except UnicodeError as exc:
                raise ValueError("파일 내용은 UTF-8로 저장할 수 있어야 합니다.") from exc
            if size > workspace.MAX_FILE_BYTES:
                raise ValueError("파일 내용이 허용 크기를 초과했습니다.")
        updates[path] = content
    return updates, summary


def _review(data):
    ok, issues = data.get("ok"), data.get("issues")
    if type(ok) is not bool or not isinstance(issues, list) or any(
        not isinstance(issue, str) for issue in issues
    ):
        raise ValueError("검토 응답에 승인 여부와 문제 목록이 필요합니다.")
    return ok, issues


def _apply(job, agent, step, task, feedback):
    root = job["root"]
    changes = job["changes"]
    contents = {}
    for path in step["files"]:
        current = workspace.read_file(root, path)
        if path in changes and current != changes[path]["after"]:
            raise ValueError(f"외부 변경 감지 · {path}")
        contents[path] = current
    summaries = [item["summary"] for item in job["steps"] if item["status"] == "done"]
    prepared = prompts.prepare_work_files(contents)
    truncated = set(prepared[1])
    prompt = prompts.build_work(task, step, contents, summaries, feedback, prepared=prepared)
    updates, summary = _request(agent, prompt, lambda data: _work(data, contents, truncated))
    for path, new in updates.items():
        old = contents[path]
        if old == new:
            continue
        change = changes.setdefault(path, {"before": old, "after": old})
        change["pending_after"] = new
        storage.save_job(job)
        workspace.write_file(root, path, old, new)
        change["after"] = change.pop("pending_after")
        storage.save_job(job)
    return summary


def _diff(changes):
    parts = []
    for path, change in changes.items():
        before, after = change["before"], change["after"]
        if before == after:
            continue
        if before is None:
            parts.append(f"새 파일: {path}\n")
        if after is None:
            parts.append(f"삭제한 파일: {path}\n")
        parts.extend(difflib.unified_diff(
            (before or "").splitlines(keepends=True),
            (after or "").splitlines(keepends=True),
            fromfile=f"a/{path}" if before is not None else "/dev/null",
            tofile=f"b/{path}" if after is not None else "/dev/null",
        ))
    return "".join(parts)


def _wait_for_approval(job, last_approved):
    global _awaiting_approval
    snapshot = {path: change["after"] for path, change in job["changes"].items()}
    files = [path for path, content in snapshot.items()
             if path not in last_approved or last_approved[path] != content]
    with _lock:
        _boundary()
        _approved.clear()
        job["state"] = "approval"
        job["approval"] = {"files": files, "risky": [path for path in files if is_risky(path)],
                           "round": job["repairs"]}
        _record(job, "시스템", "검증 전 승인 대기")
        _awaiting_approval = True

    try:
        while not _approved.wait(0.2):
            _boundary()
        _boundary()
    finally:
        with _lock:
            _awaiting_approval = False

    job["approval"] = None
    job["state"] = "testing"
    _record(job, "사용자", "사용자가 검증을 승인함")
    return snapshot


def _execute(job):
    team = job["team"]
    members = {member["name"]: member for member in team}
    root = job["root"]
    task = job["task"]
    _boundary()
    rules = workspace.read_file(root, "AGENTS.md")
    prompt = prompts.build_plan(task, team, workspace.list_files(root), rules)
    job["steps"] = _request(team[0], prompt, lambda data: _plan(data, members, root))
    _record(job, team[0]["name"], f"계획 {len(job['steps'])}단계 작성")
    if rules:
        task += "\n\n프로젝트 AGENTS.md\n" + rules.encode("utf-8")[:60_000].decode("utf-8", "ignore")
    for step in job["steps"]:
        _boundary()
        job["state"] = "working"
        _record(job, step["agent"], f"{step['title']} 시작")
        try:
            step["summary"] = _apply(job, members[step["agent"]], step, task, None)
        except _Cancelled:
            raise
        except BaseException:
            step["status"] = "failed"
            raise
        step["status"] = "done"
        _record(job, step["agent"], step["summary"] or f"{step['title']} 완료")

    worker = members[job["steps"][-1]["agent"]]
    reviewer = next((agent for agent in team if agent["name"] != worker["name"]), worker)
    repair_step = {
        "id": "repair", "agent": worker["name"], "title": "검사 및 검토 결과 수정",
        "files": list(dict.fromkeys(path for step in job["steps"] for path in step["files"])),
    }
    last_approved = {}
    while True:
        _boundary()
        check = None
        if job["test_command"]:
            last_approved = _wait_for_approval(job, last_approved)
            _record(job, "시스템", "검사 시작")
            for path, change in job["changes"].items():
                if workspace.read_file(root, path) != change["after"]:
                    raise ValueError(f"외부 변경 감지 · {path}")
            _boundary()
            check = checks.run_check(root, job["test_command"], on_start=_track_process)
            job["checks"].append(check)
            for path, change in job["changes"].items():
                current = workspace.read_file(root, path)
                if current != change["after"]:
                    change["after"] = current
                    _record(job, "시스템", f"검증 명령이 파일을 수정함 · {path}")
            _record(job, "시스템", f"검사 종료 코드 {check['code']}")
        _boundary()
        job["state"] = "reviewing"
        _record(job, reviewer["name"], "검토 시작")
        output = f"종료 코드 {check['code']}\n{check['output']}" if check else ""
        prompt = prompts.build_review(task, _diff(job["changes"]), output)
        ok, issues = _request(reviewer, prompt, _review)
        job["reviews"].append({"agent": reviewer["name"], "ok": ok, "issues": issues})
        _record(job, reviewer["name"], "검토 승인" if ok else "검토 수정 요청")
        _boundary()
        if ok and (check is None or check["code"] == 0):
            return
        if job["repairs"] == 2:
            raise ValueError("두 차례 수정 후에도 검사 또는 검토를 통과하지 못했습니다.")
        job["repairs"] += 1
        job["state"] = "repairing"
        _record(job, worker["name"], f"{job['repairs']}차 수정 시작")
        feedback = {"check_output": output if check and check["code"] != 0 else "",
                    "review_issues": issues, "review_ok": ok}
        summary = _apply(job, worker, repair_step, task, feedback)
        _record(job, worker["name"], summary or "수정 완료")


def _run(job):
    global _active
    try:
        _execute(job)
        state, message = "done", "작업 완료"
    except _Cancelled:
        state, message = "cancelled", "작업 취소"
    except BaseException as exc:
        detail = str(exc).strip()
        state, message = "failed", f"작업 실패 · {detail}" if detail else "작업 실패"
    finally:
        with _lock:
            try:
                if state == "done" and _cancelled.is_set():
                    state, message = "cancelled", "작업 취소"
                job["approval"] = None
                job["state"] = state
                if state == "failed":
                    job["error"] = message
                _record(job, "시스템", message)
            finally:
                _active = None
