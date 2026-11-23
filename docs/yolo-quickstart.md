# YOLO와 HSV를 같은 영상에서 비교하기

학생이 제안한 YOLO를 사전 학습된 YOLO26n으로 Mac에서 시험함. 모델이 찾는 클래스는 COCO의 `sports ball`임. 테니스공 전용 모델의 학습 여부와는 구분함. [YOLO26 모델 설명](https://docs.ultralytics.com/models/yolo26/) · [실행 결과](../logs/experiments/2026-11-23-yolo-smoke.md)

저장소 루트에서 선택 환경과 모델을 준비함. 이 Mac에는 설치와 다운로드를 완료함. 아래 준비 명령은 다른 개발 환경에서 다시 만들 때 사용함.

```bash
python3 -m venv .venv-yolo
.venv-yolo/bin/python -m pip install -r requirements-yolo.txt
mkdir -p .local/models
curl -fL https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt -o .local/models/yolo26n.pt
```

사진 한 장과 녹화 영상 입력을 모두 지원함. 새 출력 폴더를 지정함.

```bash
.venv-yolo/bin/python -m src.sensing.compare_detectors \
  --image tennis-ball.jpg --weights .local/models/yolo26n.pt --out logs/raw/compare-photo-01

.venv-yolo/bin/python -m src.sensing.compare_detectors \
  --video tennis-ball.mp4 --weights .local/models/yolo26n.pt --out logs/raw/compare-video-01
```

- `comparison.csv`에 같은 프레임에서 두 검출기의 검출 여부, 중심 [px], 처리 시간 [ms]을 저장함. YOLO 결과는 가장 높은 confidence의 공 후보를 기록함.
- `preview.png`에는 첫 프레임에서 잡힌 후보를 표시하고, `summary.json`에는 적용 설정, 패키지 버전, 가중치 해시를 저장함.
- 가로 최대 320 px로 축소한 동일 프레임을 두 방식에 전달함. 첫 프레임으로 양쪽을 한 번 예열함. 파일 읽기, 공통 축소, 저장 시간을 제외하고 각 검출 호출을 기록함. YOLO 호출은 모델 자체 연산과 전후처리를 포함함.
- `--imgsz`는 YOLO 모델에 전달하는 정사각형 크기임. 원본 영상에서 공통으로 적용하는 가로 320 px 제한과는 별개임. `--confidence`를 바꾸면 새로운 결과 폴더에 저장함.

실제 비교 영상은 공 있음·없음과 유사색 물체, 조명 변화, 움직임을 포함시킴. 각 영상의 공 유무를 사람이 확인한 뒤 놓친 공과 오검출을 구분함. Pi 3의 OS·아키텍처 확인 후 설치 경로를 정함. Ultralytics 공식 비교 수치는 Pi 4·5에 기반함. [Raspberry Pi 공식 안내](https://docs.ultralytics.com/guides/raspberry-pi/)

## NCNN으로 실행하기

Mac의 프로젝트 환경에서 이미 변환하고 사진·영상 실행을 확인함. 변환 산출물은 `.local/models/yolo26n_ncnn_model`에 보관함. 아래 명령은 같은 Mac 환경에서 다시 변환할 때 사용함. `pnnx`는 변환할 때만 필요함. 실제 Pi의 설치 가능 여부와 속도는 보드에서 확인함. [NCNN 변환 안내](https://docs.ultralytics.com/integrations/ncnn/)

```bash
.venv-yolo/bin/python -m pip install 'ncnn==1.0.20261020' 'pnnx==20260526'
YOLO_CONFIG_DIR=.local/ultralytics .venv-yolo/bin/python -c \
  'from ultralytics import YOLO, settings; settings.update({"sync": False}); YOLO(".local/models/yolo26n.pt").export(format="ncnn", imgsz=320, device="cpu", quantize=32)'
.venv-yolo/bin/python -m src.sensing.compare_detectors \
  --video tennis-ball.mp4 --weights .local/models/yolo26n_ncnn_model --out logs/raw/compare-ncnn-01
```

NCNN은 내보낼 때의 입력 크기를 고정함. 실행 명령은 폴더의 크기 정보와 `--imgsz`가 일치하는지 확인하고, 변환 모델 파일과 메타데이터의 해시를 저장함.

## PyTorch 없이 NCNN만 사용하기

Mac에서는 아래 순수 NCNN 경로도 검증함. Pi는 OS와 패키지 호환성을 먼저 확인함. 환경 구성이 가능한 경우 Mac에서 변환한 모델 폴더를 복사해 동일 영상부터 시험함. [실행 경로 비교](../logs/experiments/2026-11-23-continuous-preview.md) · [NCNN 직접 실행 문서](https://docs.ultralytics.com/integrations/ncnn/)

```bash
python3 -m venv .venv-ncnn
.venv-ncnn/bin/python -m pip install -r requirements-ncnn.txt
.venv-ncnn/bin/python -m src.sensing.compare_detectors --native-ncnn --threads 2 \
  --video tennis-ball.mp4 --weights .local/models/yolo26n_ncnn_model --out logs/raw/native-01
```

순수 NCNN 경로는 검출 점수가 가장 높은 공 후보 하나를 읽으며 전체 후보 개수 칸은 비워 둠. 두 경로에서 모델 파일 해시와 프로세스 최대 메모리를 확인할 수 있음. 연속 영상 검증은 아래에서 재현함.

```bash
.venv-ncnn/bin/python -m tools.make_continuous_preview \
  --reference logs/raw/yolo-inputs/tennis-ball-ground.jpg --out logs/raw/continuous-replay
.venv-yolo/bin/python -m src.sensing.compare_detectors \
  --video logs/raw/continuous-replay/continuous.avi \
  --weights .local/models/yolo26n_ncnn_model --out logs/raw/continuous-ref-01
.venv-ncnn/bin/python -m src.sensing.compare_detectors --native-ncnn \
  --video logs/raw/continuous-replay/continuous.avi \
  --weights .local/models/yolo26n_ncnn_model --out logs/raw/continuous-native-01
.venv-ncnn/bin/python -m tools.check_continuous_preview logs/raw/continuous-replay/truth.csv \
  logs/raw/continuous-ref-01/comparison.csv logs/raw/continuous-native-01/comparison.csv
```

## 이번 비교 재현

Python 3.11 이상을 사용함. [사진 라벨 파일](../tests/fixtures/tennis-screening.json)의 원본 출처에서 자료를 받아 각 `file` 이름으로 `logs/raw/yolo-inputs/`에 보관함. [영상 예시](https://github.com/ArtLabss/tennis-tracking/blob/main/VideoInput/video_input3.mp4)는 `public-match.mp4`로 보관함. 파일의 SHA-256을 [기록 폴더](../logs/experiments/detector-screening-data/)의 환경 파일과 대조함.

```bash
curl -fL https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt \
  -o .local/models/yolo11n.pt
curl -fL https://download.pytorch.org/models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth \
  -o .local/models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth
.venv-yolo/bin/python -m tools.bench_vision --inputs logs/raw/yolo-inputs \
  --ncnn-dir .local/models/yolo26n_ncnn_model --out logs/raw/photo-replay-01
.venv-yolo/bin/python -m tools.bench_vision --inputs logs/raw/yolo-inputs \
  --confidence 0.10 --repeats 1 --out logs/raw/confidence-replay-01
.venv-yolo/bin/python -m tools.bench_vision --inputs logs/raw/yolo-inputs \
  --manifest tests/fixtures/tennis-match-samples.json --original-only --repeats 1 \
  --ncnn-dir .local/models/yolo26n_ncnn_model --out logs/raw/match-replay-01
.venv-yolo/bin/python -m tools.make_tennis_size_probe --inputs logs/raw/yolo-inputs \
  --out logs/raw/size-replay-inputs
.venv-yolo/bin/python -m tools.bench_vision --inputs logs/raw/size-replay-inputs \
  --manifest logs/raw/size-replay-inputs/manifest.json --original-only --repeats 1 \
  --ncnn-dir .local/models/yolo26n_ncnn_model --out logs/raw/size-replay-01
```
