# 다음 AI 인계 — 두 타워 테니스공 검출·레이저 표시

기록 시각: 2026-12-14 20:59 +0900. **21:24 실물 결과 갱신**: 아래 과거 시험 예정표보다 [최신 인계](../handoff.md)와 [서보 실물 기록](../logs/experiments/2026-12-14-servo-channel-and-neutral.md)을 우선함. 이 문서는 다음 작업자가 `AGENTS.md`, 최신 Git 이력, `handoff.md`와 함께 읽도록 작성함. 학생이 오늘 하드웨어 조작 중단을 지시했으므로 새 AI는 명령을 바로 재개하지 않음.

## 목표와 현재 상태

- 목표: Raspberry Pi 카메라로 테니스공을 찾고, 목재판에 **각각 고정된 두 검은 2축 타워** 중 카메라 타워 CH2·CH3으로 영상을 얻고 레이저 타워 CH0·CH1으로 공을 가리킴. 이는 학생의 현장 채널 확인으로 21:24에 정정한 값임. 이후 두 공 A→B를 차례로 표시하는 시연을 학생이 제안함. [구조·시나리오](two-tower-two-ball-demo-2026-12-14.md).
- 최신 사진 `IMG_2693.HEIC`~`IMG_2696.HEIC`는 학생의 Mac `~/Downloads/`에 있음. Pi 3, 카메라 타워, 레이저 타워, PCA9685, T-Cobbler·브레드보드·MB102 전원 모듈이 목재 위에 배치된 모습임. **개인 사진은 Git에 넣지 않음.** 사진으로 모든 단자와 나사의 체결·극성을 판독했다고 주장하지 않음.
- 학생은 4개 모터가 각각 움직인다고 보고함. CH0+CH2의 짧은 동시 시험도 성공함. 오늘 전원 연결 후 네 축의 좁은·넓은 개별 PWM 시험에서 학생은 움직임과 이상 없음(걸림·떨림·재부팅 없음)을 확인함. CH3을 266~348틱으로 유지한 사진은 모두 카메라가 바닥·Pi를 보는 쪽이었음. `307`틱은 물리적 정면이 아님. 네 축 동시 연속 구동·실제 각도·전원 전압·부하 전류·기계적 한계는 미측정임. [실험 기록](../logs/experiments/2026-12-14-servo-channel-and-neutral.md).
- 학생은 레이저 `S`→3V3, `−`→GND로 점등을 확인했고, 3V3을 가운데 핀으로 옮기면 점이 안 보인다고 보고함. 이어 `S`→T-Cobbler `GPIO17`(BCM17, Pi 물리 11번), `−`→GND, 가운데 핀 비움으로 옮김. [100 ms 시험 코드](../tools/laser_gpio17_bench.py)의 출력은 `GPIO17 pulse complete: 100 ms; output OFF`였음. 첫 관찰에서는 점이 보이지 않았으나 같은 100 ms 명령을 1초 간격으로 세 번 반복한 뒤 학생이 **GPIO17 연결에서도 레이저가 잘 보인다**고 확인함. 이 반복의 정확한 밝기·전류·광점 위치는 미기록임. [첫 펄스 절차](gpio17-laser-first-pulse-2026-12-14.md).
- 중요: 3.3V 점등과 짧은 GPIO 점등은 **GPIO 전류가 16mA 이하임을 증명하지 않음**. Pi 공식 한도는 핀당 16mA이고 모듈 실물 소비 전류는 미측정임. 레이저에 5V/3V3 고정 전원과 GPIO17을 동시에 연결하지 않음. Pi GPIO에 5V를 넣지 않음. 서보용 9V 어댑터를 레이저에 연결하지 않음. 장시간 ON·자동 ON/OFF·명중 성과는 미구현·미검증임. [Pi 공식 GPIO 문서](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html).

## 컴퓨터·코드·검출 현황

