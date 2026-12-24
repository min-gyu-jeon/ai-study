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

## 2차 확장 (2026-12-24)

이 절이 위 내용과 다르면 이 절을 따른다. 담당 파일은 그대로다. 예외: storage.py와 tests/test_storage.py는 이번에 Codex가 맡는다.
예전 DB에 저장된 작업에는 새 필드가 없다. 읽는 쪽은 항상 `.get()`으로 다룬다.

### 새 작업 필드

```python
"confirm_plan": True,     # 계획을 확인받은 뒤에만 파일을 쓴다
"parent": "",             # 이어서 하는 작업이면 이전 작업 id
"rolled_back": False,     # 되돌린 작업
"gate": "",               # 확인 대기마다 새로 만드는 번호
"spans": [{"agent": "Claude", "kind": "plan", "label": "계획", "start": 0.0, "end": None}]
```

- spans는 실제로 일한 구간이다. kind는 plan | work | repair | review | test | approval.
  agent는 팀원 이름이고 test는 "시스템", approval은 "사용자"다. work의 label은 단계 제목이다.
  진행 중이면 end는 None이다. 실패·취소를 포함해 작업이 끝나면 열린 구간은 모두 닫는다.
  서버 재시작으로 중단된 작업은 storage.init이 열린 구간을 job["updated"] 값으로 닫는다.
- 새 상태 `plan_approval`(계획 확인 대기)을 더한다. 끝 상태가 아니다.

### orchestrator.py

```python
def start(root, task, team, test_command, *, confirm_plan=False, parent="") -> str
    # parent가 있으면 같은 root의 끝난 작업이어야 한다(아니면 ValueError).
    # 이전 요청, 단계 요약, 마지막 검토 의견, 오류, 되돌림 여부를 계획·작업·검토 프롬프트에 데이터로 넣는다(합계 20KB 이하).
def approve(job_id, gate=None) -> None   # plan_approval과 approval 두 상태에서 모두 동작한다.
def revise(job_id, note: str, gate=None) -> None
    # plan_approval에서만 동작한다. 의견(빈 문자열 거부, 4000자 이하)과 이전 계획을 넣어 계획을 다시 받고 다시 확인을 기다린다.
def rollback(job_id) -> None        # 성공하면 rolled_back=True. 이미 되돌린 작업은 ValueError("이미 되돌린 작업입니다.").
def delete(job_id) -> None          # 실행 중이면 ValueError. 끝난 작업의 기록만 지우고 프로젝트 파일은 건드리지 않는다.
def active() -> str                 # 실행 중인 작업 id, 없으면 ""
def patch(job_id) -> str            # `git apply`로 적용되는 unified diff. 새 파일, 삭제, 줄 끝 개행 없음, 빈 파일을 바르게 표현한다.
```

approve와 revise는 화면이 본 job["gate"]를 함께 보낸다. 지금 기다리는 확인과 다르면 거부한다.
오래된 화면의 계획 승인이 검증 명령 승인으로 처리되는 일을 막는다. 서버를 거치는 요청에는 gate가 필수다.

confirm_plan이면 계획 직후 plan_approval에서 기다린다. 그동안 파일을 쓰지 않으며 cancel을 받는다.
검토 프롬프트의 diff가 60KB에서 잘리면 잘렸다는 사실을 검토자에게 알리는 필드(`diff_truncated`)를 넣는다.

### agents.py

```python
def status() -> list[dict]
    # [{"provider": "claude", "installed": True, "logged_in": True, "version": "..."}, {"provider": "codex", ...}]
    # claude --version / claude auth status, codex --version / codex login status 를 safe_env()로 병렬 실행한다(각 15초 제한).
    # 판단할 수 없으면 logged_in은 None. 이메일, 조직 등 계정 정보는 절대 반환하지 않는다. 예외를 던지지 않는다.
```

CLI 실패 메시지에는 원인을 알 수 있게 한다. stderr뿐 아니라 stdout도 사용량 한도·로그인 만료를 판별하는 데 쓰고,
그 밖의 실패는 마지막 의미 있는 한 줄(200자 이하, 이메일과 키 형태 문자열은 가림)을 메시지에 덧붙인다.

### storage.py

```python
def acquire() -> None         # DB와 같은 폴더의 server.lock을 fcntl.flock(LOCK_EX | LOCK_NB)으로 잡고 프로세스가 끝날 때까지 유지한다.
                              # 이미 잡혀 있으면 ValueError("다른 Duet 서버가 이미 실행 중입니다."). server.main이 init보다 먼저 부른다.
def delete_job(job_id) -> None
```

list_jobs 요약에 `rolled_back`, `changed`(before와 after가 다른 파일 수)를 더한다.

### server.py

| action | 입력 | 반환 |
|---|---|---|
| start | 기존 + confirm_plan(bool), parent(str) | job id |
| approve | id, gate | true |
| revise | id, gate, note | true |
| delete | id | true |
| patch | id | diff 문자열 |
| agents | - | agents.status() 결과 |
| startup | - | 기존 + active(실행 중인 작업 id 또는 "") |

### static (ES 모듈, 빌드 도구 없음)

| 파일 | 역할 |
|---|---|
| app.js | 앱 상태, 서버 확인 주기, 버튼 동작 |
| js/api.js | 서버 호출과 연결 오류 표시 |
| js/dom.js | el, 부분 다시 그리기, 알림, 확인 창, 탭 |
| js/format.js | 상태 이름, 시간·길이 표시, 참여자 색 (DOM 없음) |
| js/diff.js | 줄 비교와 접기 묶음 (DOM 없음) |
| js/score.js | 악보 계산(planNotes, DOM 없음)과 그리기 |
| js/job-view.js | 작업 화면 그리기 |

static 폴더에 둔 html, js, css, woff2, txt 파일은 서버를 다시 시작하면 자동으로 제공된다.
화면 계산은 DOM 없는 함수로 두고 `node --test tests/js/*.test.mjs`로 검사한다.

## 3차 확장: 새 프로젝트 만들기 (2026-12-24)

- 새 작업 필드: `new_project`(bool), `design`(모든 단계와 검토에 전달하는 공통 설계), `run_command`(화면에 보여 주기만 하고 Duet은 실행하지 않음).
- `workspace.create_project(location, name) -> str`: 폴더를 만들고 절대 경로를 반환한다. 내용이 있는 폴더는 거부한다.
- `orchestrator.start(..., new_project=False)`: 새 프로젝트면 최대 10단계이고 계획 응답에 `design`, `test_command`, `run_command`를 더 받는다.
  사용자가 적은 검증 명령이 우선하며, 계획이 정한 명령도 실행 전에 승인을 받는다.
- 모든 작업 프롬프트는 이번 작업에서 바뀐 다른 파일을 `reference_files`(60KB 이하, 읽기 전용)로 받는다. 배정 파일과 검토 diff의 한도는 150KB다.
- 서버 동작 `create`: name, location과 start의 입력(root, parent 제외) → job id. `startup`은 기본 위치 `location`을 함께 반환한다.
