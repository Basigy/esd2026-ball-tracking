# Handoff — YOLO 설치와 영상 비교 준비

**상태** 학생 검토 전 작업 인계임. **기록 시각** 2026-11-23 17:10 +0900

## 확정

- 학생이 부품 도착 전 영상 인식 소프트웨어 구현과 매 작업 형상관리·비공개 GitHub 기록을 지시함.
- 학생이 B 배치·CIWS 동작 및 외형 참고·YOLO 도입을 제안함. 발사부를 제외한 움직이는 카메라와 공통 2축·레이저 상대 2축 범위를 유지함.
- 학생 보유품은 Pi 3, MG90S 4개, 별도 Hitec 2개, PCA9685·카메라·레이저·목재·공임. 강의실 사진의 부품은 아직 수령으로 계산하지 않음.
- 영상 관측 명령 `python3 -m src.sensing.observe`와 HSV 기본 검출을 구현함. Mac의 합성 입력과 MJPG AVI 입력에서 모두 120장 중 공이 있는 100장 검출, 공이 없는 20장 미검출임.
- Mac에 YOLO26n을 설치하고 `python3 -m src.sensing.compare_detectors`로 HSV와 같은 사진·영상에서 확인함. 근접 사진 두 장은 둘 다 놓쳤고, 바닥 위 공 사진 한 장은 YOLO만 검출함.
- 공 중심 [px], 처리 시간, 설정, 버전과 가중치 해시를 기록함. Pi 3 설치와 실물 시험은 진행 전임.

## 미결

- 학생이 Pi 3 세부 모델·OS, 카메라 모델과 입력 방식, 프레임 호환, 어댑터 출력 정격을 확인함.
- 실물에 맞춘 검출 설정, Pi 3 처리 속도, 실제 영상의 YOLO·HSV 비교와 기구 검증은 미확인임. 최종 마감은 12월 15일 전후 잠정임.

## 다음 작업 시퀀스

1. pull과 git log로 다음 기기에서 같은 변경을 확인함.
2. 카메라 연결 후 해당 입력으로 영상을 읽고, 정지한 공과 공이 없는 장면의 미리보기·CSV를 확보함.
3. 실물 튜닝과 비교용 영상을 구분해 저장하고, 공 유무·중심을 사람이 표시함.
4. 동일 영상에서 HSV·YOLO의 오검출·미검출과 처리 시간을 비교함.
5. 프레임 호환, 전원 정격, 기구 흔들림은 부품을 받아 별도로 확인함. [실물 확인 항목](docs/hardware-plan.md)

## 기록

- [실행 안내](docs/vision-quickstart.md) · [소프트웨어 검증](logs/experiments/2026-11-23-vision-smoke.md)
- [YOLO 비교 실행](docs/yolo-quickstart.md) · [YOLO 검증](logs/experiments/2026-11-23-yolo-smoke.md)
- [강의실 부품 후보](docs/classroom-parts-2026-11-23.md) · [인식 비교 계획](docs/detector-evaluation-plan.md)
- [프롬프트와 작성 범위](docs/meeting-notes/2026-11-23-1649-vision-preparation.md) · [개발일지](docs/devlog/2026-11-23-vision.md)
