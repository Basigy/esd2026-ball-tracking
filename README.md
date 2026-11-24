# 움직이는 카메라로 테니스공 추적과 레이저 포인팅

공을 화면에서 찾는 데서 끝내지 않고, 카메라를 움직여 따라가며 실제 공에 레이저 점을 유지하는 임베디드 시스템을 제작함. 센서 → 판단 → 구동 → 결과 측정의 흐름을 직접 통합하고 검증하는 개인 기말 프로젝트임.

**현재 상태: 영상 입력과 공 검출 기본형 구현. Mac에서 합성 영상과 녹화 파일 경로를 검증함. Pi 3의 카메라와 실물 성능은 검증 전임.**

[원래 PDF와 현재 구현 대조](docs/readiness-audit.md): 실제 서보 추종·레이저 점 검출·B 네 축 통합은 아직 구현 또는 검증되지 않음. [정지·이동 재시험](logs/experiments/2026-11-23-readiness-audit.md)에서 정지 사진 미검출과 방해 물체 오검출을 재확인함. [시연의 주장과 증거](docs/demo-evidence-plan.md)를 분리함.

학생이 제안한 YOLO를 HSV와 SSDLite 등과 비교함. [실험 결과](logs/experiments/2026-11-23-detector-screening.md)에 성공·오검출·실패 조건을 정리함. Mac에서 준비한 YOLO26n NCNN 320을 첫 Pi 후보로 추천함. [재현과 실행 방법](docs/yolo-quickstart.md)

[지금 할 일 체크리스트](docs/student-next-actions.md)에 학생의 촬영·부품·Pi 확인과 에이전트의 분석 작업을 적음. [연속 영상 시험](logs/experiments/2026-11-23-continuous-preview.md)에 가벼운 NCNN 실행 경로와 방해 물체 오검출을 기록함.

[카메라 관측대 조립 순서](docs/camera-assembly.md)에 프레임을 맞춰보는 단계부터 목재 배치, 영상 확인, 한 축씩 시험하는 순서와 완료 기준을 둠.

[조립 전 실행과 문제 해결](docs/vision-runbook.md)에 첫 Pi용 프로필, FP16 시험 프로필, 모델 복사 검증과 영상 사전 확인 명령을 둠. [모델 설정 비교 결과](logs/experiments/2026-11-23-preassembly-tuning.md)와 [시제품 이미지 생성 기록](docs/prototype-concept.md)을 확인할 수 있음.

[손으로 받치지 않는 시연](docs/hands-free-demo.md)에 카메라 고정 높이 확인, 시연 단계와 입력 영상 저장 방법을 정리함. [입력 지연 모의 시험](logs/experiments/2026-11-23-camera-stream-simulation.md)에서 최신 프레임과 순서대로 쌓는 방식의 차이를 확인함.

## 처음 읽을 문서

1. [프로젝트를 쉽게 이해하기와 완성 일정](docs/project-guide.md)
2. [내가 만들고 싶은 이유 — 학생 검토 전 초안](docs/project-intent.md)
3. [설계 결정과 확인해야 할 부분](docs/decisions.md)
4. [부품 현황](docs/hardware-inventory.csv) · [성공 기준과 측정](docs/metrics.md)
5. [좌표와 제어 구조](docs/frames.md) · [현재 다음 작업](handoff.md)
6. [보유품 배정과 브래킷·구매 판단](docs/hardware-plan.md) · [인식 비교 계획](docs/detector-evaluation-plan.md)
7. [개발일지](docs/devlog/2026-11-20.md) · [별도 비공개 블로그형 문서](https://chatgpt.com/space/page_f5179418e5b881919361fd0dbbdad776)

8. [3D와 부족 부품 안내](docs/parts-visual-guide.md) · [공개 프로젝트에서 적용할 장점](docs/reference-practices.md)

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

프로젝트 규칙은 [AGENTS.md](AGENTS.md), AI 역할은 [AI 사용 기록](docs/ai-usage.md), 작업 과정은 [회의록](docs/meeting-notes/2026-11-20-1710-bootstrap.md)에 둠. 현재 비공개 저장소이며 교수님 접근 권한·공개 전환·제출은 별도 결정함.

과거 대화는 과거에 작성한 Git 이력으로 소급하지 않음. 학생이 실제로 검토한 항목만 검토 완료로 표시함. 프롬프트 원문과 AI가 다듬은 설명은 분리함.

## 출처와 라이선스

교수님 공식 [esd2026-starter](https://github.com/yongsoojoo/esd2026-starter)로 생성함. 가져온 기준 커밋은 `c0005ac18b2e5fe134a40a0b1cef4b6465d9daf8`임. [수업 지침](https://yongsoojoo.github.io/esd2026-agent-workflow/index.html)을 따름.

원 템플릿: Copyright (c) 2026 Yongsoo Joo. 원 템플릿 코드의 MIT 라이선스와 문서의 CC BY 4.0 고지를 보존함: [LICENSE](LICENSE), [LICENSE-docs](LICENSE-docs). 이 출처 표시는 학생의 실제 구현과 원 템플릿을 구분하기 위한 것임.
