# 손글씨 장부 읽기: 구현 계약

장부 사진을 이 컴퓨터의 비전 모델로 읽고, 장부의 잔액으로 검산해 잘못 읽은 칸을 찾는다. 사람이 확인한 뒤 엑셀로 저장한다.

## 담당
- Codex: `src/main/java`, `src/main/resources`(static·sample 제외), `src/test/java`
- Claude: `static`, `sample`, `src/test/js`, `README.md`
- `pom.xml`, `CONTRACT.md`는 합의 없이 바꾸지 않는다.

## 원칙
1. 모델이 읽은 값을 서버가 몰래 고치지 않는다. 제안만 하고 사용자가 적용한다.
2. 읽은 글자는 버리지 않는다. 날짜·금액으로 해석되지 않아도 글자 그대로 칸에 남긴다.
3. 검산할 수 없는 줄을 맞다고 표시하지 않는다.
4. 사진과 장부는 이 컴퓨터에만 저장한다. 사진 내용, 장부 내용, 모델 응답은 로그에 남기지 않는다.

## 줄(Row)
모든 칸은 문자열(없으면 ""). `{date,item,income,expense,balance,memo, doubts:[필드], checked:bool, alternatives:{필드:다른 모델이 읽은 글자}}`.
최대 길이: date·금액 40, item 200, memo 500. NUL 문자는 400. 한 장부는 최대 300줄. 필드 이름은 date,item,income,expense,balance,memo.

해석(저장된 글자는 그대로 두고 계산에만 쓴다):
- 금액: 공백, 쉼표, `원`, `₩`을 허용하는 정수. `-`, `−`, `△`, `▲` 접두와 괄호는 음수. 쉼표는 3자리 묶음이 맞거나 없을 때만. 한 글자 `-`나 빈칸은 "없음". 절댓값 1조 미만. 그 외는 해석 불가.
- 날짜: `YYYY-MM-DD`, `YYYY.MM.DD`, `YYYY/MM/DD`, `YYYY년 M월 D일`, `MM-DD`·`M/D`·`M.D`·`M월 D일`(장부의 `year` 사용). 존재하지 않는 날짜는 해석 불가. 빈칸, `〃`, `"`, `''`는 바로 윗줄 날짜와 같다.

## 검산(LedgerCheck: DB와 스프링에 의존하지 않는 순수 함수)
`앞 잔액 + 수입 − 지출 = 이 줄 잔액`.
- 앞 잔액 = 바로 앞줄에 적힌 잔액. 앞줄에 잔액이 비었으면 앞줄까지 계산한 값. 첫 줄은 `openingBalance`, 없으면 "모름".
- 앞 잔액을 모르면 그 줄은 검산하지 않는다. 그 줄에 적힌 잔액은 다음 줄의 앞 잔액이 된다.
- 앞줄이나 이 줄의 필요한 금액이 해석 불가이면 검산하지 않으며, 해석 가능한 잔액이 다시 나온 다음 줄부터 이어 간다.

줄마다 `issues:[{code,field,message,suggestion}]`(suggestion은 문자열 또는 null)과 `verified`(잔액이 적혀 있고 검산이 맞음)를 계산한다.
- `INVALID_DATE`, `INVALID_AMOUNT`: 해석 불가. 엑셀 저장을 막는다. checked로 숨길 수 없다.
- `BOTH_AMOUNTS`(field income): 수입과 지출이 모두 0이 아님.
- `BALANCE_MISMATCH`: 검산이 틀림.
  - 이 줄과 다음 줄이 모두 틀리고, 이 줄 잔액을 계산값으로 바꾸면 다음 줄도 맞으면: field=balance, suggestion=계산값. 다음 줄에는 별도 문제를 붙이지 않는다.
  - 이 줄만 틀리고, 앞 줄(첫 줄이면 기초 잔액)과 다음 줄의 검산이 모두 맞고, 수입·지출 중 하나만 적혔으면: field=그 칸, suggestion=잔액에서 거꾸로 계산한 값(양수일 때만). 
  - 그 외: field=balance, suggestion=null.
