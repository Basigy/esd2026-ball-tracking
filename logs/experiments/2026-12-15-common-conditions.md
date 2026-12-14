# 2026-12-15 시연 실험 공통 조건 (L1~L4)

**작성**: 2026-12-14 22:36, 에이전트 (Claude Code · Opus 5.5) 초안 · **학생 승인**: 대기 · **실행 절차**: [docs/demo-runbook-2026-12-15.md](../../docs/demo-runbook-2026-12-15.md)

## 고정 조건 (모든 런에 같은 값, 실제 값은 `meta.json`·`demo.csv`에 남음)

- 코드: `~/esd-demo-1215`의 `SOURCE_REVISION` 한 값으로 L1~L4를 모두 돌림. 다르면 런을 무효로 표시함.
- 검출기: YOLO26n NCNN, `configs/pi3-first.json` (320 입력, confidence 0.25, threads 2, NMS IoU 0.45). 모델 sha256 3개는 `meta.json`에 기록됨.
- 카메라: 카메라 타워는 `head_*` home 틱에 고정함 (카메라 PID 없음). 영상 좌표는 320 px 폭 검출 영상 기준임.
- 레이저 타워: `configs/axis-limits.json`의 실측 한계 안. 램프 5틱/20 ms. 레이저는 이동 중 OFF, 도착 0.3 s 뒤 OFF 기준 프레임을 찍고 ON함. 누적 ON은 최대 5 s, 3 s OFF 뒤 예산이 회복됨.
- 보정: `configs/pointer-center.json` (5쌍 아핀, 같은 카메라 자세·같은 공 거리). 보정한 거리와 다른 깊이에는 적용하지 않음.
- 체류: `--dwell-s 4` (ON 예산 5 s보다 짧게 잡음).
- 표적 뒤 무광 차광판을 두고, 사람·눈높이 방향으로 조준하지 않음.

## 지표 정의

- **명중 (가정 — 학생 승인 전 확정 아님)**: ON 측정 프레임에서 OFF/ON 차분으로 찾은 레이저 점과 YOLO 공 중심 사이 거리 ≤ **0.5 × YOLO 공 반지름**. 테니스공 반지름 약 33 mm 기준으로 약 16 mm에 해당함 (px→mm 보정이 아닌 참고 환산).
- **ON 측정 프레임**: POINT 상태에서 레이저 ON 후 0.15 s 이상 지난 프레임 (`spot_measured=1`).
- **미관측**: ON 측정 프레임인데 점을 하나로 특정하지 못한 경우. 명중으로 세지 않고 따로 보고함. 명중률 분모에는 포함함.
- **명중률** = 명중 프레임 / ON 측정 프레임. 런마다 계산하고 런 간 mean ± sd로 보고함 (n ≥ 3).
- 처리 FPS·`proc_ms`·재획득 시간 (상실 → 다음 POINT 진입) 을 함께 보고함.
- 로그 무결성: `tools/check_demo_log.py` PASS 런만 채점함. VOID 런은 지우지 않고 표에 사유와 함께 남김. 가변 주기 로그이므로 `tools/check_log.py --rate`는 쓰지 않음 (AGENTS §8-C).

## 단계

- 각 시나리오의 첫 런은 탐색 (n=1) 이며 결론에 인용하지 않음. 첫 런이 판정 기준 아래면 남은 반복을 돌리지 않고 보고함 (AGENTS §4-2).
