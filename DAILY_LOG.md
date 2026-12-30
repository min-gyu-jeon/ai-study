# 날짜별 학습·개발 기록

2026년 11월 11일부터 12월 30일까지 한 일을 한국 시간 기준으로 정리했다. 커밋, 학습 로그, 작업 기록에서 확인한 내용만 적었다. 기록이 없는 날은 뺐고, 회사 업무는 했다는 사실만 표시했다.

## 한눈에 보기

| 기간 | 주제 |
|---|---|
| 11.13~11.24 | 음성 인식, 이미지 잡음 제거, 오토인코더 |
| 11.27~12.07 | 심전도 이상 탐지, ResNet-50 추론 최적화, 주차면 판별 |
| 12.14~12.18 | Mingyu AI Studio |
| 12.23~12.24 | Duet, 추가 수정비 승인 서비스, 손글씨 장부 읽기 앱 |
| 12.28~12.30 | YOLO26 배 탐지 모델, 교각 영상 비교, 손글씨 장부 앱 보완 |

## 11월

### 11.11 (수)
- 회사 업무: 작업 환경 설정

### 11.13 (금)
- 실시간 음성 인식의 자막 생성 흐름과 평가 지표(CER, RTF)를 공부했다.

### 11.16 (월)
- 원격 Ubuntu 개발 환경을 점검하고 Jetson의 기본 개념을 공부했다.

### 11.17 (화)
- 이미지 잡음 제거 실습의 순서를 정하고, 난수 시드를 고정하는 이유를 공부했다.

