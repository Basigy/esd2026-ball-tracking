# 교수님 지침 기준 형상관리 점검

## 진행 기록을 읽기 쉽게 정리한 방법

2026-11-30 학생이 프로젝트의 작업 순서, 진행 방법, 각 실험에서 얻은 판단을 형상관리로 남기자고 제안함. 공식 수업 지침에서 계획·학생 확인·실행·결과 검토·기록 순서와, 제출 때 학생이 실제로 한 판단과 검증을 확인하는 기준을 다시 대조함. [세션 운영](https://yongsoojoo.github.io/esd2026-agent-workflow/session.html) · [제출 기준](https://yongsoojoo.github.io/esd2026-agent-workflow/submit.html#checklist)

| 참고 사례 | 이 저장소에서 적용한 방식 |
|---|---|
| GitHub의 README와 변경 검토 안내 | 저장소 첫 화면에서 목표, 현재 확인된 범위와 진행 기록을 볼 수 있게 함. 변경 양식은 문제·선택 이유·검증 결과·다음 확인을 적도록 보완함. [README 안내](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes) · [변경 검토 안내](https://docs.github.com/en/pull-requests/concepts/helping-others-review-your-changes) |
| Michael Nygard의 설계 결정 기록(ADR) | 320을 먼저 사용한 판단에 대해 당시 상황, 후보의 차이, 실제 적용과 확인 상태를 남김. [ADR 원문](https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions) · [320 시험 결정](decisions.md#pi-첫-영상-시험에-사전학습-yolo26n-320-사용) |
| Kubernetes의 개선 제안 템플릿 | 시험 방법과 단계별 완료 증거를 연결하는 방식을 참고함. 녹화 한 장, 녹화 영상 전체, 실제 카메라 입력에서 확인된 증거를 순서대로 기록함. [KEP 시험 계획과 단계 기준](https://github.com/kubernetes/enhancements/blob/master/keps/NNNN-kep-template/README.md#test-plan) · [프로젝트 진행 기록](project-progress.md#지금부터-확인할-순서) |

[진행 기록](project-progress.md)은 지금까지의 과정을 읽는 곳이고, [인수인계](../handoff.md)는 다음 세션에서 수행할 순서를 확인하는 곳임. 기존 실험과 회의록을 근거로 연결하며, 학생이 직접 확인한 결과는 해당 항목에서 확인할 수 있게 함. 한 번에 한 작업 목적을 담는 커밋 원칙은 기존 수업 규칙을 따름.

## 2026-11-30 점검

비공개 GitHub의 main과 로컬 HEAD d344099가 일치했음. 6일에 걸친 커밋 46개와 회의록 37개를 확인함. 템플릿은 회의록 수에서 제외함. 프롬프트 집계 도구는 점검 전 원문 표에 있는 56건을 읽었음.

| 항목 | 확인한 내용 | 남은 확인 |
|---|---|---|
| 프롬프트 원문 | 첫 촬영, 명령어, 타임아웃, 서보 범위에 관한 원문 5개를 확인해 기존 기록 3개에 보완함. | 다른 세션의 전체 대화와는 대조 전임. 정확한 옛 입력 시각은 미확인임. |
| 작업 검증과 이력 | Mac·Pi 구분, PCA9685 I2C 실물 로그, YOLO 비교의 실패 결과, 라벨·가중치 해시와 모델 출처가 기록돼 있음. | Pi 추론과 서보·광점 실측 및 추가 검토 필요. |
| 학생 주도와 검토 | B 배치, YOLO 제안, 영상 직접 촬영, 비교 모델·공개 데이터 제안이 남아 있음. 학생이 실제로 확인한 항목과 안 한 항목의 기록을 검토함. | 여러 세션의 AI 사용 기록은 학생 결과 검토 전임. 학생이 실제 확인한 표·코드·로그를 해당 행에 반영함. 계획 및 결과 승인 누락 표기는 소급하지 않음. |
| 개인정보와 제출 | 텍스트 커밋 이력에서 알려진 Pi 내부 주소, GitHub 토큰 형태, 개인키 헤더를 검색한 결과 해당 패턴이 발견되지 않았음. GitHub 비공개 상태를 조회함. | 검색 범위 외의 개인정보와 제출 시 평가자 접근 권한을 최종 확인함. |
| 최종 회고 | 회고 파일과 분석 스크립트가 있음. | 학생이 프로젝트 끝에 실제로 논의를 바꾼 프롬프트와 개선 행동을 골라 완료함. |

학생이 먼저 확인할 후보는 [새 영상 실험표](../logs/experiments/2026-11-29-tennis-demo-validation.md)와 [공개 데이터 보강 결과](../logs/experiments/2026-11-30-public-tennis-data.md)임. 실제로 읽고 대조한 범위를 회의록 및 AI 사용 기록에 남김. [수업의 세션 운영 지침](https://yongsoojoo.github.io/esd2026-agent-workflow/session.html) · [수업의 제출 점검표](https://yongsoojoo.github.io/esd2026-agent-workflow/submit.html#checklist)

## 2026-11-24 점검

2026-11-24, 점검 전 커밋 `6ae3faa` 기준으로 비공개 `main`에 11월 20·23·24일의 커밋이 총 22개 있었음. 날짜별 작업 기록, `AGENTS.md`, 인수인계, AI 사용 기록, 실험의 조건·결과 및 학생 담당 이슈를 확인함. 아래는 진행 중 상태의 자체 점검임.

| 교수님 기준 | 우리 저장소에서 확인한 내용 | 이번 보완과 남은 부분 |
|---|---|---|
| 세션별 프롬프트 원문과 검토 | 원문은 있었으나 표·제목·시각 표기가 일치하지 않아 `prompt_stats.py`가 기존 회의록 16개에서 0건을 집계함. | 원문을 유지해 34건을 복구함. 시각을 확인할 수 없는 행은 미확인으로 유지함. 이전 대화 전체를 확보했다거나 학생 검토를 끝냈다고 표시하지 않음. |
| 학생 판단, AI 제안과 승인 구분 | B 배치·YOLO처럼 학생이 방향을 바꾼 근거를 기록함. 여러 회의록에서 학생 최종 검토가 미완료이며, 계획·결과 양쪽의 명시적 승인 기록이 모든 건에 갖춰져 있지 않음. | 실제 확인된 검토·승인만 관계 회의록과 AI 사용 기록에 적음. 과거 날짜나 승인 상태를 소급하지 않음. 이번 새 회의록은 번호 있는 프롬프트 표로 기록함. |
| 기기 간 이력, 하나의 인수인계 | 작업 전 pull과 작업 후 push를 했고, `handoff.md`는 하나임. 지금까지 확인한 시험은 Mac 기반이며 실제 Pi 작업 기록은 아직 없음. | 누적된 내역을 줄이고 학생이 정한 범위, 해결할 사람, 다음 단계와 근거 문서를 앞에 둠. |
| 재현 가능한 비교와 무결성 확인 | 인식의 성공·오검출·미검출·가상 PID 정착 실패를 남김. 설정과 모델 해시를 재사용함. 일부 영상·모델은 로컬에만 있어 새 체크아웃에서 바로 재현할 수 없음. | 저장소 파일만으로 실행 가능한 시험과 외부 입력이 필요한 시험을 README에서 구분함. 실물 데이터를 얻으면 보고서 수치마다 재현 조건과 로그를 연결함. |
| 작업·생성물 커밋 분리 | 직전 `6ae3faa`는 가상 시험 변경과 PNG를 같은 커밋에 올렸음. | 기존 이력은 보존함. 이후 생성 이미지는 지침대로 생성물 커밋으로 분리함. |
| 제출 전 회고와 학생 검토 | 프롬프트 회고 초안과 학생 할 일 이슈가 있음. 실물 및 최종 보고서 검증과 학생의 회고는 진행 전임. | 학생이 검토한 부분과 완료한 실험을 근거로 채움. 인공적으로 커밋 수나 기록만 늘리지 않음. |

교수님 [세션 운영 §4·§6·§7](https://yongsoojoo.github.io/esd2026-agent-workflow/session.html) 및 [제출 전 점검표](https://yongsoojoo.github.io/esd2026-agent-workflow/submit.html#checklist)를 기준으로 사용함. [공식 예제 Day 17](https://github.com/yongsoojoo/esd2026-example-beam/blob/main/docs/meeting-notes/day17-1500-cross-review.md)처럼 인수인계와 실제 커밋을 대조하고, 결정자·근거·실패를 남김. 예제는 교육용 재구성임.

공개 프로젝트 [LeRobot의 AI 사용 정책](https://github.com/huggingface/lerobot/blob/main/AI_POLICY.md)에서 AI의 기여 공개, 사람이 변경을 설명하고 확인할 책임을 참고함. [기여 지침](https://github.com/huggingface/lerobot/blob/main/CONTRIBUTING.md)의 소프트웨어와 하드웨어 검사 분리를 적용해, 로컬 소프트웨어 결과를 Pi·장치 성능으로 적지 않음. 검사 자동화나 릴리스가 가점의 필수 조건이라는 근거는 확인하지 않음.

`96828b5`의 Git 추적 파일만 임시 디렉터리에 풀어 README에 적은 명령 3개를 실행함. 기존 34개 프롬프트가 집계됐고, 가상 축과 합성 광점의 결과가 저장된 JSON의 모든 필드와 일치함. 기존 Python 환경으로 소프트웨어 검사 8개를 통과함. 장치·모델 파일이 필요한 시험과 실제 시연은 별도로 남음.
