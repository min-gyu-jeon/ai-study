"""Build JSON-only prompts for the three agent roles."""
import json


_FILE_BUDGET = 60_000


def _clip(text, limit=_FILE_BUDGET):
    return text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def _prompt(role, instructions, data):
    return f"ROLE: {role}\n{instructions}\n설명 없이 엄격한 JSON 객체만 반환하세요.\n" + json.dumps(
        data, ensure_ascii=False
    )


def build_plan(task, team, files, rules):
    return _prompt(
        "plan",
        '최대 6단계를 계획하세요. {"steps":[{"id":"s1","agent":"팀원 이름",'
        '"title":"제목","files":["상대/경로"]}]} 형식을 사용하세요. 새 파일도 경로를 지정하세요.',
        {"task": task, "team": team, "files": files, "rules": _clip(rules or "")},
    )


def prepare_work_files(file_contents):
    files = dict(file_contents)
    truncated = []
    # Allocate shorter files first and share the remaining bytes evenly.
    sizes = sorted((len(content.encode("utf-8")), path)
                   for path, content in files.items() if content is not None)
    remaining = _FILE_BUDGET
    for index, (_, path) in enumerate(sizes):
        content = files[path]
        clipped = _clip(content, remaining // (len(sizes) - index))
        files[path] = clipped
        remaining -= len(clipped.encode("utf-8"))
        if clipped != content:
            truncated.append(path)
    return files, truncated


def build_work(task, step, file_contents, prior_summaries, feedback, *, prepared=None):
    files, truncated = prepare_work_files(file_contents) if prepared is None else prepared
    return _prompt(
        "work",
        '배정된 파일만 수정하세요. {"files":[{"path":"상대/경로","content":"전체 내용"}],'
        '"summary":"요약"} 형식을 사용하세요. 삭제는 content에 null을 사용하세요. '
        '일부만 제공된 파일은 수정하거나 삭제할 수 없습니다.',
        {"task": task, "step": step, "file_contents": files, "truncated_files": truncated,
         "prior_summaries": prior_summaries, "feedback": feedback},
    )


def build_review(task, diff_text, check_output):
    return _prompt(
        "review",
        '변경 사항과 검사 결과를 검토하세요. {"ok":true,"issues":[]} 형식을 사용하고 '
        '수정할 문제가 있으면 ok를 false로 설정하고 issues에 적으세요.',
        {"task": task, "diff": _clip(diff_text), "check_output": check_output},
    )