- Mac 저장소: 이 문서가 있는 `esd2026-ball-tracking/`, GitHub 비공개 저장소 `Basigy/esd2026-ball-tracking`의 `main`. Pi의 작업 폴더는 `~/esd-pi3-check`이며 ZIP/개별 파일로 일부 코드를 옮겨 시험했으므로 **Pi 폴더와 Mac/GitHub 저장소가 같다고 가정하지 않음**. Mac SSH 별칭은 `labpi`이고 이번 환경에서 `rpi.local`은 조회되지 않았음. 다음 작업 시작 때 양쪽 파일 버전을 확인함.
- Pi: Raspberry Pi 3 Model B Rev 1.2, Raspbian GNU/Linux 13 trixie 32비트, Python 3.13.5. 카메라 로그에는 IMX708 표시. PCA9685 I²C 주소 `0x40` 응답 확인. [하드웨어 연결 기록](camera-assembly.md).
- 기본 모델은 `configs/pi3-first.json`의 사전학습 YOLO26n NCNN, 320 입력, confidence 0.25, 기본 threads 2. Pi 실물 같은 90프레임에서 threads 4가 2보다 빨랐고(229.10 vs 320.01ms), 실시간 카메라에서 4스레드 900장 수신·93장 처리·66장 검출·31.86초였음. 이것은 모든 프레임을 처리한 것이 아니며 최신 프레임만 사용하는 구조임. [성능 기록](../logs/experiments/2026-11-30-performance-tuning.md).
- 카메라/YOLO/브라우저 미리보기는 `src/sensing/stream_observe.py`; Pi에서 `.venv-ncnn/bin/python -m src.sensing.stream_observe --csi --frames 900 --profile configs/pi3-first.json --out logs/raw/<새폴더> --preview-port 8765` 형태로 시험했음. Mac에서 SSH `-L 127.0.0.1:8765:127.0.0.1:8765` 포워딩 후 브라우저로 봄. 포트는 실행 중에만 열림. 현재 검출기는 **가장 높은 점수의 공 한 상자만 반환**하며 두 공 동시 검출/대상 전환은 아직 없음. [시연 안내](vision-runbook.md).
- 카메라 저장 화질은 학생이 `camera-sharp.jpg`에서 좋아졌다고 확인함. 전체 시야용 센서 모드 변경과 고해상도 사진 코드는 반영되어 있음. 기존 영상의 검출 성공을 새 목재 배치·조명·두 공 시연에 그대로 확장하지 않음. [구도 실험](../logs/experiments/2026-12-14-mounted-camera-framing.md).
- `src/sensing/calib.py`, `src/sensing/spot.py`, `tools/calibrate_laser_from_images.py`는 **광점 사진/보정 계산용**이며 실제 서보 구동·레이저 스위칭과 연결되지 않음. `hw/limits.py`의 각도 한계도 `None`임. 자동 추적·명중이 구현됐다고 기록하지 않음.

## 바로 이어갈 순서

1. 학생이 GPIO17 시험의 실제 배선·점등을 확인했으므로, 같은 연결에서 레이저가 **실행 전·종료 후 OFF**인지와 짧은 반복 시 Pi 재부팅·발열·서보 이상이 없었는지 기록함. 전류 한도가 미확인인 점은 계속 명시함. 장시간 켜는 코드는 보류함.
2. **한 공·고정 거리**부터 시작함. 먼저 카메라 타워 `CH2·CH3`의 정면 구도를 물리적으로 확보함. 공이 보이는 카메라 영상과 레이저 OFF/ON 사진에서 공 중심과 광점 중심을 얻고 레이저 타워 `CH0·CH1`의 작은 변화가 광점을 화면에서 어디로 움직이는지 측정함. `calib.py`는 이 실측에 적용함. 사람·반사면을 향하지 않고 표적 뒤에 무광 차광판을 둠.
3. 각 축의 물리 한계와 보정값을 `hw/limits.py`에 확인된 값으로 채운 뒤, 카메라 검출→대상 선택→레이저 타워 이동→광점 확인을 분리해 구현함. 모터 명령 각도를 실측 각도라고 쓰지 않음. 현재 `stream_observe.py`에는 레이저 자동 출력이 없음.
4. 자동 ON은 **기본 OFF, 사람이 arm, 검출 안정, 조준 범위 확인, 새로운 프레임 유지** 조건을 모두 만족할 때만 허용함. 미검출·오래된 프레임·예외·종료에서는 OFF, 카메라 정지 때도 독립 watchdog으로 OFF를 목표로 함. 검출 상자만 생겼다는 이유로 곧바로 점등하면 별도 레이저 타워가 엉뚱한 방향을 향할 수 있음.
5. 한 공 중심의 실제 광점 오차를 확인한 다음, NCNN의 단일 최고점 반환을 다중 상자로 확장하고 두 공 A→B를 좌우 순서와 안정적인 ID로 처리함. 동일 배치에서 공 없음·가림·재등장도 시험함. 재학습/ROS는 위 실물 병목을 확인한 뒤 결정함.

