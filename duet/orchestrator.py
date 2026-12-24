"""Run and persist a single Duet job at a time."""
from contextlib import contextmanager
import difflib
import json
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
_awaiting_approval = None
_revision = None
_gate = ""


class _Cancelled(Exception):
    pass


def is_risky(path: str) -> bool:
    return path.rsplit("/", 1)[-1] in RISKY or path.endswith(_RISKY_SUFFIXES)


def active() -> str:
    with _lock:
        return _active or ""


def busy() -> bool:
    return bool(active())


def _parent_context(parent, root):
    """이전 작업을 프롬프트에 넣을 20KB 이하의 참고 데이터로 줄인다."""
    previous = storage.load_job(parent)
    if previous["root"] != root or previous["state"] not in _TERMINAL:
        raise ValueError("같은 프로젝트에서 끝난 작업만 이어서 할 수 있습니다.")
    fields = {
        "task": previous["task"],
        "steps": [step.get("summary", "") for step in previous.get("steps", [])],
        "issues": (previous.get("reviews") or [{}])[-1].get("issues", []),
        "error": previous.get("error", ""),
        "rolled_back": previous.get("rolled_back", False),
    }
    # Reserve space for every field, even when one field is very long.
    budget = 19_800
    sections = []
    values = {key: json.dumps(value, ensure_ascii=False) for key, value in fields.items()}
    for index, key in enumerate(sorted(values, key=lambda key: len(values[key].encode("utf-8")))):
        value = prompts._clip(values[key], budget // (len(values) - index))
        sections.append(f"{key}: {value}")
        budget -= len(value.encode("utf-8"))
    return "\n".join(sections)


def start(root: str, task: str, team: list[dict], test_command: str, *,
          confirm_plan=False, parent="", new_project=False) -> str:
    global _active
    with _lock:
        if _active is not None:
            raise ValueError("진행 중인 작업이 있습니다.")
        names = [member.get("name") for member in team]
        if not names or any(not isinstance(name, str) or not name.strip() for name in names):
            raise ValueError("이름이 있는 팀원이 필요합니다.")
        if len(set(names)) != len(names):
            raise ValueError("팀원 이름은 중복될 수 없습니다.")
        context = _parent_context(parent, root) if parent else ""
        job_id = uuid.uuid4().hex
        now = time.time()
        job = {
            "id": job_id, "root": root, "task": task,
            "team": [dict(member) for member in team], "test_command": test_command,
            "state": "planning", "created": now, "updated": now, "steps": [],
            "changes": {}, "checks": [], "reviews": [], "repairs": 0, "approval": None,
            "events": [], "error": "", "confirm_plan": confirm_plan,
            "parent": parent, "rolled_back": False, "gate": "", "spans": [],
            "new_project": new_project, "design": "", "run_command": "",
        }
        _active = job_id
        _cancelled.clear()
        try:
            _record(job, team[0]["name"], "계획 시작")
            threading.Thread(target=_run, args=(job, context), daemon=True).start()
        except BaseException:
            _active = None
            raise
        return job_id


def cancel(job_id: str) -> None:
    with _lock:
        if _active == job_id:
            _cancelled.set()
            _approved.set()
            if _process is not None:
                agents.kill_group(_process)
        else:
            storage.load_job(job_id)


def _answer(job_id, states, gate, note=None):
    """대기 중인 확인에 답한다. gate가 있으면 그 화면이 본 확인 요청일 때만 받는다."""
    global _revision
    with _lock:
        if (_active != job_id or _awaiting_approval not in states
                or _approved.is_set() or _cancelled.is_set()):
            raise ValueError("승인 대기 중인 작업이 아닙니다.")
        if gate is not None and gate != _gate:
            raise ValueError("이미 처리된 확인입니다. 지금 화면의 내용을 다시 확인하세요.")
        _revision = note
        _approved.set()


def approve(job_id: str, gate: str | None = None) -> None:
    _answer(job_id, ("plan_approval", "approval"), gate)


def revise(job_id: str, note: str, gate: str | None = None) -> None:
    if not isinstance(note, str) or not note.strip() or len(note) > 4000:
        raise ValueError("수정 의견은 1~4000자로 입력하세요.")
    _answer(job_id, ("plan_approval",), gate, note)


def delete(job_id: str) -> None:
    with _lock:
        job = storage.load_job(job_id)
        if _active == job_id or job["state"] not in _TERMINAL:
            raise ValueError("끝난 작업의 기록만 지울 수 있습니다.")
        storage.delete_job(job_id)


def rollback(job_id: str) -> None:
    with _lock:
        if _active is not None:
            raise ValueError("진행 중인 작업이 있습니다.")
        job = storage.load_job(job_id)
        if job["state"] not in _TERMINAL:
            raise ValueError("끝난 작업만 되돌릴 수 있습니다.")
        if job.get("rolled_back", False):
            raise ValueError("이미 되돌린 작업입니다.")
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

        restored = []
        event_count = len(job["events"])
        try:
            for path in reversed(current_contents):
                current, before = current_contents[path], changes[path]["before"]
                if before != current:
                    workspace.write_file(root, path, current, before)
                    restored.append(path)
            job["rolled_back"] = True
            _record(job, "시스템", "변경 사항 되돌림")
        except Exception:
            del job["events"][event_count:]
            failures = []
            for path in reversed(restored):
                try:
                    workspace.write_file(root, path, changes[path]["before"], current_contents[path])
                except Exception:
                    failures.append(path)
            if failures:
                # Accept these already restored files on a subsequent retry.
                for path in failures:
                    changes[path]["pending_after"] = changes[path]["before"]
                job["rolled_back"] = False
                storage.save_job(job)
                raise ValueError("되돌리기 복구 실패 · " + ", ".join(failures))
            raise


@contextmanager
def _span(job, agent, kind, label):
    span = {"agent": agent, "kind": kind, "label": label, "start": time.time(), "end": None}
    job["spans"].append(span)
    storage.save_job(job)
    try:
        yield
    finally:
        span["end"] = time.time()
        storage.save_job(job)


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


def _project_info(data):
    """새 프로젝트 계획의 설계와 명령을 검사한다. 명령은 사용자가 승인하거나 직접 실행한다."""
    info = {}
    for key, limit in (("design", 20_000), ("test_command", 2000), ("run_command", 2000)):
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > limit or "\0" in value:
            raise ValueError(f"새 프로젝트 계획의 {key}는 {limit}자 이하 문자열이어야 합니다.")
        info[key] = value.strip()
    if not info["design"]:
        raise ValueError("새 프로젝트 계획에는 design이 필요합니다.")
    return info


def _plan(data, members, root, limit):
    steps = data.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= limit:
        raise ValueError(f"계획에는 1~{limit}개의 단계가 필요합니다.")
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


def _apply(job, agent, step, task, feedback, context):
    root = job["root"]
    changes = job["changes"]
    contents = {}
    for path in step["files"]:
        current = workspace.read_file(root, path)
        if path in changes and current != changes[path]["after"]:
            raise ValueError(f"외부 변경 감지 · {path}")
        contents[path] = current
    summaries = [item["summary"] for item in job["steps"] if item["status"] == "done"]
    references = {path: change["after"] for path, change in changes.items()
                  if path not in contents and change["after"] is not None}
    prepared = prompts.prepare_work_files(contents)
    truncated = set(prepared[1])
    prompt = prompts.build_work(task, step, contents, summaries, feedback, prepared=prepared, parent=context,
                                design=job["design"], references=references)
    updates, summary = _request(agent, prompt, lambda data: _work(data, contents, truncated))
    _boundary()
    for path, new in updates.items():
        _boundary()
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


def _git_path(path):
    # Git reads quoted names as bytes, with octal escapes for non-ASCII bytes.
    return '"' + "".join(
        chr(byte) if 32 <= byte < 127 and byte not in (34, 92) else f"\\{byte:03o}"
        for byte in path.encode("utf-8")
    ) + '"'


def _lines(content):
    lines = (content or "").split("\n")
    return [line + "\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])


def _diff(changes):
    parts = []
    for path, change in changes.items():
        before, after = change["before"], change["after"]
        if before == after:
            continue
        a, b = _git_path(f"a/{path}"), _git_path(f"b/{path}")
        parts.append(f"diff --git {a} {b}\n")
        if before is None:
            parts.append("new file mode 100644\n")
        if after is None:
            parts.append("deleted file mode 100644\n")
        for line in difflib.unified_diff(
            _lines(before),
            _lines(after),
            fromfile=a if before is not None else "/dev/null",
            tofile=b if after is not None else "/dev/null",
        ):
            parts.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(parts)


def patch(job_id: str) -> str:
    return _diff(storage.load_job(job_id)["changes"])


def _wait_for_approval(job, state, message):
    global _awaiting_approval, _revision, _gate
    with _lock:
        _boundary()
        _approved.clear()
        _revision = None
        _gate = job["gate"] = uuid.uuid4().hex
        job["state"] = state
        span = {"agent": "사용자", "kind": "approval", "label": message,
                "start": time.time(), "end": None}
        job["spans"].append(span)
        _record(job, "시스템", message)
        _awaiting_approval = state

    _approved.wait()
    with _lock:
        _awaiting_approval = None
        span["end"] = time.time()
        _boundary()
        return _revision


def _execute(job, context):
    team = job["team"]
    members = {member["name"]: member for member in team}
    root = job["root"]
    task = job["task"]
    _boundary()
    rules = workspace.read_file(root, "AGENTS.md")
    files = workspace.list_files(root)
    note = ""
    new_project = job["new_project"]
    test_command = job["test_command"]  # 사용자가 적은 명령이 계획의 제안보다 우선한다.

    def validate(data):
        steps = _plan(data, members, root, prompts.max_steps(new_project))
        return steps, _project_info(data) if new_project else {}

    while True:
        _boundary()
        job["state"] = "planning"
        prompt = prompts.build_plan(task, team, files, rules, parent=context,
                                    note=note, new_project=new_project,
                                    previous_plan={"steps": job["steps"], "design": job["design"]} if note else None)
        with _span(job, team[0]["name"], "plan", "계획"):
            job["steps"], info = _request(team[0], prompt, validate)
        job.update(info)
        job["test_command"] = test_command or info.get("test_command", "")
        _record(job, team[0]["name"], f"계획 {len(job['steps'])}단계 작성")
        if not job.get("confirm_plan"):
            break
        note = _wait_for_approval(job, "plan_approval", "계획 확인 대기")
        if note is None:
            _record(job, "사용자", "사용자가 계획을 승인함")
            break
        _record(job, "사용자", "사용자가 계획 수정을 요청함")
    if rules:
        task += "\n\n프로젝트 AGENTS.md\n" + rules.encode("utf-8")[:60_000].decode("utf-8", "ignore")
    for step in job["steps"]:
        _boundary()
        job["state"] = "working"
        _record(job, step["agent"], f"{step['title']} 시작")
        try:
            with _span(job, step["agent"], "work", step["title"]):
                step["summary"] = _apply(job, members[step["agent"]], step, task, None, context)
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
            snapshot = {path: change["after"] for path, change in job["changes"].items()}
            files = [path for path, content in snapshot.items()
                     if last_approved.get(path, job["changes"][path]["before"]) != content]
            job["approval"] = {"files": files, "risky": [path for path in files if is_risky(path)],
                               "round": job["repairs"]}
            _wait_for_approval(job, "approval", "검증 전 승인 대기")
            last_approved = snapshot
            job["approval"] = None
            job["state"] = "testing"
            _record(job, "사용자", "사용자가 검증을 승인함")
            _record(job, "시스템", "검사 시작")
            for path, change in job["changes"].items():
                if workspace.read_file(root, path) != change["after"]:
                    raise ValueError(f"외부 변경 감지 · {path}")
            _boundary()
            with _span(job, "시스템", "test", "검증"):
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
        prompt = prompts.build_review(task, _diff(job["changes"]), output, parent=context, design=job["design"])
        with _span(job, reviewer["name"], "review", "검토"):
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
        with _span(job, worker["name"], "repair", repair_step["title"]):
            summary = _apply(job, worker, repair_step, task, feedback, context)
        _record(job, worker["name"], summary or "수정 완료")


def _run(job, context):
    global _active
    try:
        _execute(job, context)
        state, message = "done", "작업 완료"
    except _Cancelled:
        state, message = "cancelled", "작업 취소"
    except BaseException as exc:
        detail = str(exc).strip()
        state, message = "failed", f"작업 실패 · {detail}" if detail else "작업 실패"
    finally:
        with _lock:
            try:
                if _cancelled.is_set():
                    state, message = "cancelled", "작업 취소"
                job["approval"] = None
                job["state"] = state
                for span in job.get("spans", []):
                    if span["end"] is None:
                        span["end"] = time.time()
                if state == "failed":
                    job["error"] = message
                _record(job, "시스템", message)
            finally:
                _active = None
