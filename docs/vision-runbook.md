# 영상 인식 실험과 오류 해결

## 첫 시험 명령

저장소 루트에서 사용함. 두 프로필에 현재 확보한 변환 모델의 파일 해시를 적어 두었음. 모델 폴더를 다른 기기에 옮길 때 세 파일 `model.ncnn.param`, `model.ncnn.bin`, `metadata.yaml`을 함께 복사함. Mac에서 준비한 가상환경과 Pi의 패키지는 별도로 관리함.

```bash
.venv-ncnn/bin/python -m src.sensing.compare_detectors \
  --profile configs/pi3-first.json --video "테니스공.mp4" --preflight

.venv-ncnn/bin/python -m src.sensing.compare_detectors \
  --profile configs/pi3-first.json --video "테니스공.mp4" --out logs/raw/pi-test-01
```

사전 확인은 해시를 검증하고 첫 프레임을 실제로 읽어 추론함. 첫 장에 공이 없으면 `first_frame_detected: false`가 정상임. 본시험은 새 출력 경로에 CSV와 미리보기를 기록함. `summary.json`의 `status: complete`가 정상 종료 기준임. 적용된 설정과 버전, 입력 파일과 모델의 해시를 요약에 남김.

## Pi 3에서 320과 640 파일 입력 비교

Mac에서 만든 NCNN 모델 묶음을 Pi로 복사한 뒤 저장소 루트에서 풂. 묶음은 각 프로필의 경로에 해당하는 매개변수·가중치·메타데이터를 포함함. 아래 명령은 Pi 홈에 촬영 영상이 있고, `.venv-ncnn`에서 순수 NCNN 명령을 사용할 수 있을 때 실행함.

```bash
unzip -n ~/pi3-yolo26n-320-640.zip
for size in 320 640; do
  case "$size" in
    320) profile=configs/pi3-first.json ;;
    640) profile=configs/pi3-input-640.json ;;
  esac
  for clip in tennis-demo-motion tennis-demo-empty; do
    .venv-ncnn/bin/python -m src.sensing.compare_detectors \
      --profile "$profile" --video "$HOME/$clip.h264" --out "logs/raw/pi-$size-$clip" || break
  done
done
```

영상 파일, 프로필과 스레드 수를 맞춰 비교함. CSV에는 모델 앞단에서 사용한 프레임 폭과 프레임별 추론 시간이 있음. 파일 재생 수치는 Pi 카메라의 실시간 처리나 서보 응답 검증과 구분함.

기본 프로필은 320 FP32, 점수 0.25, 스레드 2임. `--threads 1`처럼 명령으로 설정을 덮어쓸 수 있음. NCNN 입력 크기는 내보낼 때 고정함. 모델을 다시 내보내면 메타데이터 생성 시각까지 달라질 수 있으므로, 원본 체크포인트와 변환 옵션을 확인하고 새 해시를 담은 프로필을 별도 버전으로 남김. [NCNN 공식 안내](https://docs.ultralytics.com/integrations/ncnn/)

Pi로 옮기기 전에 Mac에서 계속 시험하려면 `테니스공.mp4` 대신 `logs/raw/continuous-fixture/continuous.avi`를 지정함. 후보 FP16 변환을 비교할 때는 `configs/ncnn-fp16-trial.json`을 지정하고 별도 출력 폴더를 사용함. 원본 영상과 모델 파일은 Git 경로에 올리지 않음. [실험 기준 및 측정](../logs/experiments/2026-11-23-preassembly-tuning.md)

오류를 바로 찾을 때는 `python3 -m tools.vision_help "Model checksum differs"`처럼 검색함. 이 명령은 아래 기록에서 일치하는 항목과 출처를 출력함. 네트워크나 언어 모델 호출 없이 실행됨.

## 모델 복사나 해시 불일치
검색어: Model file missing | Model checksum differs | Model files do not match | 가중치 | 해시 | 잘림

프로필이 가리키는 모델 폴더와 FP32·FP16 종류를 먼저 확인함. 일치하는 폴더 전체를 다시 복사하고 사전 확인을 다시 실행함. 가중치 해시가 다른 상태에서 기존 프로필 값을 수정해 검사를 넘기지 않음. 같은 모델의 위치만 바꿀 때는 `--weights`에 복사한 폴더를 지정할 수 있음.

[모델 파일 구성](https://docs.ultralytics.com/integrations/ncnn/)

## 입력 크기나 라이브러리 불일치
검색어: matching --imgsz | fixed at export | requirements-ncnn | No module named | 입력 크기 | 모듈 없음

320으로 변환한 모델은 `--imgsz 320`으로 실행함. 크기 비교는 다시 내보낸 별도 모델로 진행함. 순수 NCNN은 `.venv-ncnn/bin/python`과 `requirements-ncnn.txt`를 사용함. Pi에서 패키지 설치가 실패하면 OS, 사용자 환경 비트수, Python 버전과 오류를 남기고 설치 경로를 결정함.

[영상 실행 안내](yolo-quickstart.md)

## 첫 영상 프레임을 못 읽음
검색어: Cannot open the video | No frames were decoded | Cannot decode the image | codec | 영상 안 열림 | 파일 안 열려 | 프레임 없음

파일이 지정한 위치에 있고 끝까지 전송됐는지 확인함. 공백이 있는 경로는 따옴표로 묶음. Mac에서 확인된 MJPG AVI나 원본 휴대폰 파일을 입력으로 다시 확인함. 카메라에서 영상을 받는 경로는 카메라 관측 안내에 따라 별도로 확인함.

[카메라와 영상 입력](vision-quickstart.md)

## 이미 출력 폴더가 있거나 중간에 멈춤
검색어: Output directory already exists | File exists | summary.json | 출력 폴더 | 결과 저장 | 덮어쓰기

실험마다 새로운 `--out` 경로를 사용함. 기존 CSV와 설정은 보존함. 요약의 `status: complete`가 없으면 같은 입력으로 새 폴더에 다시 실행하고 처음 멈춘 오류를 함께 기록함.

## 공이 없는데 검출하거나 흔들리는 공을 놓침
검색어: 오검출 | 미검출 | 못 잡 | 흐림 | motion blur | false positive | 가림 | 유사 물체

실험 영상에 공 유무를 사람이 표시하고 실제 공과 유사 물체를 각각 세어 비교함. 정지, 가림 후 재등장, 흐림을 분리함. 점수만 높이는 방식은 기존 합성 영상에서 방해 물체를 걸렀지만 흐린 공도 놓침. 새 설정은 별도 촬영 영상으로 확인함.

[연속 영상 검증](../logs/experiments/2026-11-23-continuous-preview.md)
