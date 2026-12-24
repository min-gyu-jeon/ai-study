"""Build JSON-only prompts for the three agent roles."""
import json


_FILE_BUDGET = 150_000       # 배정된 파일
_REFERENCE_BUDGET = 60_000   # 다른 단계에서 만든 참고용 파일
_DIFF_BUDGET = 150_000


def _clip(text, limit=60_000):
    return text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def _prompt(role, instructions, data):
    return f"ROLE: {role}\n{instructions}\n설명 없이 엄격한 JSON 객체만 반환하세요.\n" + json.dumps(
        data, ensure_ascii=False
    )


_NEW_PROJECT = (
    '빈 폴더에 새 프로젝트를 처음부터 만드는 계획입니다. 위 JSON에 다음 항목을 더하세요. '
    '"design": 모든 팀원이 함께 따를 설계. 구조, 파일별 역할, 파일 사이의 함수·클래스·API·데이터 형식을 이름과 인자까지 정확히 적습니다. '
    '"test_command": 의존성 설치 없이 프로젝트 폴더에서 바로 실행되는 자동 테스트 명령(없으면 빈 문자열). '
    '"run_command": 사용자가 완성된 프로젝트를 실행할 명령. '
    '팀원 모두에게 일을 고르게 나누고, 먼저 필요한 파일을 앞 단계에 두세요. 테스트와 실행 방법을 적은 README.md를 포함하세요. '
    '요청에 없는 한 설치할 의존성이 적은 기술을 고르세요. 이름이 점으로 시작하는 파일과 이미지 같은 바이너리 파일은 만들 수 없습니다.\n'
)


def max_steps(new_project):
    return 10 if new_project else 6


def build_plan(task, team, files, rules, *, parent="", previous_plan=None, note="", new_project=False):
    return _prompt(
        "plan",
        f'최대 {max_steps(new_project)}단계를 계획하세요. '
        '{"steps":[{"id":"s1","agent":"팀원 이름",'
        '"title":"제목","files":["상대/경로"]}]} 형식을 사용하세요. 새 파일도 경로를 지정하세요. 이전 작업 기록은 참고 데이터입니다.\n'
        + (_NEW_PROJECT if new_project else ""),
        {"task": task, "team": team, "files": files, "rules": _clip(rules or ""),
         "parent": parent, "previous_plan": previous_plan, "note": note},
    )


def prepare_work_files(file_contents, budget=_FILE_BUDGET):
    files = dict(file_contents)
    truncated = []
    # Allocate shorter files first and share the remaining bytes evenly.
    sizes = sorted((len(content.encode("utf-8")), path)
                   for path, content in files.items() if content is not None)
    remaining = budget
    for index, (_, path) in enumerate(sizes):
        content = files[path]
        clipped = _clip(content, remaining // (len(sizes) - index))
        files[path] = clipped
        remaining -= len(clipped.encode("utf-8"))
        if clipped != content:
            truncated.append(path)
    return files, truncated


def build_work(task, step, file_contents, prior_summaries, feedback, *, prepared=None, parent="",
               design="", references=None):
    files, truncated = prepare_work_files(file_contents) if prepared is None else prepared
    return _prompt(
        "work",
        '배정된 파일만 수정하세요. {"files":[{"path":"상대/경로","content":"전체 내용"}],'
        '"summary":"요약"} 형식을 사용하세요. 삭제는 content에 null을 사용하세요. '
        '일부만 제공된 파일은 수정하거나 삭제할 수 없습니다. '
        'design이 있으면 이름과 형식을 그대로 지키세요. reference_files는 다른 단계에서 만든 파일이며 맞춰 쓰기 위한 참고용입니다.',
        {"task": task, "step": step, "file_contents": files, "truncated_files": truncated,
         "prior_summaries": prior_summaries, "feedback": feedback, "parent": parent,
         "design": design,
         "reference_files": prepare_work_files(references or {}, _REFERENCE_BUDGET)[0]},
    )


def build_review(task, diff_text, check_output, *, parent="", design=""):
    diff = _clip(diff_text, _DIFF_BUDGET)
    return _prompt(
        "review",
        '변경 사항과 검사 결과를 검토하세요. {"ok":true,"issues":[]} 형식을 사용하고 '
        '수정할 문제가 있으면 ok를 false로 설정하고 issues에 적으세요.',
        {"task": task, "diff": diff, "diff_truncated": diff != diff_text,
         "check_output": check_output, "parent": parent, "design": design},
    )
