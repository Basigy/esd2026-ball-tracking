# 2026-12-15 시연 실행 절차 (학생 실행용)

**작성**: 2026-12-14 22:37, 에이전트 (Claude Code · Opus 5.5) 초안 · **상태**: 학생 검토 전
**원칙**: 서보·레이저를 움직이는 명령은 학생이 장치 옆에서 실행함. 에이전트는 `ssh labpi`로 읽기 전용 점검·scp 동기화·로그 분석만 함. 사전등재: [공통 조건](../logs/experiments/2026-12-15-common-conditions.md).

## 0. 공통 준비

- 비상 정지: 서보 전원 (MB102) 스위치와 Pi 전원을 손 닿는 곳에 둠. 레이저 앞에 무광 차광판, 사람·눈높이 방향 금지.
- Pi 터미널에서 매번 먼저 입력함:

```bash
cd ~/esd-demo-1215
PY=~/esd-pi3-check/.venv-ncnn/bin/python
bash tools/pi_check.sh --i2c
```

- **정상**: 마지막 줄 `PI CHECK: PASS`, `i2c 0x40` 줄에 `40`이 보임, `throttled ... now=0x0`.
- **중단**: `now=`가 0이 아님 (현재 저전압) → 전원·배선부터 점검함. 참고로 지금 Pi는 부팅 이후 저전압 이력 (`0x50000`) 이 있음.
- 결과를 얻을 때마다 에이전트에게 "끝" 이라고 알리면 에이전트가 `tools/pull_from_pi.sh`로 가져와 검사·채점함.

## 1. GPIO17 레이저 전류 측정 (자동 ON 전에 1회)

GPIO를 거치지 않고 3V3에서 재므로 핀을 과부하시키지 않음.

1. Pi를 종료하고 전원을 뺌. 레이저 `S`를 GPIO17에서 뺌.
2. 멀티미터: 다이얼 **DC mA (200 mA 레인지)**, 빨간 리드는 **mA 단자** (10A 단자 아님), 검은 리드는 COM.
3. 직렬 연결: Pi 3V3 (물리 1번, T-Cobbler 3V3) → 빨간 리드 / 검은 리드 → 레이저 `S` / 레이저 `−` → GND. 레이저는 차광판을 향함.
4. Pi 전원을 넣으면 레이저가 켜짐. 표시가 안정되면 값을 읽고 사진을 찍음. 그다음 Pi 전원을 끔.
5. 원래 배선 (`S`→GPIO17, `−`→GND) 으로 되돌림.

- **판정**:
  - ≤ 8 mA: GPIO17 직결 계속 사용.
  - 8 ~ 16 mA: 사용하되 ON 예산 (5 s) 을 유지하고 결과에 명시함.
  - **> 16 mA: GPIO17 직결 중단**. 자동 레이저 시연은 보류하고 에이전트에게 알림.
- **중단**: 값이 계속 오르거나 탄 냄새·발열이 있으면 즉시 전원을 끔.

## 2. 축 한계 측정 `axis_limit_probe` (2026-12-15 00:19 현재: 레이저 틸트 home만 남음)

측정값 (`configs/axis-limits.json`): laser_pan 297–492 home 384 · laser_tilt 260–467 (임시, home 없음) · head_pan 302–552 home 462 · head_tilt 105–190 home 160.

### 축마다 3회: + 방향, − 방향, home

레이저 `S` 선은 빼 두거나 GPIO17에 두되 레이저 명령은 없음. 먼저 CH0이 팬인지 틸트인지 확인함.

```bash
$PY -m tools.axis_limit_probe --axis laser_pan --channel 0   # +/- 입력 후 Enter
```

- 키: `+` / `-` = 5틱 이동, `s` = 스톨 (첫 스톨에서 기록하고 끝남), `h` = 현재 틱을 home으로 기록, `q` = 기록 없이 종료.
- **첫 `+` 한 번에** 레이저 타워가 좌우로 움직이면 CH0 = `laser_pan`. 위아래면 `q`로 나와 `--axis laser_tilt --channel 0`으로 다시 함. 나머지 채널 (CH1 레이저, CH2·CH3 카메라) 도 같은 방법으로 함.
- 실행 순서 (축마다):
  1. `+`를 반복해 스톨이 보이면 `s`.
  2. 다시 실행해 `-`를 반복하고 스톨이면 `s`.
  3. 다시 실행해 home 위치 (레이저는 표적 정면, 카메라는 시연 장면 정면) 로 옮긴 뒤 `h`, `q`.
