# 카메라 영상에서 테니스공 찾기

합성 입력, 로컬 녹화 파일, USB 카메라, Pi 리본 카메라가 같은 검출기를 공유함. 검출기는 노란 연두색 픽셀을 모은 뒤 크기와 원형성 기준을 통과한 후보 중 가장 큰 것을 선택함. 색과 형태 기준은 첫 영상에서 조정할 초기값임. 비슷한 색의 둥근 물체, 역광, 작은 공과 모션 블러는 실제 영상으로 확인함.

## 부품 없이 실행하기

저장소 루트에서 Python 3.10 이상을 사용함. Mac 개발 환경에서는 아래 설치와 실행을 검증함.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-vision.txt
.venv/bin/python -m src.sensing.observe --demo --out logs/raw/demo-01
.venv/bin/python -m unittest discover -s tests -v
```

스마트폰 등으로 찍은 로컬 영상도 같은 코드를 거침.

```bash
.venv/bin/python -m src.sensing.observe --video "tennis-ball.mp4" --out logs/raw/clip-01
```

운영체제에 따라 지원 코덱이 다를 수 있음. Mac에서 MJPG AVI 디코딩을 확인함. `--frames 60`을 지정하면 최대 60장을 처리함. 영상은 기본적으로 끝까지, 카메라와 데모는 기본적으로 최대 120장 처리함.

## Pi에서 카메라 연결 후 확인하기

실물 카메라와 Pi OS 확인 후 사용할 경로를 선택함. 최신 카메라 스택을 사용하는 Raspberry Pi OS의 시스템 Python과 OpenCV를 기준으로 작성함. OpenCV가 없으면 시스템 패키지 `python3-opencv`를, 리본 카메라의 Picamera2가 없으면 `python3-picamera2`를 환경 확인 후 설치함. Mac에서 사용한 가상환경의 패키지를 Pi로 복사하지 않음.

리본 케이블로 연결하는 CSI 카메라라면 먼저 아래 명령으로 카메라 목록을 확인함. 목록에 나타난 뒤 저장소 루트에서 관측 명령을 실행함.

```bash
rpicam-hello --list-cameras
python3 -m src.sensing.observe --csi --frames 120 --out logs/raw/pi-csi-01
```

USB 카메라라면 해당 장치 번호를 지정함. 아래는 0번 장치 예시임.

```bash
python3 -m src.sensing.observe --usb 0 --frames 120 --out logs/raw/pi-usb-01
```

카메라 입력 두 경로는 구현함. 실제 Pi 3 및 카메라에서의 실행은 아직 검증 전임. GUI 없이도 결과를 읽을 수 있음. Pi에 연결한 카메라의 프레임을 정상적으로 읽고, 공이 있을 때와 치웠을 때의 예시 파일을 각각 남기는 것이 첫 실물 확인 목표임.

## 출력 읽기

| 파일 | 확인할 내용 |
|---|---|
| `observations.csv` | 프레임 번호, 처리 영상 크기, 검출 여부, 공 중심·반지름 [px], 원형성, 검출 처리 시간 [ms] |
| `detected.png` · `not-detected.png` | 검출·미검출이 처음 나온 프레임 각 1장. 해당 상태가 한 번도 없으면 그 파일은 생성되지 않음. |
| `summary.json` | 입력 종류, 검출·미검출 프레임 수, 평균 처리 시간, 적용 설정과 라이브러리 버전 |

출력 폴더는 매번 새 이름을 사용함. `logs/raw/`는 Git 제외 경로임. 공이 없거나 후보가 기준을 통과하지 못하면 좌표를 비워둠. CSV 좌표는 가로 최대 320px로 축소한 영상 기준임. `proc_ms`에는 영상 축소와 검출만 들어가며, 카메라 대기·디코딩·저장 시간은 별개임. `read_elapsed_s`는 프로그램이 프레임을 읽은 경과 시간임. 촬영 시각이나 구동 지연 측정값으로 쓰지 않음.

색 설정을 바꿀 때는 `--hsv-lower H S V --hsv-upper H S V`를 사용함. 실제 공이 담긴 짧은 튜닝 영상부터 조정하고 별도 영상에서 확인함. YOLO 비교 시 같은 영상의 공 유무와 중심을 사람이 표시한 결과를 기준으로 미검출·오검출과 처리 시간을 비교함. 검출된 프레임 수만으로 정확도를 판단하지 않음. [인식 비교 계획](detector-evaluation-plan.md)

[OpenCV HSV 색 범위 가이드](https://docs.opencv.org/4.x/da/d97/tutorial_threshold_inRange.html) · [Raspberry Pi 카메라 소프트웨어](https://www.raspberrypi.com/documentation/accessories/camera-software.html) · [Picamera2 설명서](https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf)

동일 영상에서 HSV와 YOLO를 함께 실행하려면 [YOLO 비교 안내](yolo-quickstart.md)를 확인함.

카메라 또는 녹화 영상에서 최신 프레임을 받아 순수 NCNN으로 확인하고, 필요하면 입력도 함께 저장하려면 [카메라 스트림과 시연 안내](hands-free-demo.md)를 확인함.
