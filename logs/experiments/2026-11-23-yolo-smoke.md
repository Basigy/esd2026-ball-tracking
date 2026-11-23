# YOLO 설치와 녹화 입력 비교 기능 확인

## 실행 전 계획

- Mac 전용 환경에 Ultralytics와 공식 YOLO26n 사전 학습 가중치를 준비함. CPU, 모델 입력 320, confidence 0.25로 실행함.
- [CC0 테니스공 사진](https://commons.wikimedia.org/wiki/File:Tennis_ball_closeup.jpg)의 실제 공과 공이 없는 단색 장면을 사용함. 같은 디코딩 프레임을 두 방식에 전달함.
- 사진 1장과 실제 사진·공 없는 장면을 번갈아 담은 짧은 AVI에서 프레임 수, YOLO 공 후보 및 좌표 유무, 실행 설정과 가중치 식별값 기록을 확인함.
- 공개 사진은 설치와 추론 경로 점검용임. 채택을 결정하는 정확도 평가는 우리 촬영 조건에서 별도로 진행함.

## 결과와 추가 확인

Mac arm64, Python 3.12.10, Ultralytics 8.4.216, PyTorch 2.15.0, OpenCV 5.1.0에서 실행함. 가중치는 [Ultralytics 공식 릴리스](https://github.com/ultralytics/assets/releases/tag/v8.4.0)의 `yolo26n.pt`이며 SHA-256은 `9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef`임. 가중치와 원본 사진은 로컬에서만 보관함.

| 입력 | 공이 있는 프레임 / 전체 | HSV 검출 | YOLO 검출 | 관찰 |
|---|---:|---:|---:|---|
| 첫 테니스공 근접 사진 | 1 / 1 | 0 | 0 | 두 방식 모두 미검출함. |
| 첫 사진·단색 장면 교대 AVI | 2 / 4 | 0 | 0 | 그림이 비는 프레임에서 좌표는 비었으나 양성 프레임도 놓쳐 양성 검증은 실패함. |
| 다른 테니스공 근접 사진 | 1 / 1 | 0 | 0 | 두 방식 모두 미검출함. |
| 바닥 위 테니스공 사진 | 1 / 1 | 0 | 1 | 상자가 실제 공을 둘러쌈. YOLO confidence 0.8286임. |
| 바닥 사진·단색 장면 교대 AVI | 2 / 4 | 0 | 2 | YOLO 출력이 1, 0, 1, 0으로 바뀜. 미검출 좌표는 비어 있고 프레임 번호와 가중치 해시를 검증함. |

첫 사진 실패 뒤에도 가중치, 320 입력과 0.25 기준을 고정하고 다른 구도를 추가함. 근접 사진을 놓친 원인은 분리 측정하지 않음. AVI의 반복 사진은 코드 확인용이며 독립 장면이나 실제 카메라 성능 표본으로 세지 않음. 기존 자동 검사 5개도 통과함.

사진 출처는 [Tennis ball closeup.jpg, Miscellaneous contributor, CC0](https://commons.wikimedia.org/wiki/File:Tennis_ball_closeup.jpg), [Tennis ball 01.jpg, Fcb981, CC BY 2.5](https://commons.wikimedia.org/wiki/File:Tennis_ball_01.jpg), [Tennis ball on ground.jpg, Santeri Viinamäki, CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Tennis_ball_on_ground.jpg)임. 결과 미리보기는 크기를 줄이고 검출 상자를 표시한 파생 이미지이며 원본 사진의 라이선스를 따름.