### 과거 첫 축 확인 계획 — 현재 실행 지시 아님

학생은 각 타워의 각도를 먼저 정하자고 요청함. `307` ticks는 PCA9685 50 Hz에서 약 1.50 ms라는 **명령 펄스의 중심값**일 뿐, 기구의 절대 90°나 실제 각도를 뜻하지 않음. 먼저 카메라·레이저 타워의 홈과 방향을 관찰해 아래 표를 채움. Mac의 `~/Downloads/esd-servo-home-check-20261214.zip`은 기존 `tools/first_servo_center.sh`만 담은 전송 묶음임. Pi에 없는 스크립트라는 과거 오류를 피하려고 준비함.

```bash
# Mac terminal: SSH alias labpi is configured on this Mac.
scp ~/Downloads/esd-servo-home-check-20261214.zip labpi:~/
# Pi terminal after power-off wiring inspection and laser S lead removal:
cd ~/esd-pi3-check
unzip -o ~/esd-servo-home-check-20261214.zip
bash tools/first_servo_center.sh --sweep 0
```

처음에는 CH0 한 축만 시험함. 정상이라면 그 축이 작은 범위에서 움직였다가 멈추고 `CH0 bench pulse finished; output is OFF.`가 나옴. 걸림·지속 떨림·Pi 재부팅이면 즉시 전원을 끔. **이 결과가 온 뒤** CH1, CH2, CH3을 한 축씩 진행해 채널 대응과 방향을 기록함. 레이저는 이 축 확인 중 연결하지 않음.

| 채널 | 예상 역할(실물 확인 전) | `297→317` 때 실제 움직임 | 307 위치에서 광축·걸림 |
|---|---|---|---|
| CH0 | 레이저 타워 축, pan/tilt 미확인 | 움직임 확인 | 미확인 |
| CH1 | 레이저 타워 축, pan/tilt 미확인 | 움직임 확인 | 미확인 |
| CH2 | 카메라 타워 축, pan/tilt 미확인 | 움직임·영상 변화 확인 | 정면 미확인 |
| CH3 | 카메라 타워 축, tilt 가능성 높음 | 움직임·영상 변화 확인 | 266~348틱 사진에서 바닥·Pi를 봄 |

이 관측 후 카메라·레이저 같은 화면에서 공 중심과 광점 중심을 기록하고 **CH0/CH1**의 픽셀/틱 반응 행렬을 계산함. 축 기구 한계를 확인하기 전에는 `hw/limits.py`에 추측 각도를 넣지 않음. 위 명령 블록은 **과거의 시험 계획**이며 21:24 현재 실행 요청이 아님. 학생이 하드웨어 조작 중단을 지시함.

## 형상관리와 작업 방식

- 매 작업 시작 `git pull --ff-only`, 변경 이력과 `handoff.md` 확인, 작업 후 테스트·commit·push. 로컬 사진·영상, IP·비밀번호는 Git에 넣지 않음. 학생은 방향·시나리오·현장 실험을 주도함. AI의 구현·분석과 학생의 관찰을 구분해 기록함.
- 최근 핵심 커밋: `7c20059` GPIO17 짧은 펄스 코드, `3a62106` 조건부 직접 구동 정정, `e1648b5` 카메라 화질·타워 장착 기록. 다른 코드가 Pi에 없을 수 있으므로 파일 버전과 ZIP 반영 여부부터 확인함.
- 과목의 상세 규칙과 엄격한 레이저 interlock은 저장소 [AGENTS.md](../AGENTS.md) §3·§8-C를 우선 참조함. 학생에게 여러 선택지만 길게 나열하지 말고 **다음 한 단계의 실행 명령, 정상 동작, 중단 기준**을 분명히 제시함.
