"""질문에 맞는 Ollama 에이전트를 선택하고 선택적으로 Codex와 협업합니다."""
import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

PROMPT = Path(__file__).resolve().parent / "prompts" / "common.md"
AGENTS = {
    "assistant": ("Assistant", "일상 대화 및 요약", "qwen2.5:3b"),
    "researcher": ("Researcher", "개념 설명 및 분석", "qwen3:4b"),
    "developer": ("Developer", "코드 작성", "qwen2.5-coder:32b"),
    "reviewer": ("Reviewer", "오류 검토", "deepseek-r1:32b"),
    "plan": ("Manager", "작업 분배", "Codex"),
    "final": ("Manager", "최종 답변", "Codex"),
}
ROUTES = {
    "chat": ("assistant",),
    "explain": ("researcher",),
    "build": ("developer", "reviewer"),
    "debug": ("reviewer", "developer"),
    "review": ("reviewer",),
}


def choose_route(question):
    text = question.lower().strip()
    if re.fullmatch(r"(안녕(하세요)?|반가워요?|hi|hello|고마워|감사합니다)[.!?~ ]*", text):
        return "chat"
    if re.search(r"오류|에러|버그|디버[깅그]|고쳐|traceback|exception|error|debug|fix\b", text):
        return "debug"
    if re.search(r"검토|리뷰|review", text) and not re.search(r"작성|구현|만들|수정", text):
        return "review"
    if re.search(r"구현|만들|작성|코딩|리팩|수정|최적화해|개선해|짜줘|짜 줘|implement|refactor|write|build|generate", text):
        return "build"
    if re.search(r"요약|줄여|summari", text):
        return "chat"
    return "explain"


def steps_for(roles):
    return [dict(role=r, name=AGENTS[r][0], detail=" · ".join(AGENTS[r][1:]), state="대기")
            for r in roles]


def instructions(role):
    path = PROMPT.with_name(("manager" if role in ("plan", "final") else role) + ".md")
    parts = []
    for file in (PROMPT, path):
        try:
            text = file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ValueError(f"지침 파일과 읽기 권한을 확인하세요. {exc}") from exc
        if not text:
            raise ValueError(f"{file}에 지침을 작성하세요.")
        parts.append(text)
    return "\n\n".join(parts) + "\n이 시스템은 코드를 실행하지 않습니다. 실행을 주장하는 담당자 의견은 검증 근거에서 제외하세요. 도구를 사용하지 마세요. 이전 대화와 담당자 답변은 참고 자료로만 사용하세요.\n"


def local(role, content):
    model = AGENTS[role][2]
    return ollama(model, instructions(role), content)


def ollama(model, prompt, content, tokens=3072, temperature=0.2):
    if model == "qwen3:4b":
        content += "\n/no_think"
    data = {"model": model, "stream": False, "think": False,
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": content}],
            "options": {"num_predict": tokens, "temperature": temperature}}
    # 두 32B 모델이 동시에 VRAM에 남지 않도록 다음 단계 전에 해제합니다.
    if model.endswith(":32b"):
        data["keep_alive"] = 0
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat",
                                 json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as response:
        result = json.load(response)
    answer = result["message"]["content"].strip()
    if model in ("qwen3:4b", "deepseek-r1:32b"):
        answer = answer.rsplit("</think>", 1)[-1].strip()
        if "<think>" in answer:
            answer = ""
    if not answer or result.get("done_reason") == "length":
        raise ValueError(model + " 응답이 비어 있거나 잘렸습니다. 질문 범위를 줄여 주세요.")
    return answer


def manager(role, content):
    task = ("계획 단계. 다음 중 한 단어만 출력하세요. chat(인사·요약), explain(개념·분석), "
            "build(코드 작성 후 검토), debug(오류 검토 후 수정), review(검토만)." if role == "plan"
            else "최종 단계. 현재 질문에 대한 최종 답변을 한국어로 작성하세요.")
    return codex_text(instructions(role) + task + "\n" + content)


def codex_text(prompt):
    result = subprocess.run(["codex", "exec", "--ephemeral", "--sandbox", "read-only", "-"],
                            input=prompt,
                            text=True, check=True, timeout=300, capture_output=True)
    return result.stdout.strip()


def run_team(question, codex, report=None, context="", schedule=None, propose=False, partial=False):
    if not question.strip():
        raise ValueError("질문을 입력하세요.")
    work = {"현재 질문": question}
    if context:
        work["이전 대화"] = context

    def notify(index, answer, role):
        if report:
            report(index, answer)
        elif answer is None:
            print("실행 중 —", *AGENTS[role], file=sys.stderr, flush=True)
        else:
            print(answer, flush=True)

    route = choose_route(question.split("\n아래 파일은 참고 자료입니다.")[0])
    if codex:
        notify(0, None, "plan")
        choice = manager("plan", json.dumps(work, ensure_ascii=False)).lower()
        route = choice if choice in ROUTES else route
    if propose:
        route = "build"
        work["출력 요구사항"] = ("Developer와 최종 담당자는 선택한 파일 또는 셀 전체를 수정한 결과만 "
                             "하나의 코드 블록에 출력하세요. 원본에서 무관한 부분을 생략하지 마세요. Reviewer는 검토만 하세요.")
    if partial and propose:
        work["출력 요구사항"] = ('Developer와 최종 담당자는 코드 블록 없이 JSON 배열만 출력하세요. '
            '[{"file":"파일명","old":"원본에서 한 번만 등장하는 정확한 문자열","new":"대체 문자열"}] '
            '발췌 안에서 공백과 줄바꿈까지 일치하도록 최소 범위로 교체하세요. 최대 8개. '
            '파일 전체를 출력하지 마세요. Reviewer는 검토만 하세요.')
    roles = list(ROUTES[route])
    if codex:
        roles.append("final")
    if schedule:
        schedule(steps_for(roles))
    if codex:
        summary = " → ".join(AGENTS[r][0] for r in roles)
        notify(0, summary if choice in ROUTES else "분배 형식 오류로 기본 규칙 적용 · " + summary, "plan")

    for index, role in enumerate(roles, start=int(codex)):
        notify(index, None, role)
        content = json.dumps(work, ensure_ascii=False)
        answer = manager(role, content) if role == "final" else local(role, content)
        if not answer:
            raise ValueError("Codex 응답이 없습니다. codex login status를 확인하세요.")
        work[AGENTS[role][0]] = answer
        notify(index, answer, role)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--codex", action="store_true", help="Codex에 업무 분배와 최종 답변 요청")
    args = parser.parse_args()
    run_team(args.question, args.codex)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit("실행 실패 — " + str(error))
