# 영상 인식 실험과 오류 해결

## 첫 시험 명령

저장소 루트에서 사용함. 두 프로필에 현재 확보한 변환 모델의 파일 해시를 적어 두었음. 모델 폴더를 다른 기기에 옮길 때 세 파일 `model.ncnn.param`, `model.ncnn.bin`, `metadata.yaml`을 함께 복사함. Mac에서 준비한 가상환경과 Pi의 패키지는 별도로 관리함.

```bash
.venv-ncnn/bin/python -m src.sensing.compare_detectors \
  --profile configs/pi3-first.json --video "테니스공.mp4" --preflight

.venv-ncnn/bin/python -m src.sensing.compare_detectors \
  --profile configs/pi3-first.json --video "테니스공.mp4" --out logs/raw/pi-test-01
```

사전 확인은 해시를 검증하고 첫 프레임을 실제로 읽어 추론함. 첫 장에 공이 없으면 `first_frame_detected: false`가 정상임. 본시험은 새 출력 경로에 CSV와 미리보기를 기록함. `summary.json`의 `status: complete`가 정상 종료 기준임. 적용된 설정과 버전, 입력 파일과 모델의 해시를 요약에 남김.

## Raspberry Pi 3의 32비트 환경 설치

학생이 확인한 환경은 Raspberry Pi 3 Model B Rev 1.2, Raspbian 13.6 (trixie) 32비트 사용자 환경, Python 3.13.5임. NCNN 1.0.20261020은 CPython 3.13용 Linux ARMv7l 설치 파일을 배포함. 가상환경에 NCNN을 설치하고 배포판의 OpenCV·NumPy·PyYAML을 사용함. [PyPI 배포 파일](https://pypi.org/project/ncnn/1.0.20261020/#files)

기존 저장소와 모델을 사용하면 저장소 루트에서 실행함. 설치 파일과 두 촬영 영상이 포함된 로컬 시험 묶음을 사용하면 묶음을 푼 `esd-pi3-check` 폴더에서 실행함.

```bash
sudo apt update
sudo apt install -y --no-install-recommends python3-venv python3-opencv python3-yaml unzip
python3 -m venv --system-site-packages .venv-ncnn
.venv-ncnn/bin/python -m pip install --only-binary=:all: --no-deps ncnn==1.0.20261020
.venv-ncnn/bin/python -c 'import cv2, ncnn, numpy, yaml; print("NCNN", ncnn.__version__, "OpenCV", cv2.__version__)'
```

로컬 시험 묶음을 사용할 때는 위 pip 설치 명령에서 패키지 이름을 묶음의 파일로 바꿈.

```bash
.venv-ncnn/bin/python -m pip install --no-index --no-deps runtime/ncnn-1.0.20261020-cp313-cp313-manylinux_2_31_armv7l.whl
.venv-ncnn/bin/python -m src.sensing.compare_detectors \
  --profile configs/pi3-first.json --video inputs/tennis-demo-motion.h264 --preflight
```

묶음의 이동 영상은 첫 장에 공이 없는 상태로 시작함. `status: ready`와 `first_frame_detected: false`가 이 영상의 정상 사전 확인 결과임. 설치 파일이 플랫폼과 맞지 않는다고 표시되면 `dpkg --print-architecture`와 `getconf GNU_LIBC_VERSION` 출력 및 pip 오류를 함께 기록함. 실제 Pi의 추론 속도와 CSI 카메라 입력은 실물에서 측정함.

## 패키지 서버 이름 조회가 실패할 때

오류에 `Temporary failure resolving`이 있으면 `getent ahostsv4 raspbian.raspberrypi.com`으로 이름 조회를 확인함. 기본 경로는 `ip route show default`로 확인함. 학생의 Pi에서 이 오류로 OpenCV 패키지 내려받기가 중단됨. 두 장치를 유선으로 연결한 구성에서는 Pi의 인터넷 연결을 제공하는 쪽의 공유 상태도 확인함. [macOS 인터넷 공유 안내](https://support.apple.com/guide/mac-help/share-internet-connection-mchlp1540/mac)

네트워크 복구 전에 로컬에서 준비한 `esd-pi3-offline.zip`을 Pi 홈으로 옮겨 아래와 같이 실행함. 이 파일은 32비트 Linux CPython 3.13용 NCNN, 해시를 검증하는 320 모델, 학생 촬영 영상에서 뽑은 한 프레임을 포함함. 실행할 때 임시 폴더에만 파일을 풀고 종료할 때 정리함.

```bash
python3 ~/esd-pi3-offline.zip
```

2026-11-30 학생이 실물 Pi에서 `status: ready`, `recorded_frame_detected: true`, 검출 점수 0.8008, 첫 추론 311.6 ms를 확인함. 입력은 영상 `tennis-demo-motion.h264`의 0부터 센 24번 프레임을 320 × 320 RGB로 변환한 것임. 연결된 카메라를 사용한 연속 처리율과 지연은 후속 시험에서 측정함.

같은 날 Pi에서 기본 이름 조회가 계속 실패해 SSH로 맥의 DNS와 인터넷을 사용함. 맥에서 `ssh -o ExitOnForwardFailure=yes -R 127.0.0.1:18180 PI_SSH_HOST`로 접속한 뒤, 열린 Pi 터미널에서 아래 명령을 실행함. `PI_SSH_HOST`는 실습 장치 접속 주소로 바꿈. 프록시는 열린 SSH 세션과 지정한 APT 명령에 적용함. [OpenSSH 원격 포트 전달](https://man.openbsd.org/ssh#R) · [APT 프록시와 원격 DNS](https://manpages.debian.org/trixie/apt/apt-transport-http.1.en.html#Proxy_Configuration)

```bash
apt_proxy='socks5h://127.0.0.1:18180'
sudo apt-get -o Acquire::http::Proxy="$apt_proxy" \
  -o Acquire::https::Proxy="$apt_proxy" \
  -o APT::Update::Error-Mode=any update &&
sudo apt-get -o Acquire::http::Proxy="$apt_proxy" \
  -o Acquire::https::Proxy="$apt_proxy" \
  install -y --no-install-recommends python3-venv python3-opencv python3-yaml unzip
```

학생이 OpenCV `4.10.0+dfsg-5+rpi1` 구성과 설치 후처리가 끝난 출력을 확인함. 이어서 시험 묶음의 가상환경을 준비하고 녹화 파일을 처리함.

## Pi 3에서 320과 640 파일 입력 비교

로컬 시험 묶음에서는 `esd-pi3-check` 폴더에서 아래 명령을 실행함. 기존 저장소를 사용할 때는 모델 묶음 `pi3-yolo26n-320-640.zip`을 저장소 루트에 풀고, 촬영 영상을 둔 폴더로 `clip_dir`을 바꿈. 각 프로필에 맞는 매개변수·가중치·메타데이터를 함께 사용함.

```bash
clip_dir=inputs
run_id=$(date +%Y%m%d-%H%M%S)
for size in 320 640; do
  case "$size" in
    320) profile=configs/pi3-first.json ;;
    640) profile=configs/pi3-input-640.json ;;
  esac
  for clip in tennis-demo-motion tennis-demo-empty; do
    .venv-ncnn/bin/python -m src.sensing.compare_detectors \
      --profile "$profile" --video "$clip_dir/$clip.h264" --out "logs/raw/$run_id-$size-$clip" || break 2
  done
done
```

영상 파일, 프로필과 스레드 수를 맞춰 비교함. CSV에는 모델 앞단에서 사용한 프레임 폭과 프레임별 추론 시간이 있음. 파일 재생 수치는 Pi 카메라의 실시간 처리나 서보 응답 검증과 구분함.

기본 프로필은 320 FP32, 점수 0.25, 스레드 2임. `--threads 1`처럼 명령으로 설정을 덮어쓸 수 있음. NCNN 입력 크기는 내보낼 때 고정함. 모델을 다시 내보내면 메타데이터 생성 시각까지 달라질 수 있으므로, 원본 체크포인트와 변환 옵션을 확인하고 새 해시를 담은 프로필을 별도 버전으로 남김. [NCNN 공식 안내](https://docs.ultralytics.com/integrations/ncnn/)

Pi로 옮기기 전에 Mac에서 계속 시험하려면 `테니스공.mp4` 대신 `logs/raw/continuous-fixture/continuous.avi`를 지정함. 후보 FP16 변환을 비교할 때는 `configs/ncnn-fp16-trial.json`을 지정하고 별도 출력 폴더를 사용함. 원본 영상과 모델 파일은 Git 경로에 올리지 않음. [실험 기준 및 측정](../logs/experiments/2026-11-23-preassembly-tuning.md)

오류를 바로 찾을 때는 `python3 -m tools.vision_help "Model checksum differs"`처럼 검색함. 이 명령은 아래 기록에서 일치하는 항목과 출처를 출력함. 네트워크나 언어 모델 호출 없이 실행됨.

## 모델 복사나 해시 불일치
검색어: Model file missing | Model checksum differs | Model files do not match | 가중치 | 해시 | 잘림

프로필이 가리키는 모델 폴더와 FP32·FP16 종류를 먼저 확인함. 일치하는 폴더 전체를 다시 복사하고 사전 확인을 다시 실행함. 가중치 해시가 다른 상태에서 기존 프로필 값을 수정해 검사를 넘기지 않음. 같은 모델의 위치만 바꿀 때는 `--weights`에 복사한 폴더를 지정할 수 있음.

[모델 파일 구성](https://docs.ultralytics.com/integrations/ncnn/)

## 입력 크기나 라이브러리 불일치
검색어: matching --imgsz | fixed at export | requirements-ncnn | No module named | 입력 크기 | 모듈 없음

320으로 변환한 모델은 `--imgsz 320`으로 실행함. 크기 비교는 다시 내보낸 별도 모델로 진행함. 순수 NCNN은 `.venv-ncnn/bin/python`과 `requirements-ncnn.txt`를 사용함. Pi에서 패키지 설치가 실패하면 OS, 사용자 환경 비트수, Python 버전과 오류를 남기고 설치 경로를 결정함.

[영상 실행 안내](yolo-quickstart.md)

## 첫 영상 프레임을 못 읽음
검색어: Cannot open the video | No frames were decoded | Cannot decode the image | codec | 영상 안 열림 | 파일 안 열려 | 프레임 없음

파일이 지정한 위치에 있고 끝까지 전송됐는지 확인함. 공백이 있는 경로는 따옴표로 묶음. Mac에서 확인된 MJPG AVI나 원본 휴대폰 파일을 입력으로 다시 확인함. 카메라에서 영상을 받는 경로는 카메라 관측 안내에 따라 별도로 확인함.

[카메라와 영상 입력](vision-quickstart.md)

## 이미 출력 폴더가 있거나 중간에 멈춤
검색어: Output directory already exists | File exists | summary.json | 출력 폴더 | 결과 저장 | 덮어쓰기

실험마다 새로운 `--out` 경로를 사용함. 기존 CSV와 설정은 보존함. 요약의 `status: complete`가 없으면 같은 입력으로 새 폴더에 다시 실행하고 처음 멈춘 오류를 함께 기록함.

## 공이 없는데 검출하거나 흔들리는 공을 놓침
검색어: 오검출 | 미검출 | 못 잡 | 흐림 | motion blur | false positive | 가림 | 유사 물체

실험 영상에 공 유무를 사람이 표시하고 실제 공과 유사 물체를 각각 세어 비교함. 정지, 가림 후 재등장, 흐림을 분리함. 점수만 높이는 방식은 기존 합성 영상에서 방해 물체를 걸렀지만 흐린 공도 놓침. 새 설정은 별도 촬영 영상으로 확인함.

[연속 영상 검증](../logs/experiments/2026-11-23-continuous-preview.md)

## 노트북에서 원본과 YOLO 함께 보기

학생 제안에 따라 노트북에 두 영상을 나란히 표시함. 양쪽은 같은 검출 입력 프레임을 씀. 오른쪽에는 검출 상자, 중심, 모델 점수를 그림. 공이 사라지면 상자와 점수를 지우고, 다시 나타나면 현재 검출 결과를 표시함. 한 장의 JPEG만 보내고 브라우저에서 오른쪽 표시를 그림. 화면 상단에 녹화 영상과 실시간 카메라를 구분해 표시함.

맥에서 녹화 영상을 재생할 때는 저장소 루트에서 아래 명령을 실행하고 [브라우저 화면](http://127.0.0.1:8765)을 엶. 영상이 끝나면 마지막 화면에 `시험 종료`를 표시하고 갱신을 멈춤.

```bash
.venv-ncnn/bin/python -m src.sensing.stream_observe \
  --video "$HOME/Downloads/tennis-demo-motion.h264" --fps 8 --frames 293 \
  --profile configs/pi3-first.json --out "logs/raw/preview-$(date +%s)" --preview-port 8765
```

초기 시험 묶음으로 실행하는 경우, `esd-pi3-preview-update.zip`을 받은 뒤 Pi의 `esd-pi3-check` 폴더에서 `unzip -o ~/esd-pi3-preview-update.zip`으로 화면 코드 세 파일을 적용함. 업데이트 파일은 맥에서 시연 화면 커밋 `6c6d24c`의 `src/sensing/preview.html`, `src/sensing/preview.py`, `src/sensing/stream_observe.py`를 ZIP으로 내보낸 것임.

종료 처리를 적용한 시험 묶음용 파일은 `esd-pi3-preview-finish.zip`임. 맥에서 Pi 홈으로 옮긴 뒤 시험 폴더에서 `unzip -o ~/esd-pi3-preview-finish.zip`을 실행함. 최신 저장소에는 수정 코드가 포함됨. [학생의 첫 연결과 수정 결과](../logs/experiments/2026-11-30-pi3-camera-preview.md)

맥의 Chrome에서 학생 촬영 영상 150프레임을 8 fps로 재생하여 21번 프레임 검출, 100번 프레임 미검출과 상자·점수 해제, 120번 프레임 재검출을 확인함. 수신 150, 처리 150, 입력 버퍼 폐기 0임. 브라우저는 처리된 프레임 가운데 최신 표시용 프레임을 받음. Pi 실시간 화면의 속도와 표시 지연은 실물에서 측정함.

실제 카메라를 처음 연결하는 시험은 노트북 터미널에서 `ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 PI_SSH_HOST`로 접속한 뒤 Pi의 시험 폴더에서 진행함. `PI_SSH_HOST`는 접속에 쓰는 실제 계정과 주소로 바꿈. Pi에서 `Preview:`가 뜨면 [노트북 브라우저 화면](http://127.0.0.1:8765)을 열고 공을 정지시킨 상태, 느리게 옮긴 상태, 가렸다 다시 보여 준 상태를 차례로 확인함. 종료 후 수신·처리·폐기와 소요 시간을 확인함.

```bash
pi_live_out="logs/raw/$(date +%Y%m%d-%H%M%S)-csi-320"
.venv-ncnn/bin/python -m src.sensing.stream_observe \
  --csi --frames 900 --profile configs/pi3-first.json \
  --out "$pi_live_out" --preview-port 8765 &&
grep -E '"(status|received|processed|dropped|detected|elapsed_s|age_at_start_ms_p95)"' "$pi_live_out/summary.json"
```

입력에서 `Picamera2` 오류가 나오면 설치 상태를 확인함. 카메라 입력 유무는 `rpicam-hello --list-cameras`로 확인할 수 있음. [Raspberry Pi 카메라 소프트웨어 문서](https://www.raspberrypi.com/documentation/accessories/camera-software.html)

### 장착 카메라의 전체 시야 확인

학생의 2026-12-14 장착 사진과 이전 `imx708` 로그를 대조함. 현재 CSI 코드는 Picamera2의 `crop_limits` 면적이 최대인 센서 모드를 선택함. 이후 Pi 실물에서 전체 센서 모드 `2304×1296`, `ScalerCrop=(0,0,4608,2592)`를 확인했음. 이 결과로 **광학 시야와 저장 이미지의 픽셀 수를 구별함**. 수정한 사진 도구는 전체 센서 모드에서 4608×2592로 저장하며, 실시간 경로는 640×360으로 받아 YOLO에는 320×180을 주고 브라우저에는 640×360 원본을 표시함. 수정 후 Pi 실물 결과와 처리율은 아직 확인 전임. [시야 조사 기록](../logs/experiments/2026-12-14-mounted-camera-framing.md#pi-실물-결과와-판정)

카메라와 공·배경을 옮기지 않고 Pi에서 다음 한 장을 찍음. 출력의 `sensor`와 `scaler_crop`, 사진 좌우의 고정된 배경을 이전 사진과 비교함. 사진은 사람·강의실 배경이 포함될 수 있으므로 Git에 원본을 넣지 않음.

```bash
cd ~/esd-pi3-check
python3 -m tools.capture_full_fov --out ~/camera-full-fov.jpg
```

실시간 시험에서는 시작 직후 출력되는 `CSI sensor setting`에서 실제 적용된 모드를 먼저 읽고, `capture.csv`의 검출 입력 크기가 320×180인지 확인함. 브라우저 사진은 640×360으로 전송함. Pi 3의 처리율도 새 설정에서 다시 측정해야 함.

## 공 가까이에 다른 물체가 있을 때

카메라와 조명, 공 위치를 유지하고 **공만 → 물체를 공 옆에 둠 → 공 일부를 가렸다가 다시 보여 줌 → 물체만**을 약 5초씩 기록함. 좌측 영상의 공 윤곽과 우측 검출 상자가 같은 시점에 어떻게 달라지는지 확인함. 현재 설정은 그대로 사용하고, 입출력의 원인을 확인하기 위해 영상 기록 옵션을 추가함.

```bash
pi_clutter_out="logs/raw/$(date +%Y%m%d-%H%M%S)-csi-clutter"
.venv-ncnn/bin/python -m src.sensing.stream_observe \
  --csi --frames 600 --record --profile configs/pi3-first.json \
  --out "$pi_clutter_out" --preview-port 8765
```

`captured.avi`의 영상과 `capture.csv`·`stream.csv`의 프레임 번호를 대조함. 맥에서 같은 경로로 28프레임을 재생해 녹화본과 두 CSV를 확인함. 재등장 시간은 녹화본의 재생 속도 대신 CSV의 수신 시각으로 비교함. 기록 기능은 추가 작업이므로 이 실행의 속도는 녹화 옵션을 끈 첫 실시간 시험과 따로 해석함.

Pi의 스레드 비교용 실시간 실행은 동일한 카메라 명령 뒤에 `--threads`를 붙여 수를 지정함. 초기 시험 묶음에서는 `esd-pi3-performance-update.zip`을 홈으로 복사하고 시험 폴더에서 `unzip -o ~/esd-pi3-performance-update.zip`으로 실시간 CLI와 미리보기 코드를 적용함. 파일 입력 비교의 `--threads`는 초기 묶음에도 있음. [스레드 비교 명령과 판정 기준](../logs/experiments/2026-11-30-performance-tuning.md#1-pi의-검출-속도를-높이는-시험)

- 공이 흐려지면 조명·초점·카메라와 공 사이 거리를 먼저 확인함. 카메라가 자동 초점을 지원하면 초점 영역 또는 거리를 확인할 수 있음. [Raspberry Pi 초점 옵션](https://www.raspberrypi.com/documentation/accessories/camera-software.html#autofocus-window)
- 공 윤곽이 선명한데 검출이 빠지면 같은 저장 영상에서 기존 점수 0.25와 낮춘 설정을 비교하고, 물체만 있는 구간의 오검출도 확인함. [Ultralytics 검출 점수 안내](https://docs.ultralytics.com/guides/finetuning-guide)
- 선명하게 찍힌 특정 조건에서 실패가 반복되면 그 조건의 공 사진과 비슷한 물체만 보이는 장면을 함께 모아 추가 학습을 검토함. 학습용 촬영과 평가용 촬영을 분리함. 기존 공 없는 검증 영상에서 전용 모델과 사전학습 모델의 오검출 차이도 함께 참고함. [기존 학습 비교](../logs/experiments/2026-11-30-public-tennis-data.md)
