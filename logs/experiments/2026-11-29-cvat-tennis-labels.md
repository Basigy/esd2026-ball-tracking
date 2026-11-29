# CVAT 테니스공 라벨 보간과 YOLO 내보내기

## 실행

2026-11-29 21:46 +0900에 시작함. 학생이 CVAT 활용과 추가 촬영 방향을 요청함. 이미 촬영한 tennis-varied의 검증된 박스 일부를 기준점으로 쓰고, CVAT 내보내기에서 기준점 사이의 박스를 비교함.

- 공식 CVAT Community v2.84.0 (a2faa79)과 같은 버전의 Python SDK로 맥에서 실행함. 서버 이미지의 ARM64 배포가 없어 Docker의 AMD64 호환 모드로 실행함. 웹 포트는 로컬 주소에만 연결함. [CVAT 설치 안내](https://docs.cvat.ai/docs/administration/community/basics/installation/)
- Pi H.264를 MP4에 재인코딩 없이 담음. OpenCV로 원본과 MP4의 293프레임 전체 픽셀과 순서가 같은지 확인함.
- 기존 [영상 주석](tennis-varied-review-labels.csv)의 가까운 정지 공 32·80번과 먼 정지 공 104·168번에 CVAT 기준 박스 4개를 등록함. 각 끝 다음 프레임은 밖으로 표시함. 움직임과 흐림이 있는 기존 라벨 8개는 개별 박스로 등록함. CVAT에서 등록된 트랙 2개와 개별 박스 8개를 읽어 확인함. [Track 모드](https://github.com/cvat-ai/cvat/blob/v2.84.0/site/content/en/docs/annotation/manual-annotation/modes/track-mode-basics.md)
- CVAT에서 Ultralytics YOLO Detection 1.0 형식으로 이미지 제외 내보내기를 완료함. 작업 ID는 로컬 서버의 1번임. [YOLO 내보내기 형식](https://docs.cvat.ai/docs/dataset_management/formats/format-yolo-ultralytics/)

## 검증 결과

2026-11-29 21:53 +0900 기록함. YOLO ZIP의 박스 122개를 읽음. 정지 구간 114개와 별도 표시한 이동 구간 8개가 예상한 프레임 번호에 있었음. 기준점 사이에 있던 기존 검토 박스 12개와 비교한 IoU 평균은 0.940, 최솟값은 0.884임. 검증은 같은 촬영의 짧은 정지 구간에 한정함. [프레임별 검증 결과](cvat-tennis-interpolation.json)

공이 굴러가거나 잠깐 가려지는 구간은 중간 박스를 직접 확인함. 이 작업의 비어 있는 라벨에는 공의 유무를 확인하지 않은 프레임도 있음. 학습 세트에는 공이 있는 보간 프레임과 사람이 공이 없음을 확인한 음성 장면만 골라 넣음. 보간으로 만든 박스는 이번 영상의 검토용이며 이 투입분으로 다시 학습하지 않았음.

원본, 변환 영상, 로컬 계정과 ZIP은 Git 제외 경로 `.local/cvat-pilot/`에 보관함. 프레임 번호와 비교 수치만 기록함.
