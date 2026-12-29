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
  - 이 줄과 다음 줄이 모두 틀리고, 이 줄 잔액을 계산값으로 바꾸면 다음 줄도 맞으면: field=balance, suggestion=계산값. 다음 줄에는 별도 문제를 붙이지 않는다. 단, 이 줄이 checked이면 다음 줄의 문제를 그대로 표시한다.
  - 이 줄만 틀리고, 앞 줄(첫 줄이면 기초 잔액)과 다음 줄의 검산이 모두 맞고, 수입·지출 중 하나만 적혔으면: field=그 칸, suggestion=잔액에서 거꾸로 계산한 값(양수일 때만). 
  - 그 외: field=balance, suggestion=null.
- `DATE_ORDER`(field date): 앞의 해석된 날짜보다 이르다.
- `YEAR_CHANGED`(field date): 연도 없는 날짜는 기준 연도로 해석한다. 기준 연도는 장부의 `year`에서 시작하고, 연도를 적은 날짜가 나오면 그 연도로 바뀐다(장부의 `year`와 1년 넘게 차이 나면 잘못 읽었을 수 있으므로 바꾸지 않는다). 연도 없는 날짜가 앞의 해석된 날짜(11·12월)보다 이른 1·2월이고, 장부에서 처음 해석된 날짜의 달이 이 줄의 달보다 늦으면 기준 연도를 1 올린다. 연도를 적은 날짜가 다시 나오기 전에는 한 번만 올린다. 올린 줄의 연도가 장부의 `year`와 다르면 이 문제를 붙이고 message에 해석한 연도를 적는다. 이 줄에는 DATE_ORDER를 붙이지 않는다.
- `MISSING_DATE`(field date): 내용이 있는 줄인데 날짜가 비었고 앞에 이어받을 날짜가 없다. 저장을 막지 않는다. 앞에 해석된 날짜가 한 번도 없을 때 장부에서 첫 번째 줄에만 붙인다.
- `TOTAL_ROW`(field item): 날짜나 항목이 띄어쓰기를 빼고 `합계|총계|소계|누계|계`인 줄. checked가 아니면 거래로 보지 않는다. 검산의 앞 잔액에 영향을 주지 않고, 합계(income, expense)와 날짜 흐름에서도 빠지며, 이 줄에는 다른 문제를 붙이지 않는다. 엑셀 저장을 막는다(blocked). 사용자가 지우거나, 거래가 맞다고 확인(checked)하면 보통 줄로 다룬다.
- `DOUBT`(각 field): 모델이 읽기 어렵다고 표시한 칸. 같은 칸에 다른 문제가 있으면 생략. 그 줄이 verified이면 금액 칸의 DOUBT는 생략.
- `READERS_DIFFER`(각 field): 두 모델이 다르게 읽은 칸. suggestion=다른 모델이 읽은 글자(빈칸이면 null). 같은 칸에 검산 문제가 있으면 생략하고, DOUBT보다 우선한다. 그 줄이 verified이면 금액 칸은 생략한다. 단, 다르게 읽은 금액 칸이 둘 이상이고 그중 다른 모델이 글자를 읽은 칸이 하나라도 있으면 두 모델의 계산이 모두 맞을 수 있으므로 표시한다.
- checked=true면 INVALID_*를 뺀 나머지 문제를 숨긴다. 문제가 없는 unverified 줄도 사용자가 checked로 확인할 수 있다.
금액 제안과 message의 금액은 쉼표 3자리 표기. message는 사용자에게 보일 한국어 한 문장으로, 계산식의 숫자를 포함한다.

`summary = {rows, verified, needsReview(문제가 있는 줄 수), blocked(INVALID_*나 TOTAL_ROW가 있는 줄 수), unverified, income, expense, lastBalance(없으면 null)}`. 합계는 해석 가능한 금액만 더한다. unverified는 금액이 하나라도 적혀 있는데 verified도 checked도 아니고 문제도 없는 줄 수다. 이런 줄은 틀렸다는 근거도 맞다는 근거도 없으므로 화면과 엑셀에서 맞은 줄과 구분한다.

## API
쓰기 요청(POST/PUT/DELETE)은 헤더 `X-Ledger: 1`이 없으면 403. 모든 요청에서 Host가 `127.0.0.1`/`localhost`/`[::1]`(포트 무관)이 아니면 403. CORS는 열지 않는다.
오류: `{"code","message"}`. 400 `INVALID`, 403 `FORBIDDEN`, 404 `NOT_FOUND`, 409 `CONFLICT`, 413 `TOO_LARGE`, 415 `BAD_IMAGE`. 알 수 없는 필드 400. 예상 못 한 오류는 클래스 이름과 스택만 로그에 남기고 500.