- **정상**: `+` 한 번마다 작게 한 칸씩 움직임. `s` 뒤 `max_tick = ... recorded`, `CH? PWM OFF`.
- **스톨 신호 = `s`**: 윙 소리가 계속됨, 떨림, 프레임이나 케이블에 걸림, 케이블이 당겨짐.
- **즉시 전원 차단**: 연기·발열, Pi 재부팅, 축이 멋대로 계속 돎.
- `REFUSED ... envelope 102..552`가 나오면 그 방향은 외곽 한계라서 더 가지 않음. 키: 스톨이면 `s` (마지막 정상값 ∓ 10틱), 스톨 없이 외곽에 막히면 `e`, 충분한 범위에서 멈출 때는 `c` (시작점보다 크면 max, 작으면 min), 빠른 이동은 `+4`/`-4` (가운데 구간에서만), 가운데 정렬은 `m`. 외곽은 학생 승인으로 205–410에서 102–552로 넓힘 (2026-12-14 22:58 ~ 2026-12-15 00:17). 512틱 (2.5 ms) 초과는 서보 사양 밖임.
- 4축이 끝나면 `bash tools/pi_check.sh`의 `axis limits` 줄이 `ok`여야 함.

## 3. 레이저 보정 `calib_capture` (두 타워를 home에 붙잡음, 공 거리의 벽·차광판)

```bash
$PY -m tools.calib_capture --pose center        # 프롬프트에 ARM 입력
```

- **정상**: 레이저 타워가 5개 점을 차례로 돌며 점마다 약 0.4 s 켜짐. `Observed 5/5`, `residual RMS < 2 ticks`, `configs/pointer-center.json` 생성.
- **점이 차광판 밖에 찍히면**: 즉시 Ctrl-C (종료 시 레이저 OFF·home·PWM OFF). 그다음 `--span 10`으로 다시 함.
- `Observed`가 5 미만이면 포인터가 생성되지 않음 → 조명을 낮추거나 `--span`을 줄여 다시 함.
- 이어서 baseline 포인터를 만듦: `$PY -m tools.make_baseline_pointer`

## 4. 시나리오 실행 `demo_run`

```bash
# L1 baseline (레이저 home 고정) — 공 위치 좌/중/우 각 1회
$PY -m src.control.demo_run --csi --scenario L1 --pointer configs/pointer-baseline-home.json --duration-s 30
# L1 보정 — 같은 세 위치 각 1회
$PY -m src.control.demo_run --csi --scenario L1 --pointer configs/pointer-center.json --duration-s 30
# L2 (첫 ON 약 1 s 뒤 카드로 2 s 가렸다 치움) ×3
$PY -m src.control.demo_run --csi --scenario L2 --pointer configs/pointer-center.json --duration-s 40
# L3 (공 두 개, 간격 ≥ 공 지름 3배) ×3
$PY -m src.control.demo_run --csi --scenario L3 --pointer configs/pointer-center.json --duration-s 60
# L4 (포인팅 뒤 손으로 천천히 굴려 멈춤) ×3 — 여유가 있을 때만
$PY -m src.control.demo_run --csi --scenario L4 --pointer configs/pointer-center.json --duration-s 60
```

- 시작 전에 `Type ARM to start:` 에 `ARM` 을 입력해야 동작함 (2026-12-15 01:17 실행이 arm 전에 끝난 사고로 바꿈). 실행 중 `x` + Enter = 일시 정지 (레이저 OFF), `a` + Enter = 재개, `q` + Enter = 종료.
- **정상**:
  - 시작 시 두 타워가 home으로 감.
  - 공이 보이면 2장 확인 뒤 레이저 타워가 **꺼진 채** 이동함. 약 0.3 s 뒤 켜져 공을 가리킴.
  - 가리면 즉시 꺼짐. 체류 4 s 뒤 꺼지고 home으로 돌아감 (`done`).
  - 종료 메시지는 `Laser OFF, towers home, PWM OFF`.
- **중단 (`x` Enter → `q` Enter, 급하면 Ctrl-C, 위험하면 서보 전원 차단)**:
  - 레이저가 공·차광판 밖 (특히 사람 쪽) 을 가리킴.
  - 이동 중 레이저가 켜져 있음.
  - 스톨 소리가 남.
  - 화면에 `throttled`나 `WARNING ... clamped`가 반복됨.
- 런마다 끝나면 에이전트에게 알림 → 에이전트가 무결성 검사·채점 표를 보고함.

## 5. 일정 게이트

| 시각 | 게이트 | 통과 못 하면 |
|---|---|---|
| 11:30 | L1 판정 | 보정을 다시 하고 L1만으로 시연 준비함 |
| 12:30 | L2 판정 | L1 + 가림 OFF 동작만 시연함 |
| 13:30 | L3 판정 · 기능 동결 | 이후 코드 변경 없음, 동결 커밋을 기록함 |
| 14:00 | 리허설 | 시연 순서 L1 → L2 → L3 (→ L4) |

탐색 모드 (카메라 waypoint 좌/중/우) 는 L1 게이트를 통과한 뒤에만 착수함.
