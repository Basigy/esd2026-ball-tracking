# 테니스공 YOLO 전용 학습 예비 시험

## 학습 전 계획

2026-11-29 21:26 +0900 기록함. 학생이 YOLO 활용을 제안하고 테니스공과 Pi 카메라로 영상을 직접 촬영해 제공함. 추가 학습과 형상관리를 요청함.

- 영상 해상도는 1280 × 720임. 읽힌 프레임 수는 293임. 원시 H.264의 프레임 간격과 파일명에 포함된 날짜는 촬영 시각의 근거로 사용하지 않음.
- [라벨 CSV](tennis-pilot-labels.csv)의 상자는 색상 영역으로 초안을 만들고 Codex가 개별 프레임에서 공의 위치를 확인·보정함. 0부터 시작하는 프레임 번호와 영상 전체의 너비·높이에 정규화한 상자 좌표를 기록함.
- 첫 파일의 구간을 시간 순서에 따라 구분하고 학습 26장(공 24장, 빈 장면 2장), 검증 5장, 보류 시험 15장을 사용함. 보류 시험에는 공이 있는 프레임이 있음. 같은 촬영 환경의 예비 시험임. 시연 장소의 별도 성능 평가는 독립 촬영본에서 수행함.
- 기존 YOLO26n.pt에서 단일 클래스 tennis_ball을 추가 학습함. 320 입력, CPU, 최대 18 epoch, 초기 10개 레이어 동결을 적용함. 작은 데이터에서 실행 경로를 검증하기 위해 Codex가 선택한 값임.
- 완료 기준은 학습을 마쳐 사용할 수 있는 체크포인트를 확보하고, 보류 프레임에서 같은 320 입력·0.25 점수 기준으로 기본 모델과 학습 모델을 비교하는 것임. 상자 IoU 0.50 이상을 검출 성공으로 셈.

원본 영상 SHA-256 `ef474b9866396b3fc2abfa296965ddd4a7f60447d41d7b45bb91d7a180021809`. 시작 가중치 SHA-256 `9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef`.

## 실행 결과

2026-11-29 21:29 +0900 기록함. Ultralytics 8.4.216과 PyTorch 2.15.0으로 Mac CPU에서 18 epoch 종료를 확인함. 학습 프로그램이 기록한 소요 시간은 0.016시간(약 58초)임. 검증 5장 기준의 best.pt와 last.pt를 로컬에 보관함. best.pt의 단일 클래스가 tennis_ball인 것을 추론 실행으로 확인함.

| 평가 입력 | 지표 | 기본 YOLO26n | 테니스공 추가 학습 |
|---|---|---:|---:|
| 같은 영상의 보류 프레임 | 공 검출 성공 | 14/15 | 15/15 |
| 같은 영상의 보류 프레임 | 검출한 상자의 평균 IoU | 0.872 | 0.834 |
| 별도 공개 사진 | 공 검출 성공 | 2/3 | 1/3 |
| 별도 공개 사진 | 공 없는 이미지의 오검출 | 0/2 | 2/2 |

- 공개 사진은 기존 [사진 기준 목록](../../tests/fixtures/tennis-screening.json)의 check 항목 5장임. 사진의 기존 중심·지름 주석을 정규화한 정사각형 상자로 변환해 같은 IoU 기준으로 비교함. 시연 장소 자체의 평가는 아직 수행 전임.
- 같은 영상에서 얻은 추가 검출 1장은 한 촬영의 결과임. 다른 사진에서 새 모델의 누락과 오검출이 함께 늘었으므로 현재 기본 모델을 유지하고, 여러 배경의 실물 데이터로 다음 학습을 평가함.
- NCNN 기본 모델은 전체 원본의 293프레임 중 237프레임에 후보를 내놨음. 이 수치는 정답 대조 전 후보 수임. 표의 두 모델은 모두 PyTorch 체크포인트를 같은 입력과 점수 기준으로 비교함.
- 원본과 라벨 이미지, 학습 가중치는 로컬에 보관함. 체크포인트 경로는 `.local/train-runs/tennis-clip-pilot/weights/best.pt`임. SHA-256 `4c492178fe9a9ad8c9592519fbe41cf49c26597af3fe473bd7a0c03e8f1dce7a`. Pi 실행 성능은 실측 전임.
- [실행 수치 JSON](tennis-yolo-pilot-metrics.json)에 대상 수와 판정 항목을 남김. 실행별 CSV와 학습 로그는 로컬 학습 폴더에 보관함.

## 재현

저장소 루트에서 실행함. 첫 명령의 VIDEO는 원본 영상 경로임. 새로 실행할 때 이전 모델과 데이터셋이 있는 폴더는 보존하고 새 이름을 사용함.

```bash
.venv-ncnn/bin/python tools/prepare_tennis_dataset.py "$VIDEO" \
  logs/experiments/tennis-pilot-labels.csv .local/datasets/tennis-v1

YOLO_CONFIG_DIR="$PWD/.local/ultralytics" MPLCONFIGDIR="$PWD/.local/matplotlib" \
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  .venv-yolo/bin/yolo detect train cfg=configs/tennis-train-v1.yaml \
  project="$PWD/.local/train-runs" name=tennis-clip-pilot \
  epochs=18 freeze=10 patience=0 plots=False

YOLO_CONFIG_DIR="$PWD/.local/ultralytics" OMP_NUM_THREADS=4 \
  .venv-yolo/bin/python tools/compare_tennis_checkpoints.py \
  .local/datasets/tennis-v1 .local/models/yolo26n.pt \
  .local/train-runs/tennis-clip-pilot/weights/best.pt \
  .local/train-runs/tennis-clip-pilot/heldout
```

기존 테스트 8개를 통과함. 데이터 생성 프로그램의 출력으로 실제 학습을 실행하고 평가 프로그램으로 두 체크포인트를 읽었음.
