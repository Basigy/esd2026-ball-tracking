# Handoff — 시연 전날: 파이프라인 완성, 실물 측정 대기

**기록 시각** 2026-12-14 22:38 +0900 · **시연** 2026-12-15 15:00 (최종 마감) · **회의록** [2026-12-14-2216](docs/meeting-notes/2026-12-14-2216-demo-pipeline.md) · **실행 절차** [demo-runbook](docs/demo-runbook-2026-12-15.md)

## 확정 (재론 불요)

- 카메라 타워 (CH2·CH3) 는 home에 고정하고, 레이저 타워 (CH0·CH1) 가 추적함. ROS와 카메라 PID는 하지 않음. 검출기는 YOLO26n NCNN (`configs/pi3-first.json`) — 학생 결정.
- 레이저 운용: 이동 중 OFF → 도착 후 0.3 s에 OFF 기준 프레임 → ON → 상실 시 즉시 OFF. 명중은 OFF/ON 차분으로 찾은 레이저 점과 YOLO 공 중심의 거리로 판정함.
- 한계: 외곽 상수 (205–492틱, 상한은 22:58 학생 승인으로 410에서 넓힘, 램프 5틱/20 ms, 레이저 ON 5 s·쿨다운 3 s, throttle 현재 비트 0xF) 는 `hw/limits.py`에 둠. 축별 실측값은 `configs/axis-limits.json`에 둠 (측정 진행 중: laser_pan CH0, `+` = 왼쪽, 정면 약 400, 오른쪽 끝 297 — 학생 관찰) — 학생 승인.
- Pi 작업 폴더는 `~/esd-demo-1215` (기존 `~/esd-pi3-check`는 유지하고 venv만 빌려 씀). Mac → Pi는 `tools/sync_to_pi.sh` (커밋된 HEAD만, Pi의 실측 config는 보존), Pi → Mac은 `tools/pull_from_pi.sh`.
- 코드: `src/control/` (targets · demo_machine · demo_run), `hw/` (limits · pca9685 · laser), `tools/` (axis_limit_probe · calib_capture · make_baseline_pointer · check_demo_log · score_demo_runs · pi_check). Mac `.venv`와 Pi (`c6de360` 동기화) 에서 시험 93개 모두 OK.
- Pi 점검 결과: 모듈·모델 sha256·카메라 imx708 정상. `get_throttled=0x50000` (부팅 후 저전압 이력 있음, 현재 0).
- 명중 = 레이저 점이 YOLO 공 중심에서 0.5 × 공 반지름 이내. 게이트 = 명중률 ≥ 0.8, 미관측 ≤ 0.2, n ≥ 3 — 학생 승인 (22:44 기록, [metrics](docs/metrics.md)).
- 사전등재: [공통](logs/experiments/2026-12-15-common-conditions.md) · L1~L4 파일 (`logs/experiments/2026-12-15-L*.md`).

## 미결 (결정할 사람)

- GPIO17 레이저 전류 미측정 — 학생이 측정함 (> 16 mA면 직결 중단).
- 카메라 틸트 정면이 205틱 밖이면 외곽 상수를 바꿔야 함 — 학생 승인 대상 (AGENTS §3-2).
- 탐색 모드 (카메라 waypoint) 는 L1 게이트 통과 후에만 착수함. 아직 미구현임.

## 다음 작업 시퀀스

1. 에이전트: `git pull` 후 `bash tools/sync_to_pi.sh` → `ssh labpi 'cd ~/esd-demo-1215 && bash tools/pi_check.sh'`로 최신 리비전을 확인함.
2. 학생: 실행 절차 1장 (멀티미터 전류) → 2장 (4축 `axis_limit_probe`, 팬/틸트 대응 확인) → 3장 (`calib_capture --pose center`, `make_baseline_pointer`).
3. 에이전트: `tools/pull_from_pi.sh`로 한계·포인터·로그를 가져와 커밋함 (`hw:` / `exp:`). 보정 잔차를 보고함.
4. 학생: L1 baseline 3회 + 보정 3회 → 에이전트가 `check_demo_log`·`score_demo_runs`로 표와 판정을 보고함 (11:30 게이트).
5. 같은 방식으로 L2 (12:30) → L3 (13:30, 기능 동결) → 14:00 리허설. L4는 여유가 있을 때만 함.
6. 결과 보고가 승인되면 사전등재 2·3절, 회의록, ai-usage, retrospective 학생 성찰란 안내를 갱신함.
