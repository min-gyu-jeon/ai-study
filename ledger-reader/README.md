# 손글씨 장부 읽기

손으로 쓴 장부 사진을 이 컴퓨터의 비전 모델로 읽어 엑셀로 옮깁니다. 읽은 뒤 장부에 적힌 잔액으로 한 줄씩 검산해, 잘못 읽었을 가능성이 큰 칸을 찾아 줍니다.

사진을 올리면 작은 손글씨 모델이 몇 초 만에 초안을 보여 주고, 큰 모델이 다시 읽습니다. 두 모델이 다르게 읽은 칸도 표시합니다.

앞서 만든 `handwritten-ledger`(EasyOCR)를 새로 만든 버전입니다.

## 실행

필요한 것: Java 21, Maven, [Ollama](https://ollama.com)와 이미지를 읽는 모델.

```bash
./scripts/get-models.sh   # 처음 한 번, 약 20MB
mvn spring-boot:run
```

빠른 읽기 모델을 받지 않아도 실행되지만 초안과 교차 확인이 빠집니다. Ollama가 없으면 초안만 쓸 수 있습니다.

http://127.0.0.1:8791 을 엽니다. 모델 없이 화면만 보려면 **예시 장부 열기**를 누르세요. 예시에는 검산을 보여 주려고 일부러 틀리게 넣은 칸이 두 개 있습니다.

| 환경 변수 | 기본값 | 뜻 |
|---|---|---|
| `PORT` | `8791` | 접속 포트 |
| `LEDGER_MODELS` | `./models` | 빠른 읽기 모델 폴더 |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama 주소 |
| `LEDGER_MODEL` | `qwen4:35b-a3b-64k` | 이미지를 읽을 수 있는 모델 |

사진과 장부는 `data/`에만 저장됩니다. `OLLAMA_URL`을 다른 컴퓨터로 바꾸면 사진이 그 컴퓨터로 전송됩니다.

## 쓰는 모델

| 역할 | 모델 | 라이선스 |
|---|---|---|
| 글자 찾기 | [PaddlePaddle/PP-OCRv5_mobile_det_onnx](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx) | Apache-2.0 |
| 빠른 읽기 | [Rebeccaaaaaaaa/korean-handwriting-rec](https://huggingface.co/Rebeccaaaaaaaa/korean-handwriting-rec) | Apache-2.0 |
| 정밀 읽기 | Ollama의 비전 모델 | 모델별로 확인 |

빠른 읽기 모델은 AI Hub 손글씨 데이터로 학습됐습니다. AI Hub 데이터에는 별도 이용 조건이 있으니 상업용으로 쓰기 전에 확인하세요.

## 검산

`앞 잔액 + 수입 − 지출 = 이 줄 잔액`이 맞는지 봅니다. 틀리면 앞뒤 줄을 함께 보고 어느 칸이 틀렸는지 추정해 고칠 값을 제안합니다. 값을 자동으로 바꾸지는 않습니다.

다음은 검산으로 찾을 수 없습니다.

- 날짜, 항목, 메모를 잘못 읽은 경우(두 모델이 다르게 읽으면 따로 표시하지만, 똑같이 틀리면 찾지 못함)
- 잔액을 적지 않는 장부
- 장부를 쓴 사람이 처음부터 잘못 계산한 경우(잘못 읽은 것과 구분하지 못함)

## 측정 결과 (2026-12-24)

손글씨 글꼴로 만든 장부 이미지로 쟀습니다. **실제 사람이 쓴 장부로는 아직 재지 않았으므로 실제 정확도로 보면 안 됩니다.**

| 이미지 | 이전 버전(EasyOCR) | 이 버전의 모델(Qwen4 35B) |
|---|---|---|
| 8줄, 기울기와 흐림 | 25/40칸, 약 22초 | 40/40칸, 131초 |
| 12줄, 표 선·그림자·섞인 글씨체·빈 날짜 | 열을 나누지 못해 실패 | 71/72칸, 232초 |

8줄 이미지는 지금의 지시문을 다듬기 전에 쟀습니다. 모델은 GPU가 아닌 CPU에서 돌았습니다.

### 두 모델을 함께 쓴 결과

실제 사람이 전자펜으로 날려 쓴 글씨([jbaudanza/korean-handwriting-strokes](https://huggingface.co/datasets/jbaudanza/korean-handwriting-strokes), CC BY-SA 4.0)를 항목 칸에 넣은 10줄 장부로 한 번 쟀습니다. 날짜와 금액은 손글씨 글꼴이라 **날려 쓴 숫자의 정확도는 알 수 없습니다.**

- 초안은 5초 안에 나왔고, 두 모델 모두 금액 20칸을 전부 맞혔습니다.
- 정밀 읽기는 항목 10개 중 4개를 잘못 읽었습니다. 3개는 두 모델의 결과가 달라 표시됐고, 1개는 두 모델이 똑같이 틀려 표시되지 않았습니다.

## 테스트

`WordReaderTest`는 빠른 읽기 모델을 받아 둔 경우에만 돕니다.

```bash
mvn test
node --test src/test/js/*.mjs
```

서버와 화면이 지키는 규칙은 [CONTRACT.md](CONTRACT.md)에 있습니다. 읽기 지시문은 `src/main/resources/reader/prompt.txt`에서 고칩니다.
