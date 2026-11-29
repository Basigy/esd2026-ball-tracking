# 테니스공 새 촬영에서의 검출과 학습 보강

## 평가 조건

2026-11-29 21:40 +0900 기존 후보와 새 촬영의 비교를 시작함. 학생이 공 있는 영상과 공 없이 비슷한 색 물체를 보여 준 영상을 촬영함. 1280 × 720 원본에서 각각 293·218프레임을 읽음. 공 있는 영상은 색상 초안과 눈으로 공 위치를 확인한 [24개 표본](tennis-varied-review-labels.csv), 공 없는 영상은 218프레임 전부를 평가함. 표본은 가까운 정지 공 7개, 먼 정지 공 9개, 이동·흐림·일부 손 가림 8개임. Mac CPU, 점수 0.25와 IoU 0.50을 사용함.

## 결과와 판단

2026-11-29 21:44 +0900 보강 학습과 비교를 완료함.

| 설정 | 가까운 공 | 먼 공 | 움직이는 공 | 공 없는 영상 오검출 |
|---|---:|---:|---:|---:|
| 기본 YOLO26n 320 | 7/7 | 9/9 | 0/8 | 110/218 |
| 기본 YOLO11n 320 | 6/7 | 9/9 | 0/8 | 1/218 |
| 1차 전용 YOLO 320 | 7/7 | 9/9 | 8/8 | 156/218 |
| 기본 YOLO26n 640 | 7/7 | 9/9 | 4/8 | 0/218 |
| 공 없는 장면 13장을 보강한 전용 YOLO 320 | 7/7 | 9/9 | 8/8 | 155/218 (학습 자료와 같은 영상) |

- 640 입력은 기본 모델의 같은 영상 진단에서 오검출이 줄고 움직이는 공 검출이 늘었음. 시연 장소의 새 영상과 Pi 3 속도로 확인해 채택을 결정함. 320과 640은 같은 모델의 입력 크기를 바꾼 조건임.
- 2026-11-29 21:41 +0900 1차 학습에서 쓴 26장에 공 없는 대표 장면 13장을 추가하고 YOLO26n 사전학습 가중치에서 다시 18 epoch 학습함. 기존 검증 5장과 나머지 학습 설정을 유지함. 별도 공개 사진의 공 검출 1/3·오검출 2/2로 1차 모델과 동일했음. 공 없는 영상의 155/218은 일부 프레임이 학습에 들어간 영상에서의 진단 수치임. 이 보강안의 오검출 개선 근거는 확보하지 못함.
- 두 촬영에서 얻은 프레임의 반복 결과임. 실제 시연 장소와 새 음성 촬영의 일반화, Pi 3의 처리 속도는 미측정임. [프레임 수와 파일 해시](tennis-varied-video-metrics.json)

## 장면을 골라 학습하는 방법

- 0번과 48번의 공 없는 프레임을 넣고, 이후 16프레임 구간마다 오검출 후보가 겹친 대표 장면 하나를 우선 선택함. 선정한 13개를 [기록](tennis-negative-selection.csv)함. 이 영상에서는 연속 프레임이 유사하여 다른 물건·거리·배경의 별도 촬영이 필요함.
- 박스 라벨 양이 커지면 CVAT의 Track 모드에서 위치가 달라지는 몇 프레임에 박스를 표시하고 사이 프레임을 보간한 뒤 가림·이탈 구간을 검토함. Ultralytics YOLO Detection 형식으로 내보냄. [CVAT Track 모드](https://github.com/cvat-ai/cvat/blob/develop/site/content/en/docs/annotation/manual-annotation/modes/track-mode-basics.md) · [CVAT YOLO 형식](https://docs.cvat.ai/docs/dataset_management/formats/format-yolo-ultralytics/)
- 다른 촬영이 많아져 육안 선별이 길어질 때는 FiftyOne Brain의 유사 이미지 검색을 후보로 검토함. 두 외부 도구는 기능을 검토했으며 이번 실행은 로컬에서 기존 도구와 CSV를 사용함. [FiftyOne Brain 플러그인](https://github.com/voxel51/fiftyone-plugins/blob/main/plugins/brain/README.md)
- 원본·이미지·가중치는 로컬에 보관함. `.local/train-runs/tennis-hard-negatives/`에 체크포인트·로그·진단 CSV가 있음. 1차와 같은 설정에서 데이터 YAML만 `.local/datasets/tennis-v2-negatives/data.yaml`로 바꾸고 학습 이름을 `tennis-hard-negatives`로 지정함.
