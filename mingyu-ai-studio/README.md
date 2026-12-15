# Mingyu Studio 2.0

Codex CLI와 이 PC의 Ollama를 함께 사용하는 개인용 로컬 베타입니다. 기존 multi-agent 웹 서버와 별도로 실행합니다.

## 시작

로그인된 Codex CLI, Python 3.12, Node 22, npm, 사용자 systemd와 Ollama가 설치된 환경에서 이 디렉터리를 기준으로 실행합니다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
./start.sh
```

[AI 오피스](http://localhost:3001)에서 직원별 모델을 확인합니다. 모델은 브라우저별로 지정합니다. 기본값은 agents/team.py의 STAFF에 있습니다. Ollama 주소는 127.0.0.1:11434입니다.

* 총괄 민규는 Codex로 고정합니다. Codex가 요청을 분류하고 간단한 질문에 직접 답합니다. 위임 시 로컬 담당자의 응답을 받아 Codex가 최종 검토합니다. 질문은 Codex를 1~2회 사용합니다. CLI 로그인 상태는 네트워크와 사용 한도를 보장하지 않습니다. 실패하면 로컬 단독 적용 없이 중단합니다.
* 질문, 선택한 프로젝트의 코드 발췌, 직원 응답과 검사 결과를 Codex로 보냅니다. 민감한 자료는 사용하지 마세요. 디자인은 텍스트 제안을 생성합니다.
* 상단 해와 달 버튼으로 화면 테마를 바꿉니다. 설정에서 시스템 설정, 라이트, 다크 중 하나를 고를 수 있습니다.
* 수정안은 프로젝트를 선택한 뒤 파일명과 바꿀 동작을 구체적으로 작성합니다. 기획자, 개발자, 검토자가 순서대로 처리합니다. 자동 저장은 해당 요청에만 유효하며 검토자와 총괄이 모두 승인해야 저장 가능합니다. 원문 대조나 Python 구문 검사에 실패하면 한 번 재작성합니다. 이전 버전에서 검토 대기 중이던 변경은 다시 요청하세요.
* 작업 기록에서 파일 차이를 확인하고 저장하거나 되돌릴 수 있습니다. 원본이 변경되면 덮어쓰기를 거부합니다. Python 파일은 구문만 검사합니다. 모델 검토는 실제 실행 테스트를 대체하지 않습니다.
* 프로젝트는 상위 폴더 아래에서 검색합니다. 관련 텍스트 조각을 최대 3개, 각각 최대 3,800자 읽습니다. 8만 자 초과 파일, 숨김 경로, 노트북 등은 자동 수정 대상에서 제외합니다. 기밀 자료가 있는 프로젝트는 사용하지 마세요.
* 대화는 독립된 요청이며 기록과 백업은 database/에 보관합니다. 두 서비스가 동일한 소스 파일을 동시에 편집하지 않도록 주의하세요.

## 운영

프론트엔드를 수정하면 frontend에서 npm run build 후 새로고침합니다. 백엔드는 실행 중인 작업이 없을 때 재시작합니다.

```sh
.venv/bin/python -m unittest discover -s tests -v
systemctl --user restart mingyu-studio-api.service
systemctl --user stop mingyu-studio-ui.service mingyu-studio-api.service
```

임시 사용자 서비스이므로 재부팅 후 ./start.sh로 다시 시작합니다. 화면은 3001, API는 8000에서 루프백으로만 수신합니다. 사용자 인증과 실행 격리가 없어 인터넷에 공개하거나 여러 사용자가 공유하기에 적합하지 않습니다.

## Qwen4 전용 GPU 서버

하루, 소라, 준, 루미는 기본적으로 Qwen4 35B-A3B Q4_K_M을 공유합니다. 테오는 기존 Ollama의 DeepSeek R1 32B, 민규는 Codex를 사용합니다. 이 구성의 직원 모델 설정은 브라우저별로 별도 저장합니다. 예전 설정으로 자동 전환되지 않습니다.

이 PC에서 Docker Compose와 NVIDIA Container Toolkit이 필요합니다. compose.yaml은 기존 Docker 볼륨 mingyu-q4-speed-data(모델)와 mingyu-speed-compat(CUDA 12.8 호환 라이브러리)를 읽기 전용으로 연결합니다. 호환 라이브러리는 컨테이너 안에서만 사용합니다. 다른 PC로 옮기려면 두 볼륨도 준비해야 합니다.

서버는 llama.cpp의 텍스트 API를 사용합니다. 16,384토큰 문맥, 동시 요청 한 개로 동작하며 GPU 메모리를 상시 점유합니다. 11442번 포트는 이 PC에서만 접근합니다. Ollama는 11434번을 그대로 사용합니다. 서버 중지 시에도 모델은 남습니다. 전용 서버가 꺼져 있으면 해당 직원의 작업이 중지됩니다.

```sh
docker compose up -d qwen4
curl -fsS http://127.0.0.1:11442/health
docker compose logs --tail 20 qwen4
docker compose stop qwen4
```

./start.sh는 Qwen4 서버도 함께 시작합니다. 첫 로딩 중에는 상태가 503일 수 있습니다. 설정에서 연결 다시 확인을 누르세요. Docker가 시작되면 수동 중지하지 않은 Qwen4 서버가 자동 재시작됩니다.

[12월 14일 개발 기록과 모델 속도 비교](2026-12-14.md)
