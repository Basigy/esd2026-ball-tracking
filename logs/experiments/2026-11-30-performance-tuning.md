# Pi 검출 품질과 처리 속도 개선 기준

2026-11-30 10:57 +0900 기록. 학생이 시연의 성능을 올릴 구체적인 설정과 검증 순서를 요청함. 학생이 수집한 근접 물체 비교 영상은 전달받는 대로 별도로 분석함.

## 이미 비교한 설정

같은 YOLO26n 가중치를 FP32 NCNN 256·288로 변환하고 기존 320 모델과 대조함. Mac에서 학생 촬영의 이동 영상 293장, 공 없는 영상 218장을 각 크기로 한 번씩 처리함. 스레드 2, 후보 수집 점수 0.10으로 실행한 결과를 점수별로 다시 집계함. 실제 공을 검출한 것으로 세는 기준은 상자 중심이 기존 라벨의 공 영역 안에 있는 경우임. [원래 영상과 라벨 기준](2026-11-29-tennis-demo-validation.md#영상-판정) · [검토 라벨](tennis-demo-review-labels.csv) · [전체 비교 수치와 해시](tennis-performance-baselines.json)

| 입력 · 점수 | 이동 공 | 정지 공 | 완전 가림 중 검출 | 공 없는 영상의 오검출 | 맥에서 이동 영상 평균 처리 |
|---|---:|---:|---:|---:|---:|
| 320 · 0.25 | 15/17 | 18/18 | 0/8 | 0/218 | 9.38 ms |
| 320 · 0.20 | 15/17 | 18/18 | 0/8 | 1/218 | 같은 실행 |
| 320 · 0.15 | 15/17 | 18/18 | 0/8 | 2/218 | 같은 실행 |
| 288 · 0.25 | 14/17 | 18/18 | 0/8 | 0/218 | 7.99 ms |
| 256 · 0.25 | 13/17 | 18/18 | 0/8 | 0/218 | 6.63 ms |

0.25에서 320이 이동 공을 가장 많이 검출하고 빈 영상의 오검출이 없었음. 이 설정으로 Pi에서 속도를 비교함. 위 시간은 Mac CPU에서 비디오를 처리할 때 측정한 검출 함수 평균임. 실제 Pi 실시간 기준은 **2.80fps**였음. [Pi 영상 재시험](2026-11-30-pi3-camera-preview.md#수정본의-실물-재시험)

## 1. Pi의 검출 속도를 높이는 시험

Pi의 같은 영상 90프레임으로 스레드 2·3·4를 각 한 번 비교함. 같은 프로필과 입력을 쓰고 스레드 수만 바꿈. `mean_yolo_ms`와 `yolo_detected_frames`를 같은 표에 적음. 검출 출력 수가 달라지면 CSV의 개별 프레임과 점수를 대조함.

```bash
cd ~/esd-pi3-check
pi_bench="logs/raw/thread-check-$(date +%Y%m%d-%H%M%S)"
for n in 2 3 4; do
  .venv-ncnn/bin/python -m src.sensing.compare_detectors \
    --profile configs/pi3-first.json --video inputs/tennis-demo-motion.h264 \
    --frames 90 --threads "$n" --out "$pi_bench/$n" || break
  grep -E '"(threads|frames|yolo_detected_frames|mean_yolo_ms)"' "$pi_bench/$n/summary.json"
done
```

### Pi 녹화 영상의 스레드 실측

2026-11-30 20:30 +0900 기록. 학생이 실물 Pi에서 세 후보를 각각 한 번 실행하고 요약을 전달함. `inputs/tennis-demo-motion.h264`의 첫 90프레임과 NCNN 320, 점수 0.25를 사용함. 결과 위치는 `logs/raw/thread-check-20261130-033742/` 아래 각 스레드 번호 폴더임.

| 스레드 | 처리 프레임 | 검출 출력 프레임 | 평균 YOLO 처리 시간 |
|---|---:|---:|---:|
| 2 | 90 | 24 | 320.0125 ms |
| 3 | 90 | 24 | 292.2241 ms |
| 4 | 90 | 24 | 229.1010 ms |

4개는 2개보다 평균 90.91 ms, 28.41% 짧았음. 세 실행의 전체 검출 출력 수가 같았음. 이번 비교 수치는 YOLO 처리 구간이며 카메라 실시간 처리율은 따로 측정함. 개별 프레임의 검출 일치는 CSV 대조 항목임.

### 4스레드 실시간 시험

가장 빠른 후보인 4개를 실시간 카메라에서 먼저 확인함. 전후 비교는 같은 구도·같은 시작 조건에서 2개와 4개를 각각 세 번 적용함. 이전 시험 묶음에서도 실행할 수 있게 기준 프로필에서 시험용 파일을 생성함. [노트북 화면 실행 방법](../../docs/vision-runbook.md#노트북에서-원본과-yolo-함께-보기)

```bash
cd ~/esd-pi3-check &&
pi_trial_profile=$(mktemp /tmp/esd-pi3-t4.XXXXXX) &&
sed 's/"threads": 2/"threads": 4/' configs/pi3-first.json > "$pi_trial_profile" &&
pi_live_out="logs/raw/$(date +%Y%m%d-%H%M%S)-csi-320-t4" &&
.venv-ncnn/bin/python -m src.sensing.stream_observe \
  --csi --frames 900 --profile "$pi_trial_profile" \
  --out "$pi_live_out" --preview-port 8765 &&
grep -E '"(status|threads|received|processed|detected|elapsed_s)"' "$pi_live_out/summary.json"
```

**프로젝트 채택 기준 제안** — 실시간 검출 처리율 중앙값을 기존 2.80fps에서 **3.3fps 이상**으로 높이고, 공이 다시 나타나는 장면의 누락이나 공 없는 구간의 오검출이 늘지 않을 때 채택함. 수신율은 카메라 상태를 비교하는 항목으로 함께 기록함. 로그의 `processed / elapsed_s`가 검출 처리율임.

### 실시간 카메라 결과

2026-11-30 20:43 +0900 기록. 학생이 Pi에서 4스레드로 실시간 시험을 한 번 완료함. 카메라 로그의 앱 입력은 320 × 240 RGB888이었음. 두 실행 모두 미리보기 포트를 켜고 900장을 받았음.

| 설정 | 실행 시간 | 수신 | 처리 | 검출 출력 | YOLO 처리율 |
|---|---:|---:|---:|---:|---:|
| 기존 2스레드 | 31.4468s | 900 | 88 | 42 | 2.80fps |
| 4스레드 | 31.8639s | 900 | 93 | 66 | 2.92fps |

4스레드 실행 경로는 `logs/raw/20261130-035217-csi-320-t4`임. 807장이 버퍼에서 교체됨. 이번 실행은 기존 실시간 기준 대비 4.30% 증가했고, 제안 목표는 3.3fps임. 두 실행의 공이 보인 구간을 맞추는 작업은 남았음. 저장된 `stream.csv`에서 `processing_ms` 평균과 처리 종료부터 다음 처리 시작까지의 간격을 대조하면 검출 함수와 그 밖의 처리 시간이 어느 정도인지 확인할 수 있음. [2스레드 기준 실행](2026-11-30-pi3-camera-preview.md#수정본의-실물-재시험) · [측정 코드](../../src/sensing/stream_observe.py)

## 2. 가까운 물체 때문에 놓치는 장면 확인

1. 학생이 찍은 녹화와 CSV를 같은 번호로 맞춰, **공만**, **가까운 물체와 함께 있으나 공이 온전히 보이는 구간**, **부분 가림**, **물체만 있는 구간**을 표시함. 좌측 원본의 공 윤곽과 우측 검출 결과를 함께 확인함.
2. 공 윤곽이 흐려지면, 같은 거리와 조명에서 현재 초점 설정과 공이 있는 거리에 맞춘 고정 초점을 비교함. 초점 고정은 해당 카메라가 지원하는 상태에서 시험함. 시연 위치의 거리와 실제 화면의 선명도를 기록함. [Raspberry Pi 렌즈 위치 설정](https://www.raspberrypi.com/documentation/accessories/camera-software.html#lens-position)
3. 선명한 공을 반복해서 놓치면, 같은 녹화의 0.25와 0.20을 대조함. 점수 기준이 도움이 되는지는 근접한 공의 검출과 물체만 있는 구간의 오검출을 같이 봄. 둘을 충족하는 설정을 찾기 어려우면 실패 사례의 공과 같은 구도의 물체만 있는 장면으로 별도 학습을 검토함. 평가에는 다른 촬영을 사용함.

**프로젝트 품질 기준 제안** — 같은 시연 구도로 가림과 재등장을 3회 반복하고, 새 공 검출이 세 번 모두 돌아오는지와 복귀 시간 중앙값을 기록함. 우선 복귀 시간 **0.7초 이내**를 비교 목표로 삼고, 공이 없는 구간은 오검출 0건을 목표로 함. 복귀 시간은 영상에서 공이 다시 보인 시각부터 처음 올바른 검출이 완료되기까지로 계산함. 노트북에 실제로 표시된 시각은 화면 기록에서 따로 확인함. [근접 물체 시험 절차](../../docs/vision-runbook.md#공-가까이에-다른-물체가-있을-때)

## 시험 재현

256·288은 Ultralytics 8.4.216에서 `format=ncnn imgsz=<크기> device=cpu end2end=False`로 변환함. 파일 비교는 `src.sensing.compare_detectors`에서 `--native-ncnn --threads 2 --confidence 0.10`과 크기에 맞는 `--imgsz` 및 `--weights`를 사용함. 실행 후 프레임별로 저장한 최고 검출 점수를 0.25·0.20·0.15로 다시 필터링함. [NCNN 내보내기 공식 안내](https://docs.ultralytics.com/integrations/ncnn/) · [프레임 비교 코드](../../src/sensing/compare_detectors.py)