### 11.18 (수)
- 음성 파형과 샘플링 주파수, 파이썬 기초와 토큰화를 실습했다. ([fa37118](https://github.com/min-gyu-jeon/ai-study/commit/fa37118), [a9175b6](https://github.com/min-gyu-jeon/ai-study/commit/a9175b6))
- 잡음을 섞은 MNIST로 미세 조정했다. 잡음 0.5에서 정확도가 43.02%에서 94.63%로 올랐다. ([1736d84](https://github.com/min-gyu-jeon/ai-study/commit/1736d84))

### 11.19 (목)
- 음성 파형 실습 노트북을 보완했다. ([bc30492](https://github.com/min-gyu-jeon/ai-study/commit/bc30492))

### 11.20 (금)
- 잡음을 줄인 음성을 다시 인식했더니 글자 오류율이 23.5%에서 35.3%로 나빠졌다. 스펙트럼 빼기도 구현했다. ([8988ce6](https://github.com/min-gyu-jeon/ai-study/commit/8988ce6), [dc39935](https://github.com/min-gyu-jeon/ai-study/commit/dc39935))

### 11.23 (월)
- 스펙트럼 빼기의 세기와 화자별 오류율을 비교했다. 세기 1.0에서 글자 오류율은 41.2%로, 처리 전(23.5%)보다 나빴다. ([f57dd9d](https://github.com/min-gyu-jeon/ai-study/commit/f57dd9d))
- 음성을 보내는 간격에 따른 첫 자막 지연을 비교하고 실습 문서를 썼다. ([de9f88c](https://github.com/min-gyu-jeon/ai-study/commit/de9f88c), [1416189](https://github.com/min-gyu-jeon/ai-study/commit/1416189))
- Fashion MNIST 오토인코더를 PyTorch로 구현하고 잡음 제거용 데이터를 준비했다. ([248edd7](https://github.com/min-gyu-jeon/ai-study/commit/248edd7), [657c78a](https://github.com/min-gyu-jeon/ai-study/commit/657c78a))

### 11.24 (화)
- TensorFlow와 PyTorch의 차이를 정리했다. ([17ad774](https://github.com/min-gyu-jeon/ai-study/commit/17ad774))
- 심전도 오토인코더를 만들어 20에폭 학습했다. 코드는 11.27 커밋에 들어 있다.

### 11.25 (수)~11.26 (목)
- 회사 업무

### 11.27 (금)
- 심전도 오토인코더의 복원 오차로 이상 탐지 기준값을 정하고 성능을 평가했다. ([89a3a09](https://github.com/min-gyu-jeon/ai-study/commit/89a3a09), [6ead946](https://github.com/min-gyu-jeon/ai-study/commit/6ead946))
- 이미지 복원 품질(PSNR, SSIM)과 심전도 혼동행렬을 보는 평가 노트북을 따로 만들었다. ([88b9cd7](https://github.com/min-gyu-jeon/ai-study/commit/88b9cd7))

### 11.30 (월)
- ResNet-50 GPU 추론 기준선을 쟀다. 배치 8에서 FP16 AMP를 쓰자 6.793ms에서 3.965ms로 줄었다. ([262107f](https://github.com/min-gyu-jeon/ai-study/commit/262107f))
- 주차 칸이 비었는지 판별하는 작은 CNN을 64×64와 32×32 입력으로 학습했다. 가장 높은 검증 정확도는 각각 97.9%, 99.1%였다. 테스트 결과는 남아 있지 않고, 코드는 아직 올리지 않았다.

## 12월

### 12.01 (화)
- AMP, INT8, 프루닝을 비교했다. 배치 1에서 가장 빨랐던 프루닝 모델은 Imagenette 정확도가 84.51%에서 46.70%로 떨어져 최종 설정에서 뺐다. ([3d606fa](https://github.com/min-gyu-jeon/ai-study/commit/3d606fa))

### 12.02 (수)
- 배치 8에 `torch.compile`을 더해 지연시간을 27.1% 줄이고 보고서를 만들었다. ([3a8ffda](https://github.com/min-gyu-jeon/ai-study/commit/3a8ffda), [190ae48](https://github.com/min-gyu-jeon/ai-study/commit/190ae48))

### 12.03 (목)
- V2 가중치와 FP16 AMP로 최종 설정을 갱신했다. 배치 1은 1.333ms(정확도 86.27%), 배치 8은 2.053ms(86.32%)였다. ([8a7ec71](https://github.com/min-gyu-jeon/ai-study/commit/8a7ec71))

### 12.04 (금)
- INT8 보정에 실제 사진을 쓰자 정확도가 43.49%에서 84.23%로 회복됐다. 웹캠 비교 화면도 만들었다. ([51ea927](https://github.com/min-gyu-jeon/ai-study/commit/51ea927))

### 12.07 (월)
- AI-Hub 생활용품 데이터에서 품목별 학습 후보 수를 확인했다. ([db4d90d](https://github.com/min-gyu-jeon/ai-study/commit/db4d90d))

### 12.08 (화)~12.11 (금)
- 회사 업무

### 12.14 (월)
- 로컬 AI 팀에 일을 맡기는 Mingyu AI Studio 2.0을 만들고 로컬 모델 속도를 비교했다. ([기록](mingyu-ai-studio/2026-12-14.md))

### 12.15 (화)
- Studio 7.0에 자동 작업, 복구, 검증을 넣었다. 테스트 65개가 통과했다. 기존 프로젝트를 확장하는 실험은 자동 수정 두 번 뒤에도 검증에 실패해 보류했다. ([기록](mingyu-ai-studio/2026-12-15.md))

### 12.16 (수)
- Studio에 팀 오피스를 통합하고 작업 인계, 자동 수리, 교차 검토를 추가했다. ([기록](mingyu-ai-studio/2026-12-16.md))

### 12.17 (목)
- 팀 오피스에 연속 대화, 실시간 답변, 장기 기억을 넣고 재시도와 검사를 고쳤다. ([기록](mingyu-ai-studio/2026-12-17.md))
- 손글씨 장부와 영상 수정 장부 앱을 추가하고, 손글씨 장부의 열 배정 오류를 고쳤다. ([f597aee](https://github.com/min-gyu-jeon/ai-study/commit/f597aee))
- 저녁에 작업 멈춤 방지, 재시작 후 복구, 취소와 재시도 충돌을 고쳤다. 테스트 183개가 통과했다. 이 변경은 아직 올리지 않았다.

### 12.18 (금)
- Studio에 에이전트 등록, 단일 작업, 두 모델의 토론, 계획 승인까지 이어지는 협업 모드를 만들었다. 배포할 때 테스트 210개가 통과했다. 이후 새 작업 화면과 연속 대화도 추가했다. 이 변경은 아직 올리지 않았다.
- 회사 업무

### 12.21 (월)~12.22 (화)
- 회사 업무

### 12.23 (수)
- Claude와 Codex가 함께 일하는 로컬 웹앱 Duet를 만들었다. 모의 에이전트를 쓴 테스트 46개가 통과했다. ([881c7b2](https://github.com/min-gyu-jeon/ai-study/commit/881c7b2))

### 12.24 (목)
- Duet에 새 프로젝트 만들기와 계획 확인 단계를 추가했다. ([cae5530](https://github.com/min-gyu-jeon/ai-study/commit/cae5530))
- 추가 수정비를 고객이 링크로 승인하는 서비스 시연판을 만들었다. ([fd29505](https://github.com/min-gyu-jeon/ai-study/commit/fd29505))
- 손글씨 장부 읽기 앱을 새로 만들고 정밀 읽기를 GPU로 옮겼다. 코드를 고칠 때 쓰지 않은 합성 장부 10장을 평균 10.1초에 읽었고, 금액 230칸 중 227칸을 맞혔다. ([9bb37c3](https://github.com/min-gyu-jeon/ai-study/commit/9bb37c3), [cb932c2](https://github.com/min-gyu-jeon/ai-study/commit/cb932c2), [993883d](https://github.com/min-gyu-jeon/ai-study/commit/993883d), [db285d4](https://github.com/min-gyu-jeon/ai-study/commit/db285d4))

### 12.28 (월)
YOLO26으로 배 탐지 모델을 학습했다. RTX A6000에서 512 크기, 50에폭으로 돌렸다. 아래 재현율과 놓친 배의 수는 선종을 무시하고 위치만 본 값이다(신뢰도 0.25, IoU 0.5).

- **나노 모델 네 개를 차례로 학습했다.** 배 사진(`ships`), 항공 사진(`boat-2`), 둘을 합친 데이터(`combined`), 여기에 새 사진 2,176장을 더한 데이터(`combined-extended`) 순서다.
- **같은 테스트 사진 768장에서 `combined-extended`가 가장 좋았다.** 재현율이 `combined` 22.6%에서 55.7%로 올랐다. 그래도 새로 더한 종류의 사진 641장에서는 배 1,705척 중 831척을 놓쳤다. 768장에 든 항공 사진 36장은 모두 학습 사진과 원본 이름이 같아 점수가 실제보다 높을 수 있다.
- **CCTV 위주의 새 데이터로 `boat-model-v1`을 학습했다.** 비슷한 장면이 학습과 테스트에 함께 들어가지 않도록 9,021장을 묶어서 다시 나눴다. CCTV에서는 크게 좋아졌지만 일반 사진에서는 나빠졌다.
- **배치를 8에서 64로 키워 1분쯤 재 보니 처리 속도가 초당 약 67장에서 261장으로 빨라졌다.** 이후 학습에 적용했다.
- 두 데이터를 합쳐 스몰 모델(`boat-merged-s`) 학습을 시작했지만 22에폭 도중 멈췄다.

### 12.29 (화)
- **멈춘 학습을 이어서 끝냈다.** 로그에 오류가 없어 원인을 확정하지 못했지만, 터미널 세션이 닫힌 시각과 겹친다. 세션과 분리해 22에폭부터 다시 돌렸다.
- **`boat-merged-s`는 CCTV 성능을 유지하면서 일반 사진의 약점을 줄였다.** 학습과 검증에 쓰지 않은 같은 사진으로 배 위치만 평가했다.

| 모델 | CCTV 위주 981장 AP50 | 재현율 | 일반 사진 493장 AP50 | 재현율 |
|---|---:|---:|---:|---:|
| `combined-extended` (나노) | 0.633 | 43.8% | 0.589 | 51.0% |
| `boat-model-v1` (나노) | 0.954 | 91.8% | 0.400 | 39.6% |
| `boat-merged-s` (스몰) | 0.950 | 93.8% | **0.609** | 57.8% |
| `boat-merged-ships-s` (스몰, 큰 배 사진 추가) | **0.957** | **95.8%** | 0.605 | **57.9%** |

- **새 데이터 두 개를 Claude와 Codex가 따로 검토했다.** 하나는 18,085장 중 가진 사진과 이름도 내용도 겹치지 않는 사진이 979장뿐이라 쓰지 않기로 했다. 다른 하나는 21,565장 모두 가진 사진과 같은 파일이 없었다. 여기서 큰 배 위주의 묶음 중 비슷한 사진과 라벨이 의심스러운 사진을 거르고 2,000장을 골랐다.
- **일반 사진 493장의 라벨을 Claude가 눈으로 검수했다.** 411장을 확정하고 82장은 사람이 확인하도록 남겼다. 고친 라벨로 411장을 다시 채점하니 `boat-merged-s`의 AP50은 0.687에서 0.717이 됐고, 그때까지 만든 모델 중 가장 높았다.
- 고른 2,000장을 더해 `boat-merged-ships-s`를 `yolo26s.pt`에서 새로 학습했다. **일반 사진은 나아지지 않았고** CCTV만 조금 올랐다. 고친 라벨 411장에서도 AP50이 0.711로 `boat-merged-s`와 비슷했다. 학습은 1회씩만 해서 이 정도 차이로는 우열을 가리기 어렵다.

모델 크기와 데이터를 함께 바꿨기 때문에 어느 쪽 덕분에 좋아졌는지는 구분할 수 없다. CCTV 사진은 대부분 비슷한 구간에서 찍혀 다른 장소에서는 점수가 더 낮을 수 있다.

코드: [train_ships.py](train_ships.py), [compare_ships.py](compare_ships.py), [detect_ships.py](detect_ships.py), [train_boat_model.py](train_boat_model.py), [review_labels.py](review_labels.py), [watch_training.sh](watch_training.sh), [watch_graph.py](watch_graph.py)

데이터와 가중치는 올리지 않았다. `train_boat_model.py`와 `review_labels.py`는 로컬 데이터 폴더 이름을 그대로 쓰므로, 다른 환경에서는 파일 위쪽의 경로를 바꿔야 한다. 411장을 다시 채점한 코드는 저장소에 없다.

#### 손글씨 장부 앱(ledger-reader) 보완
Codex가 서버를, Claude가 화면을 맡고 서로 검토했다.

- **틀렸을 수 있는 금액이 경고 없이 엑셀로 나가던 문제를 고쳤다.** 두 모델이 수입과 지출을 반대로 읽은 줄, 검산하지 못한 줄, 합계로 보이는 줄, 해가 바뀌는 날짜를 표시한다. 모두 17개 문제를 고쳤다.
- 검산하지 못한 줄을 사진과 비교해 확인하는 `✓` 버튼과, 다시 읽기 전 표로 돌아가는 버튼을 추가했다.
- **초안을 만드는 작은 모델을 CPU에서 GPU로 옮겼다.** 옮기기만 하면 한 장에 3.2초였고, 비슷한 폭의 글자 조각을 묶어 읽게 바꾸니 0.33초가 됐다(예시 장부, 모델만 잰 값). GPU를 쓸 수 없으면 CPU로 대신 돌리지 않고 초안을 건너뛴다.
- 테스트 95개(서버 86개, 화면 9개)가 통과했다. 실제 사람이 쓴 장부의 정확도는 아직 재지 않았다.

코드: [ledger-reader](ledger-reader)

### 12.30 (수)
- `vessel-merged-s`를 50에폭까지 학습했다. 46에폭에서 검증 mAP50–95가 72.83%로 가장 높았다. 같은 테스트 사진 3,337장에 입력 크기 640과 960을 적용하니 960에서 배를 50개 더 찾았다.
- 교각 아래를 가정한 이미지 10장을 생성하고 배 11척의 위치를 표시했다. 두 입력 크기 모두 10척의 위치를 맞혔지만 화물선은 조타실만 잡았다.
- FVessel 교량 구간 영상 109장에서 두 모델을 비교했다. `vessel-merged-s`는 정답 두 척을 놓쳤고, 기존 CCTV 모델은 큰 배를 109장, 작은 배를 51장에서 찾았다.
- 장항 1구역 사진과 라벨 17,358쌍을 정리했다. 촬영 중인 배의 갑판이 표시된 장면을 걸러 학습 후보 33장과 검증 후보 37장을 뽑았다. CCTV 모델에 추가 학습하자 같은 교량 영상에서 작은 배를 찾은 화면이 60장으로 늘었다.
- `vessel-merged-s`의 46에폭 가중치에서 장항 사진 33장을 추가해 학습을 진행했다. 18:44 기준 4/12에폭을 마쳤다.
- [실험별 성능표와 데모](boat-study/2026-12-30/README.md) · [학습 코드](train_vessel.py) · [탐지 코드](detect_ships.py) · [실시간 그래프](watch_graph.py)