- `GET /api/engine` → `{ready, model, message, quick}`(quick=빠른 읽기를 쓸 수 있음) 모델 서버의 `/v1/models`에서 모델 이름과 이미지 입력 여부를 2초 제한으로 확인.
- `GET /api/ledgers` → `[{id,title,status,createdAt,summary}]` 최신순. 사진 데이터를 읽지 않는다.
- `POST /api/ledgers` multipart `photo`, `title`(1~80), `year`(2000~2100), `openingBalance`(선택, 금액 글자) → 202 `Ledger`. JPEG/PNG, 12MB·4천만 화소 이하. 전체를 디코드하기 전에 화소 수를 확인하고, 실제로 디코드되는지도 확인한다.
- `POST /api/ledgers/sample` → 201 `Ledger`. `classpath:sample/ledger.jpg`와 `sample/ledger.json`(`{title,year,openingBalance,rows}`)으로 READY 장부를 만든다. 모델은 부르지 않는다.
- `GET /api/ledgers/{id}` → `Ledger`
- `GET /api/ledgers/{id}/photo` → 이미지. `Cache-Control: private, no-store`, nosniff.
- `PUT /api/ledgers/{id}` `{version,title,year,openingBalance,rows}` → `Ledger`. READY일 때만(아니면 409). version이 다르면 409. 전체를 한 트랜잭션으로 교체.
- `POST /api/ledgers/{id}/read` 다시 읽기 → 202. READING이면 409. 기존 줄은 새 결과가 성공했을 때만 교체하고, 교체하기 전 줄(고친 내용 포함)을 하나 보관한다. 이전 줄이 없었으면 보관하지 않는다.
- `POST /api/ledgers/{id}/cancel` READING 취소 → `Ledger`(이전 줄이 있으면 READY, 없으면 FAILED).
- `POST /api/ledgers/{id}/restore` `{version}` → `Ledger`. 지금 줄과 다시 읽기 전 줄을 맞바꾼다(다시 부르면 되돌아온다). error는 비운다. READY가 아니거나 version이 다르거나 보관한 줄이 없으면 409.
- `DELETE /api/ledgers/{id}/notice?version=N` → `Ledger`. 사용자가 안내를 확인했다. error를 비운다. READY가 아니거나 version이 다르면 409.
- `DELETE /api/ledgers/{id}` → 204. 읽는 중이면 취소하고 지운다.
- `GET /api/ledgers/{id}/export?version=N` → xlsx. version은 필수(없으면 400)이고 다르면 409. READY가 아니거나 줄이 없거나 blocked>0이면 409와 이유.

`Ledger = {id,version,title,year,openingBalance,status,error,progress,createdAt,summary,restorable(보관한 이전 줄이 있음), rows:[Row+issues+verified+unverified], draft:[Row]}`(draft는 READING 동안의 초안)
status: `READING`(progress=지금까지 읽은 줄 수, 대기 중이면 null), `READY`, `FAILED`(error=한국어 이유와 할 일). 다시 읽기가 실패·취소됐는데 이전 줄이 있으면 `READY`로 돌아가고 error에 이유를 남긴다. 모든 칸이 빈 줄은 버리고, 남은 줄이 없으면 실패로 본다. READY의 error는 안내이며, 줄을 고쳐 저장해도 사용자가 확인할 때까지 남는다.

