# 공개 프로젝트에서 적용할 장점

학생이 유명하거나 많은 관심을 받은 공개 프로젝트의 구조·형태·형상관리 장점을 찾아 적용하자고 제안함. B 배치와 이동 카메라·레이저 상대 보정이라는 학생의 구상을 유지하면서 참고함. 2026-11-20 확인 기준이며 스타 수는 GitHub가 표시한 반올림 수치임. 인지도와 우리 부품에서의 성능을 구분함.

## 2026-11-24 학생이 보낸 릴스 검토

Chrome에서 학생이 보낸 [릴스](https://www.instagram.com/reels/DgFLYQWo3nH/)의 전체 캡션과 화면을 확인함. 캡션은 풍선을 터뜨리는 시제품과 제작 자료 5개 STL·8개 문서로 구성된 유료 묶음을 소개함. 해당 캡션에서 공개 GitHub 주소는 확인되지 않음. 보이는 화면은 영상 처리 표시와 실제 장치의 작업대 모습을 두 화면으로 보여 주고, 카메라와 모델 FPS를 따로 표시함. 캡션의 성능 주장은 독립 검증된 결과로 쓰지 않음.

우리 쪽에 적용할 참조는 **시연의 화면 구성**임. 같은 장면에서 지급 카메라 영상의 공 검출 상태와 외부 카메라의 장치 움직임을 함께 보여 주고, 실제 Pi에서 얻은 입력 FPS와 처리 FPS를 구별함. 현재 받침 주문은 릴스로 결정하지 않음. 화면에 나온 외형만으로 베어링이나 혼 규격을 판정할 수 없어 강의실 키트 확인과 [기존 구매 기준](pan-base-parts.md)을 사용함. 기구 자료는 [Adafruit의 카메라 팬틸트 조립 가이드](https://learn.adafruit.com/mini-pan-tilt-kit-assembly?view=all)와 [ServoCity의 베어링 지지 구조 문서](https://www.servocity.com/content/user_manuals/3208-0003-XXXX-assembly_instructions.pdf)를 우선함.

## 참고 대상과 우리에게 맞춘 적용

| 참고 대상 | 원본에서 확인한 점 | 우리에게 적용할 것 | 그대로 가져오지 않을 것 |
|---|---|---|---|
| [Hugging Face LeRobot](https://github.com/huggingface/lerobot), 약 29.0k stars | src·tests·benchmarks·docs 분리, 기여 지침에서 검사·시험·PR 템플릿 안내 | 구현·시험·설명 분리, 변경마다 문제·근거·확인 결과 기록 | 대규모 학습 스택·GPU 시험·팀 리뷰 인원 요구 |
| [LeRobot SO-101 문서](https://huggingface.co/docs/lerobot/so101) | 조립·모터 설정 뒤 별도 보정 단계 제공 | 기구 완성 직후 축 방향·기준 위치·카메라 관계를 확인하는 보정 단계를 명시 | 피드백 서보의 자동 보정 명령을 MG90S에 복사하지 않음 |
| [DonkeyCar](https://github.com/autorope/donkeycar), 약 3.5k stars | 입력과 출력을 가진 parts를 순서대로 실행하는 구조 | 카메라·검출·추적·제어·구동·기록의 경계 정의 | 자동차 제어 코드·운전 모델을 설치하지 않음 |
| [Ultralytics](https://github.com/ultralytics/ultralytics), 약 63.6k stars | 실행 형식별 속도·정확도를 함께 평가하는 benchmark 안내 | 동일 영상·실제 Pi에서 인식 정확도와 지연을 함께 기록 | 다른 보드의 수치를 우리 성능으로 전용하지 않음 |
| [ServoCity SPT100](https://www.servocity.com/spt100-pan-tilt-kit/) | 표준 서보를 넣는 카메라·센서용 팬틸트 기구 | 받침판·상하 지지 틀·서보 장착면의 형태 참고 | 보유 MG90S에 호환된다고 확정하거나 제품을 주문하지 않음 |
| [Adafruit 소형 팬틸트](https://www.adafruit.com/product/1968) | 모터 없는 프레임·체결품 구성. 금속기어 9g 서보 호환 제한을 명시 | 이미 있는 모터에 맞는 프레임만 확보하는 접근 | 이 제품을 MG90S 호환 구매품으로 추천하지 않음 |

구체적인 문서 근거: [LeRobot 기여 지침](https://github.com/huggingface/lerobot/blob/main/CONTRIBUTING.md), [DonkeyCar 구조](https://docs.donkeycar.com/parts/about/), [Ultralytics benchmark](https://docs.ultralytics.com/modes/benchmark/). 위 적용은 우리 조건에 맞춘 설계 판단임. 원본 코드를 복사하거나 이들 라이브러리를 실제 Pi에 설치한 결과가 아님.

## 소프트웨어 경계

```text
카메라 입력 → 검출 / 추적 → 공 위치·검출 상태 → 공통 추적 제어
                                  └──────→ 레이저 보정 제어
두 제어의 명령 → hw/limits.py 한계 검사 → 구동 출력
영상 시각·검출·명령·상태 → 실험 로그
```

- 카메라 입력은 영상과 취득 시각을 함께 전달함.
- 검출 방식이 HSV에서 YOLO로 바뀌어도 공 위치·검출 상태·시각의 전달 형식은 같게 설계함.
- 검출 결과와 명령 각도를 실측 각도로 혼동하지 않음. 일반 서보의 실제 축 위치 피드백은 별도 센서 없이 확보된 것으로 취급하지 않음.
- 보정 정보는 sensing/calib.py의 변환 경로와 연결하고 장치 설정·버전을 로그에 연결함. 아직 실제 보정값은 없음.
- 축 한계는 기존 규칙대로 hw/limits.py만 원본으로 둠. 프레임 지연과 물리 응답은 따로 측정함.

## 형상관리에서 지금 적용한 것

1. 이 문서로 출처와 채택 이유를 기록함.
2. 변경 목적·검증·남은 문제를 짧게 남기는 PR 설명 양식을 추가함.
3. 하드웨어 문제 기록 양식에 장치 구성·재현 조건·로그·중단 지점을 넣음.
4. 3D 구상 원본을 design/에 보관하되 실물 치수 도면·간섭 검증·성능 시뮬레이션과 구분함.

과목의 사전등재·프롬프트·회의록 지침이 우선임. 인위적인 커밋 수 늘리기나 과거 날짜 소급을 하지 않음. 시험 자동화는 코드가 생긴 뒤 실제 오류를 잡는 범위에 맞춰 도입함. 아직 CI 실행이나 PR 생성은 하지 않음.