- `DATE_ORDER`(field date): 앞의 해석된 날짜보다 이르다.
- `DOUBT`(각 field): 모델이 읽기 어렵다고 표시한 칸. 같은 칸에 다른 문제가 있으면 생략. 그 줄이 verified이면 금액 칸의 DOUBT는 생략.
- `READERS_DIFFER`(각 field): 두 모델이 다르게 읽은 칸. suggestion=다른 모델이 읽은 글자(빈칸이면 null). 같은 칸에 검산 문제가 있으면 생략하고, DOUBT보다 우선한다. 그 줄이 verified이고 다르게 읽은 금액이 한 칸 이하이면 금액 칸은 생략.
- checked=true면 INVALID_*를 뺀 나머지 문제를 숨긴다.
금액 제안과 message의 금액은 쉼표 3자리 표기. message는 사용자에게 보일 한국어 한 문장으로, 계산식의 숫자를 포함한다.

`summary = {rows, verified, needsReview(문제가 있는 줄 수), blocked(INVALID_*가 있는 줄 수), income, expense, lastBalance(없으면 null)}`. 합계는 해석 가능한 금액만 더한다.

## API
쓰기 요청(POST/PUT/DELETE)은 헤더 `X-Ledger: 1`이 없으면 403. 모든 요청에서 Host가 `127.0.0.1`/`localhost`/`[::1]`(포트 무관)이 아니면 403. CORS는 열지 않는다.
오류: `{"code","message"}`. 400 `INVALID`, 403 `FORBIDDEN`, 404 `NOT_FOUND`, 409 `CONFLICT`, 413 `TOO_LARGE`, 415 `BAD_IMAGE`. 알 수 없는 필드 400. 예상 못 한 오류는 클래스 이름과 스택만 로그에 남기고 500.

- `GET /api/engine` → `{ready, model, message, quick}`(quick=빠른 읽기 모델이 설치됨) 모델 서버의 `/v1/models`에서 모델 이름과 이미지 입력 여부를 2초 제한으로 확인.
- `GET /api/ledgers` → `[{id,title,status,createdAt,summary}]` 최신순. 사진 데이터를 읽지 않는다.
- `POST /api/ledgers` multipart `photo`, `title`(1~80), `year`(2000~2100), `openingBalance`(선택, 금액 글자) → 202 `Ledger`. JPEG/PNG, 12MB·4천만 화소 이하. 전체를 디코드하기 전에 화소 수를 확인하고, 실제로 디코드되는지도 확인한다.
- `POST /api/ledgers/sample` → 201 `Ledger`. `classpath:sample/ledger.jpg`와 `sample/ledger.json`(`{title,year,openingBalance,rows}`)으로 READY 장부를 만든다. 모델은 부르지 않는다.
- `GET /api/ledgers/{id}` → `Ledger`
- `GET /api/ledgers/{id}/photo` → 이미지. `Cache-Control: private, no-store`, nosniff.
- `PUT /api/ledgers/{id}` `{version,title,year,openingBalance,rows}` → `Ledger`. READY일 때만(아니면 409). version이 다르면 409. 전체를 한 트랜잭션으로 교체.
- `POST /api/ledgers/{id}/read` 다시 읽기 → 202. READING이면 409. 기존 줄은 새 결과가 성공했을 때만 교체.
- `POST /api/ledgers/{id}/cancel` READING 취소 → `Ledger`(이전 줄이 있으면 READY, 없으면 FAILED).
- `DELETE /api/ledgers/{id}` → 204. 읽는 중이면 취소하고 지운다.
- `GET /api/ledgers/{id}/export` → xlsx. READY가 아니거나 줄이 없거나 blocked>0이면 409와 이유.

`Ledger = {id,version,title,year,openingBalance,status,error,progress,createdAt,summary,rows:[Row+issues+verified], draft:[Row]}`(draft는 READING 동안의 초안)
status: `READING`(progress=지금까지 읽은 줄 수, 대기 중이면 null), `READY`, `FAILED`(error=한국어 이유와 할 일). 다시 읽기가 실패·취소됐는데 이전 줄이 있으면 `READY`로 돌아가고 error에 이유를 남긴다. 한 줄도 읽지 못한 결과는 실패로 본다.

