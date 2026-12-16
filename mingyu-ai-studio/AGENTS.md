# Mingyu Studio 개발 지침

로컬 모델(Gemma 4 31B, Qwen4 35B-A3B)로 계획, 작성, 검사, 검토를 수행하는 개인용 개발 도구입니다.

## 구조

- `backend/main.py` API, 작업 대기열, 저장과 복원
- `automation/crew.py` 팀 오피스(기본 화면): 칸반 배정, 카드 검사, 자동 수리, 교차 검토, 승인 반영. `backend/office.py` API
- `automation/autopilot.py` 이전 AI 오피스의 순차 파이프라인 (작업 기록에서 사용)
- `automation/routing.py` 모델 배정, 질문 판별, 수정 대상 선택
- `automation/dependencies.py` import 검사와 파일 간 인터페이스 요약
- `automation/checks.py` 격리 검사(bubblewrap), `webpreview.py` 브라우저 검사
- `agents/team.py` 직원 정의와 모델 호출
- `frontend/src` 화면. `TeamOffice.jsx`, `officeScene.js` 팀 오피스 화면과 픽셀 사무실

## 지킬 것

- 사용자가 승인하기 전에는 원본 프로젝트에 쓰지 않습니다.
- 로컬 전용 작업에서 외부 Codex를 호출하지 않습니다.
- 코드로 바로잡을 수 있는 형식 오류 때문에 모델을 다시 호출하지 않습니다.
- 추론 호출에는 토큰 상한을 둡니다. 호출마다 바뀌는 자료는 `volatile`로 분리해 캐시를 유지합니다.
- 테스트를 통과시키려고 검사를 약화하지 않습니다.

## 검증

- `./check.sh` 테스트와 화면 빌드. 실행 중인 화면은 바꾸지 않습니다.
- `.venv/bin/python benchmarks/workflow.py bugfix` 실제 모델로 전체 작업 측정. 임시 폴더만 사용합니다.
- `.venv/bin/python benchmarks/office.py` 팀 오피스 전체 작업 측정(실제 모델, 임시 폴더).
- `./deploy.sh` 검사 후 실행 중인 Studio에 적용합니다.

## 다음 작업

1. `frontend/src/main.jsx`와 `backend/main.py`를 기능별 파일로 나눕니다.
2. `Studio4/6/7.jsx`를 역할에 맞는 이름으로 바꿉니다.
3. 승인, 복원, 보류 후 재수정 화면을 Playwright로 검사합니다.