## 빠른 읽기(초안)와 교차 확인
- `scripts/get-models.sh`가 받은 ONNX 모델 두 개를 서버 안에서 돌린다. GPU(CUDA 12)에서만 돌고 CPU로 대신 돌리지 않는다. 서버를 켤 때 미리 GPU에 올린다. 모델이 없거나 GPU를 쓸 수 없거나 실패하면 이 단계만 건너뛴다. GPU를 쓸 수 없었으면 `/api/engine`의 quick은 false다.
- 제목 줄을 찾으면 그 위치로 칸을 정한다. 제목 줄이 없으면 잔액 검산이 줄의 2/3 이상 맞는 칸 배치가 하나뿐일 때만 표로 만들고, 아니면 초안을 내지 않는다.
- 제목에서 먼 글자, 확신도 0.8 미만인 글자, 빗금을 되살린 날짜, '금액' 한 칸에 부호 없이 적힌 값은 doubts에 넣는다.
- 정밀 읽기 결과가 항상 기준이다. 초안과 줄을 맞춰 다르게 읽은 칸만 alternatives에 남기고 값은 바꾸지 않는다.
- 초안 모델이 날짜의 빗금을 1로 읽은 것(02/03→02103)과, 글자는 같은데 옆 칸으로 밀리거나 붙은 것은 다르게 읽은 것으로 치지 않는다. 수입과 지출이 바뀐 것과 금액이 다른 것은 항상 표시한다.
- 금액을 한 칸에 +/−로 적은 장부는 부호를 떼고 +는 수입, −는 지출 칸에 넣는다(`SignedAmounts`). 검산에는 장부의 기초 잔액도 쓴다. 옮겨서 검산이 나빠지면 옮기지 않는다. 옮겨도 검산이 좋아지지 않을 때는(근거가 +뿐일 때) 적힌 수입·지출에 모두 부호가 있어야 전부 옮긴다. 부호 없는 금액이 섞여 있으면 +만 수입으로 옮기고, −는 환불일 수 있어 그대로 두고 그 칸을 doubts에 넣는다.
- 금액을 수입과 지출 칸 사이에서 옮겨야 잔액이 정확히 맞는 줄이 3줄 이상이면 옮기고, 옮긴 줄 수를 error에 알린다(`BalanceColumns`). 금액은 바꾸지 않는다. 장부를 쓴 사람이 잔액을 세 줄 넘게 반대로 계산했다면 잘못 옮길 수 있다.
- 초안에만 있는 줄은 넣지 않고 줄 수를 error에 알린다. 두 칸 이상 적혔거나, 한 칸이라도 해석되는 금액이면 센다.
- 정밀 읽기가 실패·취소·중단됐을 때 이전 줄이 없으면 초안을 결과로 쓰고, 이전 줄이 있으면 그 줄을 유지한다.

## 정밀 읽기(OpenAI 호환 모델 서버)
- `LEDGER_MODEL_URL`(기본 `http://127.0.0.1:11442`), `LEDGER_MODEL`(기본 `qwen4:35b-a3b-q4_K_M`). 한 번에 한 장만 읽는 작업 스레드 1개. 전체 제한 10분, 5분 동안 새 글자가 없으면 실패.
- `POST /v1/chat/completions` stream=true, temperature 0, `response_format`에 JSON 스키마, `max_tokens` 11000(서버 문맥 16384에서 사진과 지시문 몫을 뺀 값). `finish_reason`이 length면 실패로 처리하고 일부만 저장하지 않는다.
- 프롬프트와 스키마는 `resources/reader/prompt.txt`, `resources/reader/schema.json`에 둔다(Claude가 측정해 작성). 응답은 `{"rows":[{"c":[날짜,항목,수입,지출,잔액,메모],"d":[읽기 어려운 칸 번호 0~5]}]}`이고 `c`는 문자열 6개다. 응답 검증에 실패하면 FAILED.
- 스트림에서 완성된 줄 수를 세어 progress로 알린다. 취소·삭제하면 HTTP 연결을 끊는다. 취소된 작업의 늦은 결과는 저장하지 않는다(작업마다 번호를 붙여 확인).
- 서버 재시작 시 READING이던 장부는 FAILED("서버가 다시 시작돼…")로 바꾼다. 이전 줄이 있으면 READY.

## 엑셀(Apache POI)
시트 "장부": 날짜(실제 날짜 셀), 항목, 수입, 지출, 잔액(숫자, #,##0), 메모, 확인. 1행 고정, 합계 행은 SUM 수식. 글자는 항상 문자열 셀(수식으로 해석되지 않게). 문제가 남은 줄은 해당 칸을 노란색으로 칠하고 "확인" 열에 message를 적는다. 검산이 맞은 줄은 "검산 맞음", 사용자가 확인한 줄은 "직접 확인", unverified인 줄은 "검산 못 함". 확인하지 않은 안내(error)가 있으면 합계 행의 확인 열에 적는다. 파일 이름은 title 기반이며 한글과 특수문자를 안전하게 처리한다.

## 실행
H2 파일 DB `./data/ledger`(Flyway, ddl-auto=validate), `127.0.0.1:${PORT:8791}`, multipart 12MB, open-in-view=false. CSP `default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`, Referrer-Policy no-referrer, nosniff. Spring Security는 쓰지 않고 필터 하나로 처리한다.
화면: `/`(목록·올리기), `/ledger.html?id=ID`(검토).
