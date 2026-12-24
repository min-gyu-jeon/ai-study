# 추가 수정비 승인 서비스: 구현 계약

제작사가 수정 요청을 기록하고, 무료 횟수를 넘은 요청은 고객이 로그인 없이 링크를 열어 직접 승인한다.

## 담당
- Codex: `src/main/java`, `src/main/resources`(static 제외), `src/test`
- Claude: `src/main/resources/static`, `README.md`, `compose.yaml`
- `pom.xml`, `CONTRACT.md`는 합의 없이 바꾸지 않는다.

## 규칙
1. 금액은 원 단위 정수. `fee`는 1~100,000,000, `freeCount`는 0~100. 프로젝트의 조건은 만든 뒤 바꾸지 않는다.
2. `seq`는 프로젝트 안에서 1부터 증가하며 취소해도 재사용하지 않는다.
3. 무료 횟수를 쓰는 요청 = 상태가 FREE이고 `excluded=false`인 요청. 새 요청 시점에 그 개수가 `freeCount`보다 작으면 무료다. 무료 요청을 취소하면 그 횟수는 돌아온다.
4. 금액과 무료 여부는 등록할 때 확정하고, 이후 다른 요청이 취소되어도 다시 계산하지 않는다.
5. `excluded=true`는 제작사 실수 등으로 횟수에서 뺀 요청이다. 항상 0원.
6. 상태: `FREE`(0원), `PENDING`(고객 승인 전), `APPROVED`, `DECLINED`, `CANCELLED`.
   PENDING만 승인·거절될 수 있다. FREE와 PENDING만 취소할 수 있다. APPROVED/DECLINED는 바꿀 수 없다.
7. 승인 링크는 PENDING에만 만든다. 토큰은 SecureRandom 32바이트 base64url, DB에는 SHA-256 해시만 저장, 14일 유효. 새로 만들면 이전 링크는 무효.
8. 승인·거절은 한 번만 반영한다. 동시에 눌러도 하나만 성공한다(행 잠금). 등록 시 seq와 무료 여부 계산도 프로젝트 행 잠금 안에서 한다.
9. 고객 화면이 본 금액(`amount`)을 함께 보내고 서버 금액과 다르면 409.
10. 토큰, 비밀번호는 로그에 남기지 않는다. 시각은 UTC Instant(ISO-8601), `requestedOn`은 Asia/Seoul 날짜.

## API (JSON)
오류는 모두 `{"code":"...","message":"사용자에게 보일 한국어 문장"}`.
400 `INVALID`, 401 `LOGIN_REQUIRED`, 403 `FORBIDDEN`, 404 `NOT_FOUND`/`LINK_NOT_FOUND`, 409 `CONFLICT`, 410 `LINK_EXPIRED`.
알 수 없는 JSON 필드와 형식 오류도 400. 예상 못 한 오류는 내부 내용을 노출하지 않는다.

제작사(세션 로그인 필요, CSRF 적용: 쿠키 `XSRF-TOKEN` → 헤더 `X-XSRF-TOKEN`):
- `GET /api/session` 공개. `{"authenticated":bool}`. 이 응답에서 XSRF-TOKEN 쿠키를 반드시 발급한다.
- `POST /api/login` `{"password"}` → 204, 틀리면 401 `BAD_PASSWORD`. 로그인 시 세션 ID 교체. CSRF 적용.
- `POST /api/logout` → 204
- `GET /api/projects` → `ProjectSummary[]` 최신순
- `POST /api/projects` `{"studio","name","client","freeCount","fee","vatIncluded"}` → 201 `Project`. 문자열은 앞뒤 공백 제거 후 1~80자.
- `GET /api/projects/{id}` → `Project`
- `POST /api/projects/{id}/revisions` `{"description","excluded"}` → 201 `Project`. description은 제거 후 1~1000자.
- `POST /api/projects/{id}/revisions/{seq}/link` → `{"token","expiresAt"}`. 응답 `Cache-Control: no-store`.
- `POST /api/projects/{id}/revisions/{seq}/cancel` → `Project`

고객(로그인 없음, CSRF 제외. 토큰은 URL이 아니라 헤더 `X-Approval-Token`으로만 받는다):
- `GET /api/public/approval` → `Approval`. 첫 조회 시 `viewedAt` 기록(로그인된 제작사 세션의 조회는 기록하지 않음). no-store.
- `POST /api/public/approval/decision` `{"decision":"APPROVE"|"DECLINE","name","note","amount"}` → `Approval`.
  name 1~40자, note 0~300자. 이미 결정됐으면 409 `ALREADY_DECIDED`.
  결정 뒤에도 만료 전까지 같은 링크로 결과를 볼 수 있다. 취소된 요청의 링크는 404.

모양:
- `ProjectSummary` = `{id, studio, name, client, freeCount, freeUsed, fee, vatIncluded, createdAt, totals}`
- `Project` = ProjectSummary + `{revisions: Revision[]}` (seq 오름차순)
- `totals` = `{pending, approved}` : PENDING 합계와 APPROVED 합계. `freeUsed`는 무료 횟수를 실제로 쓴 유효 요청 수(최대 freeCount).
- `Revision` = `{seq, description, excluded, amount, status, requestedOn, linkCreatedAt, linkExpiresAt, viewedAt, decidedAt, decidedBy, note}` (없으면 null)
- `Approval` = `{studio, project, client, freeCount, vatIncluded, seq, description, amount, status, requestedOn, expiresAt, decidedAt, decidedBy, note, history}`
  - `history` = 이 요청보다 앞선, 취소·거절되지 않은 요청 `[{seq, description, excluded, amount, status, requestedOn}]`
  - id, 다른 프로젝트, 다른 요청의 승인자 이름·메모·링크 정보는 절대 담지 않는다.

## 화면 경로
`/`(index.html 제작사), `/login.html`, `/approve.html#토큰`(고객), `/settlement.html?project=ID`(인쇄용 정산서).
정적 파일은 공개, 데이터만 보호한다. 정적 파일 외 정의하지 않은 경로는 거부한다.

## 실행 설정
- 기본: H2 파일 DB `./data/demo`(PostgreSQL 호환 모드), `server.address=127.0.0.1`, `server.port=${PORT:8790}`.
- 프로필 `postgres`: `DB_URL`, `DB_USER`, `DB_PASSWORD` 환경 변수. 같은 Flyway 마이그레이션이 H2와 PostgreSQL 15에서 모두 동작해야 한다. JPA는 `ddl-auto=validate`.
- 제작사 비밀번호: `MAKER_PASSWORD`. 없으면 서버는 시작하지 않고 설정 방법을 알리는 문장을 낸다. 평문을 보관하지 않고 BCrypt로 비교한다.
- `app.demo-data=true`(환경 변수 `DEMO_DATA`, 기본 false)이고 DB가 비었을 때만 예시 프로젝트 1개를 넣는다. 클라이언트 이름에 "(예시)" 표시.
- 보안 헤더: CSP `default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`, Referrer-Policy no-referrer, 세션 쿠키 HttpOnly·SameSite=Lax. `COOKIE_SECURE=true`면 Secure.
- H2 콘솔, actuator는 넣지 않는다.
