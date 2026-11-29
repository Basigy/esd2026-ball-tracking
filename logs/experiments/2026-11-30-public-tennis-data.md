# 공개 테니스공 사진의 학습 보강

## 자료 확인

- Karan Jagtiani, Object Detection - Tennis Ball, Mendeley Data v2, 2021, DOI 10.17632/ppr8rdw98w.2. 저자가 직접 촬영한 라벨 사진 150장을 CC BY 4.0으로 공개함. 내려받은 압축 파일에서 PNG 150장과 YOLO 주석 150개를 확인함. [데이터셋](https://data.mendeley.com/datasets/ppr8rdw98w/2) · [라이선스](https://creativecommons.org/licenses/by/4.0/)
- Dryad의 스포츠공 자료는 YOLO 상자 주석을 제공함. 대응 영상은 별도 저장소에 있고 저자가 다른 라이선스를 명시함. 배경과 촬영 거리가 다른 경기 데이터의 후보로 기록함. [Dryad 주석과 대응 영상 안내](https://datadryad.org/dataset/doi:10.5061/dryad.3bk3j9m13)
- Roboflow Universe의 테니스공 검출 자료는 게시자가 CC BY 4.0으로 제공하며 원본형 버전과 증강 버전을 배포함. 촬영 출처와 프로젝트 구도에 맞는 표본을 확인한 후 학습에 고려함. [데이터 버전](https://universe.roboflow.com/tennisball-3eqxr/tennis-ball-detection-qaxae/dataset/1)

## 보강 시험 구성

2026-11-30 02:17 +0900에 실행함. 공개 자료에서 공 상자 크기와 위치가 맞는지 검사한 뒤, 비슷한 프레임을 줄이고 여러 배경과 크기가 포함되도록 21장을 눈으로 골랐음. PNG와 YOLO 좌표를 재사용하고 파일명에 출처를 나타내는 접두어를 붙였음. [선별 목록](mendeley-tennis-selected.csv)

- 기존 Pi 기반 학습 39장에 21장을 추가해 60장으로 구성함. 이전 보강 실험과 사전학습 가중치, NCNN 비교 전의 PyTorch 실행 조건, 320 입력, 배치 4, 앞 10개 레이어 동결, 검증 영상은 동일함. 배치 반복을 180회로 맞추려고 18 epoch 대신 12 epoch을 선택함. epoch 기반 스케줄과 데이터 비율도 달라져 공개 데이터의 효과를 단독으로 분리한 실험은 아님.
- 학생이 최근에 찍은 두 영상을 평가에 사용함. 두 영상의 프레임을 새 모델의 학습 자료와 학습 중 검증 자료에 포함하지 않았음. 모델에 대한 기존 검토용 입력을 다시 쓰는 탐색 비교이며 시연 현장의 확증은 별도 촬영에서 수행함.
- Mendeley 원본 ZIP SHA-256 `78a3d6b79f7006ec08827fc80501a49350f71e4209ed4c7d368e538b48d44e12`. 자료 표기와 선별 파일 목록을 Git에 기록함. 이미지와 모델은 로컬에 보관함.

## 이미 적용한 시간 절약 방법

- Pi 촬영 자료는 CVAT에서 정지 구간의 기준 상자 네 개로 114프레임을 보간함. 검토 상자 12개의 평균 겹침은 약 94%였음. 움직임과 가림 사이에는 추가 기준점과 검토가 필요함. [실제 CVAT 시험](2026-11-29-cvat-tennis-labels.md)
- 공개 데이터의 기존 라벨은 가져와 검토 후 재사용함. 새 촬영 자료는 놓친 공과 유사 물체 오검출 구간을 우선 사용함. 같은 장면을 반복해서 늘리기보다 다른 배경이나 물체의 사례를 확보함.
- 촬영 단위로 학습과 평가를 관리함. 이전 보강 시험에서 한 영상의 유사한 장면 13개를 추가했을 때 새 데이터의 오검출이 줄지 않았음. [음성 장면 보강 결과](2026-11-29-tennis-varied-video.md)

## 새 모델 결과

2026-11-30 02:19 +0900 평가를 완료함. Mac CPU의 PyTorch 경로를 사용함. 입력 320, 점수 0.25, IoU 0.50을 통일함. 촬영 영상의 [기존 검토 라벨과 기준 모델 결과](2026-11-29-tennis-demo-validation.md)를 사용함.

| 모델 | 움직이는 공 | 안정된 공 | 완전 가림 중 반응 | 공 없는 영상 오검출 |
|---|---:|---:|---:|---:|
| 기본 YOLO26n | 15/17 | 18/18 | 0/8 | 1/218 |
| 기존 전용 YOLO 음성 자료 보강 | 17/17 | 18/18 | 0/8 | 146/218 |
| 공개 사진 21장 보강 | 17/17 | 18/18 | 0/8 | 79/218 |

공개 자료를 추가한 설정에서 이전 전용 모델보다 오검출이 줄었음. 기본 YOLO26n은 현재 영상에서 오검출이 가장 적고 시연 기준으로 제안함. 공 없는 한 영상의 연속 프레임으로 집계함. 다른 물체나 배경에 대한 재현성과 Pi 속도는 별도 실물 검증으로 남김.

새 모델 best.pt 해시 `cab6413d5143085a98f1bb65caf913e2eb9b0d3fae77538fc501cf5233fa52fe`. 가중치는 `.local/train-runs/tennis-mendeley-pilot/weights/`에 보관함. 학습 프로그램 보고 시간은 0.021시간임. [비교 기록](mendeley-tennis-metrics.json)

## 재현

기존 음성 보강 데이터셋의 학습·검증 폴더를 복제하고 위 Mendeley 선별 목록의 PNG와 동명 YOLO 텍스트를 학습 폴더에 추가함. data.yaml의 루트 경로를 복제한 폴더로 변경함. 평가할 두 영상의 원본을 학습·검증 자료에서 제외하고 새 실행 이름을 사용함.

```bash
YOLO_CONFIG_DIR="$PWD/.local/ultralytics" MPLCONFIGDIR="$PWD/.local/matplotlib" \
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 \
  .venv-yolo/bin/yolo detect train cfg=configs/tennis-train-v1.yaml \
  data=.local/datasets/tennis-v3-public/data.yaml \
  project="$PWD/.local/train-runs" name=tennis-mendeley-pilot \
  epochs=12 freeze=10 patience=0 plots=False
```
