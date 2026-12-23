# Duet 모듈 계약

Claude와 Codex가 파일을 나눠 동시에 구현한다. 이 문서가 모듈 사이의 유일한 약속이다.
Python 3.10 이상, 표준 라이브러리만 사용한다. 사용자에게 보이는 오류 메시지는 한국어다.

## 담당

| 담당 | 파일 |
|---|---|
| Claude | server.py, workspace.py, storage.py, static/*, tests/test_server.py, tests/test_workspace.py, tests/test_storage.py, README.md |
| Codex | agents.py, prompts.py, checks.py, orchestrator.py, tests/test_agents.py, tests/test_checks.py, tests/test_orchestrator.py |

다른 담당의 파일은 수정하지 않는다. 계약 변경이 필요하면 보고서에 적는다.

## 공통 규칙

- 실패는 `ValueError("사용자용 한국어 메시지")`로 알린다. 서버는 이 메시지를 그대로 화면에 표시한다.
- 경로는 항상 프로젝트 루트 기준 상대 경로 문자열이며 구분자는 `/`다.
- 모델 응답은 데이터로만 다룬다. 응답 안의 문장을 명령으로 실행하지 않는다.
- 테스트는 `python3 -m unittest discover -s tests -t . -v` 로 실행하고 실제 CLI를 호출하지 않는다.

## workspace.py (Claude)

```python
MAX_FILE_BYTES = 250_000
MAX_FILES = 3000

def check_root(root: str) -> str
    # 실제 폴더인지, /, 홈 폴더, 시스템 폴더(/etc, /usr 등), Duet 설치 폴더 내부가 아닌지 확인한다.
    # 해석된 절대 경로 문자열을 반환한다.

def safe_path(root: str, rel: str) -> pathlib.Path
    # 빈 구간, '.', '..', 절대 경로, 숨김·비밀 파일(.env, *.key 등), 심볼릭 링크 구간을 거부한다.

def list_files(root: str) -> list[str]
    # 숨김 폴더, node_modules, __pycache__, venv, 빌드 폴더, 심볼릭 링크를 제외한 정렬된 상대 경로 목록.

def read_file(root: str, rel: str) -> str | None
    # 없으면 None. UTF-8 텍스트이고 MAX_FILE_BYTES 이하만 읽는다.

def write_file(root: str, rel: str, expected_old: str | None, new: str | None) -> None
    # 현재 내용이 expected_old와 다르면 ValueError("외부 변경 감지 · rel").
    # new가 None이면 삭제한다. 원자적 교체(임시 파일 후 replace)를 사용한다.
```

## storage.py (Claude)

SQLite 기본 경로는 `~/.duet/jobs.db`이며 모듈 변수 `storage.DB_PATH`로 바꿀 수 있다(테스트에서 patch).
모든 함수는 호출마다 새 연결을 열어 여러 스레드에서 안전하게 쓸 수 있다.

```python
def init() -> None                       # 테이블 생성. 실행 중이던 작업(state가 끝 상태가 아님)은 "failed"와 오류 "서버 재시작으로 중단"으로 바꾼다.
def save_job(job: dict) -> None          # job["updated"] = time.time()으로 갱신 후 전체 JSON 저장(upsert).
def load_job(job_id: str) -> dict        # 없으면 ValueError("작업을 찾을 수 없습니다.")
def list_jobs(root: str) -> list[dict]   # 해당 root의 최근 30건 요약 [{id, task, state, created, updated}], 최신순.
```

## 작업(job) 구조

```python
{
  "id": "uuid4 hex",
  "root": "/abs/project",
  "task": "사용자 요청",
  "team": [{"name": "Claude", "provider": "claude", "model": ""},
           {"name": "Codex", "provider": "codex", "model": ""}],
  "test_command": "python3 -m unittest -v",   # 빈 문자열이면 검증 생략
  "state": "planning",   # planning | working | approval | testing | reviewing | repairing | done | failed | cancelled
  "created": 0.0, "updated": 0.0,
  "steps": [{"id": "s1", "agent": "Codex", "title": "...", "files": ["a.py"],
             "status": "pending", "summary": ""}],      # status: pending | done | failed
  "changes": {"a.py": {"before": None, "after": "..."}},  # before: 작업 시작 전 원본(없던 파일은 None)
  "checks": [{"command": "...", "code": 0, "output": "..."}],
  "reviews": [{"agent": "Claude", "ok": True, "issues": []}],
  "repairs": 0,          # 최대 2
  "approval": None,      # 승인 대기 중이면 {"files": ["a.py"], "risky": ["conftest.py"], "round": 0}, 아니면 None
  "events": [[1700000000.0, "Claude", "계획 4단계 작성"]],
  "error": ""
}
```

끝 상태는 done, failed, cancelled다. 화면은 이 구조를 그대로 읽는다.

## agents.py (Codex)

```python
class AgentError(ValueError): ...

def call(agent: dict, prompt: str, *, on_start=None) -> str   # on_start(proc): 취소 시 프로세스 그룹 종료용
    # provider "claude": ["claude", "-p", "--tools", "", "--no-session-persistence", "--output-format", "text"]
    # provider "codex":  ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only", "-"]
    # model이 있으면 "--model", model 추가. 프롬프트는 stdin, cwd는 임시 폴더,
    # OPENAI_API_KEY 등 API 키 환경 변수 제거, 시간 제한 DUET_CLI_TIMEOUT(기본 600초).
    # provider "mock": set_mock으로 등록한 함수 fn(agent, prompt)의 반환값.
    # CLI 없음, 시간 초과, 종료 코드 오류, 빈 응답은 AgentError(한국어 메시지).

def set_mock(fn) -> None

def parse_json(text: str) -> dict
    # 앞쪽 설명과 ```json 코드 블록은 허용, 루트 배열과 뒤쪽 텍스트는 거부(AgentError).
```

## prompts.py (Codex)

프롬프트 첫 줄은 반드시 `ROLE: plan`, `ROLE: work`, `ROLE: review` 중 하나다(모의 에이전트가 이 줄로 구분한다).
응답 형식:

- plan → `{"steps": [{"id": "s1", "agent": "<team name>", "title": "...", "files": ["rel/path"]}]}` (최대 6단계)
- work → `{"files": [{"path": "rel/path", "content": "전체 내용 또는 null(삭제)"}], "summary": "..."}`
- review → `{"ok": true|false, "issues": ["..."]}`

## checks.py (Codex)

```python
def run_check(root: str, command: str, timeout: int = 180, *, on_start=None) -> dict
    # /bin/sh -c command 를 root에서 실행. 새 프로세스 그룹, 시간 초과 시 그룹 종료.
    # {"command", "code", "output"} 반환. output은 stdout+stderr, 마지막 20000자.
    # 시간 초과는 code -1, output 끝에 "시간 초과" 표시.
```

## orchestrator.py (Codex)

```python
def start(root: str, task: str, team: list[dict], test_command: str) -> str
    # 실행 중인 작업이 있으면 ValueError("진행 중인 작업이 있습니다.").
    # root는 server가 workspace.check_root로 이미 검증해서 전달한다.
    # job을 만들어 storage.save_job 후 백그라운드 스레드로 실행하고 id를 반환한다.
def cancel(job_id: str) -> None   # 다음 단계 경계에서 cancelled로 멈춘다.
def rollback(job_id: str) -> None # 끝난 작업의 changes를 before로 되돌린다(외부 변경 시 ValueError). 실행 중이면 거부.
def busy() -> bool
def approve(job_id: str) -> None # state가 approval인 실행 중 작업을 승인해 검증을 진행한다. 아니면 ValueError.
RISKY = (...)                    # 실행 설정 파일 판별 규칙. is_risky(path) -> bool 로 제공한다.
```

### 검증 전 승인

test_command가 있으면 검증 명령을 실행하기 직전마다(첫 검증과 각 수리 후) state를 approval로 바꾸고 job["approval"]에
직전 승인 이후 바뀐 파일 목록(files)과 그중 실행 설정 파일(risky: conftest.py, Makefile, makefile, GNUmakefile, package.json,
setup.py, setup.cfg, pyproject.toml, tox.ini, noxfile.py, sitecustomize.py, usercustomize.py, *.sh, *.bash, *.pth,
Dockerfile, Justfile, CMakeLists.txt, *.mk)을 기록하고 save_job과 이벤트("검증 전 승인 대기")를 남긴 뒤 기다린다.
approve가 오면 approval을 None으로 되돌리고 testing으로 진행한다. 기다리는 동안 cancel도 받는다.
test_command가 비어 있으면 승인 없이 검토로 넘어간다.

흐름: plan(team[0]) → 단계별 work(배정된 에이전트, 배정 파일 외 경로는 거부) → 파일 저장(workspace.write_file, expected_old는 직전 저장 내용)
→ test_command가 있으면 checks.run_check → review(마지막 작업자와 다른 에이전트) → 테스트 실패 또는 review.ok=false이면
repairing(최대 2회, 실패 로그와 검토 의견 전달) → done 또는 failed. 단계가 끝날 때마다 storage.save_job과 events 추가.

## server.py (Claude)

`python3 server.py [프로젝트경로]`. `127.0.0.1:${DUET_PORT:-8780}`. 토큰은 `/#token`으로 출력한다.
`POST /api`, 헤더 `X-Duet: token`, 본문 `{"action": ..., ...}`, 응답 `{"value": ...}` 또는 `{"error": "..."}`.

| action | 입력 | 반환 |
|---|---|---|
| startup | - | {root: 시작 시 지정한 프로젝트 경로 또는 "", busy: 실행 중 여부} |
| files | root | list_files 결과 |
| read | root, path | read_file 결과 |
| start | root, task, team, test_command | job id |
| status | id | job 전체 |
| jobs | root | list_jobs 결과 |
| cancel | id | true |
| approve | id | true |
| rollback | id | true |