## 빠른 읽기(초안)와 교차 확인
- `scripts/get-models.sh`가 받은 ONNX 모델 두 개를 서버 안에서 돌린다. 모델이 없거나 실패하면 이 단계만 건너뛴다.
- 제목 줄을 찾으면 그 위치로 칸을 정한다. 제목 줄이 없으면 잔액 검산이 줄의 2/3 이상 맞는 칸 배치가 하나뿐일 때만 표로 만들고, 아니면 초안을 내지 않는다.
- 제목에서 먼 글자, 확신도 0.8 미만인 글자, 빗금을 되살린 날짜, '금액' 한 칸에 부호 없이 적힌 값은 doubts에 넣는다.
- 정밀 읽기 결과가 항상 기준이다. 초안과 줄을 맞춰 다르게 읽은 칸만 alternatives에 남기고 값은 바꾸지 않는다.
- 초안 모델이 날짜의 빗금을 1로 읽은 것(02/03→02103)과, 글자는 같은데 옆 칸으로 밀리거나 붙은 것은 다르게 읽은 것으로 치지 않는다. 수입과 지출이 바뀐 것과 금액이 다른 것은 항상 표시한다.
- 금액을 한 칸에 +/−로 적은 장부는 부호를 떼고 +는 수입, −는 지출 칸에 넣는다(`SignedAmounts`). 옮겨서 검산이 나빠지면 옮기지 않는다.
- 금액을 수입과 지출 칸 사이에서 옮겨야 잔액이 정확히 맞는 줄이 3줄 이상이면 옮기고, 옮긴 줄 수를 error에 알린다(`BalanceColumns`). 금액은 바꾸지 않는다. 장부를 쓴 사람이 잔액을 세 줄 넘게 반대로 계산했다면 잘못 옮길 수 있다.
- 초안에만 있는 줄은 넣지 않고 줄 수를 error에 알린다.
- 정밀 읽기가 실패·취소·중단됐을 때 이전 줄이 없으면 초안을 결과로 쓰고, 이전 줄이 있으면 그 줄을 유지한다.

## 정밀 읽기(OpenAI 호환 모델 서버)
- `LEDGER_MODEL_URL`(기본 `http://127.0.0.1:11442`), `LEDGER_MODEL`(기본 `qwen4:35b-a3b-q4_K_M`). 한 번에 한 장만 읽는 작업 스레드 1개. 전체 제한 10분, 5분 동안 새 글자가 없으면 실패.
- `POST /v1/chat/completions` stream=true, temperature 0, `response_format`에 JSON 스키마, `max_tokens` 11000(서버 문맥 16384에서 사진과 지시문 몫을 뺀 값). `finish_reason`이 length면 실패로 처리하고 일부만 저장하지 않는다.
- 프롬프트와 스키마는 `resources/reader/prompt.txt`, `resources/reader/schema.json`에 둔다(Claude가 측정해 작성). 응답은 `{"rows":[{"c":[날짜,항목,수입,지출,잔액,메모],"d":[읽기 어려운 칸 번호 0~5]}]}`이고 `c`는 문자열 6개다. 응답 검증에 실패하면 FAILED.
- 스트림에서 완성된 줄 수를 세어 progress로 알린다. 취소·삭제하면 HTTP 연결을 끊는다. 취소된 작업의 늦은 결과는 저장하지 않는다(작업마다 번호를 붙여 확인).
- 서버 재시작 시 READING이던 장부는 FAILED("서버가 다시 시작돼…")로 바꾼다. 이전 줄이 있으면 READY.

## 엑셀(Apache POI)
시트 "장부": 날짜(실제 날짜 셀), 항목, 수입, 지출, 잔액(숫자, #,##0), 메모, 확인. 1행 고정, 합계 행은 SUM 수식. 글자는 항상 문자열 셀(수식으로 해석되지 않게). 문제가 남은 줄은 해당 칸을 노란색으로 칠하고 "확인" 열에 message를 적는다. 검산이 맞은 줄은 "검산 맞음", 사용자가 확인한 줄은 "직접 확인". 파일 이름은 title 기반이며 한글과 특수문자를 안전하게 처리한다.

## 실행
H2 파일 DB `./data/ledger`(Flyway, ddl-auto=validate), `127.0.0.1:${PORT:8791}`, multipart 12MB, open-in-view=false. CSP `default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`, Referrer-Policy no-referrer, nosniff. Spring Security는 쓰지 않고 필터 하나로 처리한다.
화면: `/`(목록·올리기), `/ledger.html?id=ID`(검토).
