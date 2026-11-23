# Handoff — 연속 영상과 Pi 경량 실행 준비

**상태** 학생 검토 전 작업 인계임. **기록 시각** 2026-11-23 17:43 +0900

## 확정

- 학생이 부품 도착 전 영상 인식 소프트웨어 구현과 매 작업 형상관리·비공개 GitHub 기록을 지시함.
- 학생이 B 배치·CIWS 동작 및 외형 참고·YOLO 도입을 제안함. 발사부를 제외한 움직이는 카메라와 공통 2축·레이저 상대 2축 범위를 유지함.
- 학생 보유품은 Pi 3, MG90S 4개, 별도 Hitec 2개, PCA9685·카메라·레이저·목재·공임. 강의실 사진의 부품은 아직 수령으로 계산하지 않음.
- 영상 관측 명령 `python3 -m src.sensing.observe`와 HSV 기본 검출을 구현함. Mac의 합성 입력과 MJPG AVI 입력에서 모두 120장 중 공이 있는 100장 검출, 공이 없는 20장 미검출임.
- Mac에서 8가지 검출 설정을 비교함. 비교용 양성 12조건에서 YOLO26n과 NCNN 320은 각각 9건 검출, 음성 8조건에서는 오검출 0건임. 경기 영상에서 작은 공을 표시한 5프레임은 전부 놓침.
- 첫 Pi 시험 권고는 YOLO26n NCNN 320과 점수 0.25임. NCNN 모델은 Mac의 `.local/models/yolo26n_ncnn_model`에 준비함. 비교 명령으로 PyTorch와 NCNN 파일을 모두 실행할 수 있음. HSV는 기준선임.
- 순수 NCNN 경로는 Mac에서 180프레임의 검출 상태가 기존 경로와 같았고 중심 차이는 최대 0.28px임. 둥근 방해 물체의 오검출과 점수 기준 변경 시 흐린 공의 미검출을 기록함. Pi 3 실행은 진행 전임.
- [학생·Codex 할 일](docs/student-next-actions.md)에 촬영 3개, 수령 후 부품·Pi 확인과 역할별 완료 기준을 둠.
- [카메라 관측대 조립 순서](docs/camera-assembly.md)에 가조립, 목재 배치, 카메라 단독 시험, 서보 단독 시험 순서를 정리함. 사진이 포함된 9쪽 조립 PDF는 로컬에서 배포함. 실물 조립과 호환 판정은 미수행임.
- [조립 전 실행 안내](docs/vision-runbook.md)에 NCNN FP32 첫 시험 프로필, FP16 대안과 사전 확인 명령을 추가함. 모델 폴더에 파일 누락·손상이 없는지 확인한 뒤 첫 프레임 추론을 실행함. Pi 3 실물 결과는 아직 없음.
- [카메라 스트림 시연](docs/hands-free-demo.md)에 최신 프레임 처리, 수신·검출 로그, 입력 영상 저장 경로를 둠. 30 FPS 재생 모의 시험은 Mac에서 실행함. 학생은 시연 중 손으로 잡지 않는 고정 시나리오를 요청함. 실제 카메라 높이와 실물 속도는 미확인임.

## 미결

- 학생이 Pi 3 세부 모델·OS, 카메라 모델과 입력 방식, 프레임 호환, 어댑터 출력 정격을 확인함.
- 실물에 맞춘 검출 설정, Pi 3 처리 속도, 실제 영상의 YOLO·HSV 비교와 기구 검증은 미확인임. 최종 마감은 12월 15일 전후 잠정임.

## 다음 작업 시퀀스

1. pull과 git log로 다음 기기에서 같은 변경을 확인함.
2. 학생이 휴대폰 영상 3개를 준비하면 공 유무를 표시하고 HSV와 NCNN으로 가림·재등장·유사 물체를 비교함.
3. Pi 아키텍처·OS와 카메라 모델을 학생이 확인함. 실행 경로를 정하고 준비한 NCNN 파일로 녹화 영상 비교를 재현함.
4. 카메라 연결 후 실제 시연 영상의 오검출·미검출과 처리 시간을 확인하고 학생과 최종 방식을 선택함.
5. 프레임 호환, 전원 정격, 기구 흔들림은 부품을 받아 별도로 확인함. [실물 확인 항목](docs/hardware-plan.md)

## 기록

- [실행 안내](docs/vision-quickstart.md) · [소프트웨어 검증](logs/experiments/2026-11-23-vision-smoke.md)
- [YOLO 비교 실행](docs/yolo-quickstart.md) · [YOLO 검증](logs/experiments/2026-11-23-yolo-smoke.md)
- [검출기 선정 실험과 근거](logs/experiments/2026-11-23-detector-screening.md) · [개발일지](docs/devlog/2026-11-23-detector-selection.md)
- [강의실 부품 후보](docs/classroom-parts-2026-11-23.md) · [인식 비교 계획](docs/detector-evaluation-plan.md)
- [프롬프트와 작성 범위](docs/meeting-notes/2026-11-23-1649-vision-preparation.md) · [개발일지](docs/devlog/2026-11-23-vision.md)
