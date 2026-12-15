# 움직이는 카메라로 테니스공 추적과 레이저 포인팅

공을 화면에서 찾는 데서 끝내지 않고, 카메라를 움직여 따라가며 실제 공에 레이저 점을 유지하는 임베디드 시스템을 제작함. 센서 → 판단 → 구동 → 결과 측정의 흐름을 직접 통합하고 검증하는 개인 기말 프로젝트임.

## 프로젝트는 어디까지 왔는가

**2026-12-15 최종 시연 완료.** 학생이 연습한 시나리오대로 시연이 진행되었다고 보고함. 시연 코드는 태그 [`final-demo-2026-12-15`](https://github.com/Basigy/esd2026-ball-tracking/releases/tag/final-demo-2026-12-15) (`711de5d`) 임.

- **인식**: Pi 3 카메라 영상에서 YOLO26n (NCNN) 으로 테니스공을 검출하고, 약한 검출은 공의 연두색으로 확인·보충함.
- **판단**: 공 위치를 바닥 지도 포인터와 깊이 항 ridge 회귀 포인터로 레이저 각으로 바꿈. 확인된 명중을 표본으로 온라인 학습함. 레이저 OFF/ON 차분으로 실제 점을 찾아 공 중심까지 보정함.
- **제어**: PCA9685로 카메라 타워 (2축) 와 레이저 타워 (2축) 를 구동함. 화면 밖 공은 카메라 자세를 바꿔 찾고, 굴러가는 공은 레이저를 켠 채 따라감. 레이저는 interlock (ARM, 연속 ON 상한, 저전압 처리) 뒤에 둠.

| # | 시나리오 | 리허설 결과 (각 1회 탐색, 오차 = 점~공 중심 / 공 반지름) |
|---|---|---|
| 1 | 화면 안 공 + 가림 | 명중 11/11, 최종 0.17 |
| 2 | 왼쪽 화면 밖 공 | 명중 9/9, 최종 0.09 |
| 3 | 두 공 A→B (둘 다 화면 안) | B 0.24 명중, A 0.52에서 시간 종료 → 명중 확인까지 기다리도록 고침 (고친 뒤 재확인 안 함) |
| 4 | 두 공 A→B (하나는 화면 밖) | A 0.08, B 0.19 |
| 5 | 굴리기 + 카메라 따라가기 | 굴림 5회 모두 레이저 ON 추종, 최종 0.35–0.41 |
| 6 | 사물 옆 공 (위치 바꾸기) | 명중 19/22 |
| 7 | 먼 공 (반지름 7.2 px) | 2.19 → 0.25 |

반복 확증 (n ≥ 3) 은 하지 않았으므로 위 값은 리허설 1회 값임. 실행 명령은 [시연 명령 정리](docs/demo-commands-2026-12-15.md), 과정은 [시연 당일 회의록](docs/meeting-notes/2026-12-15-0141-demo-day.md) 에 있음.

## 처음 읽을 문서

1. [프로젝트를 쉽게 이해하기와 완성 일정](docs/project-guide.md)
2. [내가 만들고 싶은 이유 — 학생 검토 전 초안](docs/project-intent.md)
3. [설계 결정과 확인해야 할 부분](docs/decisions.md)
4. [부품 현황](docs/hardware-inventory.csv) · [성공 기준과 측정](docs/metrics.md)
5. [좌표와 제어 구조](docs/frames.md) · [현재 다음 작업](handoff.md)
6. [보유품 배정과 브래킷·구매 판단](docs/hardware-plan.md) · [인식 비교 계획](docs/detector-evaluation-plan.md)
7. [개발일지](docs/devlog/2026-11-20.md) · [별도 비공개 블로그형 문서](https://chatgpt.com/space/page_f5179418e5b881919361fd0dbbdad776)
8. [3D와 부족 부품 안내](docs/parts-visual-guide.md) · [공개 프로젝트에서 적용할 장점](docs/reference-practices.md)
9. [학생과 Codex의 할 일](docs/student-next-actions.md) · [카메라 관측대 조립](docs/camera-assembly.md) · [작업대 시연](docs/hands-free-demo.md)

[2026-11-24 B 구조 평가](docs/b-structure-feasibility.md): 학생이 PDF 과제만 수행한다고 명확히 함. 축 구성의 가능성과 9개 가정 조건의 정적 하중을 검토함. 광학 정확도나 실제 구동을 검증한 결과는 아님.

## 현재 설계

[B 배치 제작·시연 기준안](docs/b-build-and-demo.md)에 전체 조립 순서와 각 단계의 완료 기준, 학생 시연 초안, 채점 근거를 정리함.

- 지급 카메라와 현재 보유 Pi 3·PCA9685부터 평가함. Pi 4는 이전 계획이며 보유품으로 확인되지 않음.
- B 배치: 공통 팬틸트 2축 + 레이저 전용 상대 팬틸트 2축, 서보 총 4개를 계획함.
- 카메라는 공을 따라 움직임. 레이저 조절부는 카메라 가까이에서 남은 포인팅 오차를 보정함.
- Pi와 제어·전원부는 목재 베이스에 고정함.
- 인식은 경량 YOLO와 OpenCV 조합을 후보로 하되, 실제 보드에서 지연·검출 성능을 측정해 채택함.
- 발사부는 현재 프로젝트 범위에서 제외함.

## 학생의 제안과 완성 목표

B 배치, CIWS의 움직임·외형을 참고하는 방향, YOLO 도입은 학생이 먼저 제안함. 학생의 문제의식과 설계 판단을 중심으로 개발 과정을 기록함. 비용 최소화보다 성능·시연 완성도·설계 근거를 우선하며, 보유품을 평가한 뒤 부족한 부분에 투자함. 네 축의 수 자체보다 독립 보정의 효과와 반복 시연 결과로 설명함.

## 개발 순서

환경·부품 확인 → 카메라 관측과 로그 → 열린 루프 방향 확인 → 카메라 추적 → 레이저 보정 → 정지·이동·던진 공 검증 → 개선 비교 → 최종 시연·보고서.

각 단계는 계획 승인 후 진행함. 서보·레이저의 실제 구동은 장치 옆 학생이 수행함. 레이저 출력 시험은 LED로 먼저 검증함.

## 지금 실행 가능한 것

[부품 없이 공 검출 실행하기](docs/vision-quickstart.md)에서 가상환경 설치, 합성 영상과 녹화 파일 분석, Pi 카메라 연결 명령을 확인할 수 있음. [합성 입력 검증 기록](logs/experiments/2026-11-23-vision-smoke.md)에 조건과 결과를 남김.

교수님 starter의 기록 도구와 현재 자동 검사는 아래 명령으로 확인함. 전체 자동 검사에는 공 검출용 OpenCV 설치가 필요함.

```bash
python3 tools/check_log.py --help
python3 tools/prompt_stats.py --help
python3 -m unittest discover -s tests -v
```

합성 로그의 정상·누락 사례와 미설정 하드웨어 차단을 검사함. 이 소프트웨어 검사는 실물 추적 성능 검증이 아님. `hw/limits.py`의 예제 수치를 제거했고, 장치 확인 전에는 사용할 한계를 반환하지 않도록 둠.

구동 명령은 실물 확인 후 별도로 검증함. 예전 3D 모형을 현재 B 배치의 제작용 도면으로 간주하지 않음.

## 기록과 GitHub

[교수님 지침 기준 점검](docs/workflow-review.md)에 현재 기록의 상태, 보완한 프롬프트 집계, 남은 실물·학생 검토 항목을 정리함.

아래 세 명령은 저장소의 Python 소스와 합성 주석만으로 실행 가능함. 카메라 관측 및 YOLO 재현에는 [별도의 영상과 모델 데이터](docs/vision-runbook.md)가 필요함.

```bash
python3 tools/prompt_stats.py
python3 -m tools.camera_axis_bench --out logs/raw/camera-axis-replay
python3 -m tools.score_stationary_spot tests/fixtures/stationary-spot-synthetic.csv --central-fraction 0.25
```

프로젝트 규칙은 [AGENTS.md](AGENTS.md), AI 역할은 [AI 사용 기록](docs/ai-usage.md), 작업 과정은 [회의록](docs/meeting-notes/2026-11-20-1710-bootstrap.md)에 둠. 학생 지시로 2026-12-15 시연 후 공개 저장소로 전환함.

과거 대화는 과거에 작성한 Git 이력으로 소급하지 않음. 학생이 실제로 검토한 항목만 검토 완료로 표시함. 프롬프트 원문과 AI가 다듬은 설명은 분리함.

## 출처와 라이선스

교수님 공식 [esd2026-starter](https://github.com/yongsoojoo/esd2026-starter)로 생성함. 가져온 기준 커밋은 `c0005ac18b2e5fe134a40a0b1cef4b6465d9daf8`임. [수업 지침](https://yongsoojoo.github.io/esd2026-agent-workflow/index.html)을 따름.

원 템플릿: Copyright (c) 2026 Yongsoo Joo. 원 템플릿 코드의 MIT 라이선스와 문서의 CC BY 4.0 고지를 보존함: [LICENSE](LICENSE), [LICENSE-docs](LICENSE-docs). 이 출처 표시는 학생의 실제 구현과 원 템플릿을 구분하기 위한 것임.
