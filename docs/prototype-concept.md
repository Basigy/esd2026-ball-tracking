# 카메라 관측대 시제품 예상 이미지

## 받침 확인용 촬영 예시

학생이 강의실에서 찍을 사진을 AI 예시로 보여 달라고 요청함. 내장 이미지 생성으로 [촬영 예시 4컷](assets/pan-base-photo-guide.png)을 새로 만듦. 기존 학생 사진을 입력하지 않음. 실제 촬영 범위는 [현장 촬영 목록](pan-base-parts.md#현장에서-확인할-세-가지)에 있음. AI 이미지의 부품·자 눈금·예시 라벨은 측정이나 보유 근거로 쓰지 않음.

> Create one portrait 2-by-2 photography contact sheet to teach a student what four phone photographs to take before ordering camera pan-and-tilt mount parts. Photorealistic overhead and close-up reference photos shot on the same pale matte laboratory tabletop. Uniform soft lighting, crisp components, clean gutters, exactly four equal panels, no overall heading or other text except one clear small numbered badge per panel, 1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right, and the short example servo label in panel 3. 1: overhead flat lay of a single unassembled small black plastic hobby camera pan-and-tilt kit, its fixed base plate, separate short rotating plate, two pieces of the tilt bracket laid out beside it, tiny white cross-shaped servo horn, a few screws and a metric ruler, all distinct, grouped and visible. 2: close-up showing the underside of the black base bracket flipped face-down next to a small metric ruler, center opening and screw holes clearly visible; no other view in this panel. 3: close-up at a 45-degree camera angle of one unpowered generic black standard-size hobby servo with side sticker facing the phone and its small round splined output shaft visible at one end on the top. On this example sticker render only the two simple short text lines 'HITEC' and 'HS-…', no model number. 4: overhead three-quarter view of that same black standard-size hobby servo held at or placed directly beside the opening of the small black pan mounting bracket with screw clearance, just an unpowered physical fit check. The pieces are not attached or forced and the two mounting tabs are clearly visible beside the bracket and a ruler. Parts must be realistically proportioned and visually easy to distinguish. No finished system, no optical source, no white paragraphs, no tools except the ruler and ordinary bracket fasteners. Emphasize clarity on a phone screen.

## B 배치 완성 예상 이미지

내장 이미지 생성 도구로 새 [B 배치 이미지](assets/b-layout-prototype.png)를 제작함. 목재판과 작업대 고정, 공통 팬 받침 하나, U자 틸트 지지, 카메라와 광학부의 같은 머리판, 고정된 두 기판, 별도의 공 받침이 보임. 광학부 형상, 케이블 경로, 회전받침의 크기는 생성된 예시이며 가공·배선 치수는 [제작 기준안](b-build-and-demo.md)을 따름.

| 이미지에서 보이는 것 | 실제 확인 상태 |
|---|---|
| Pi 3, PCA9685, 카메라 모듈, 레이저 모듈, 목재와 공 | 학생 보유 확인. 카메라와 광학부 모델·치수, 카메라 리본 규격은 별도 확인함. |
| 검은 원통형 공통 팬 받침 | 보유 또는 수령 확인이 없음. 강의실 사진 2600·2601·2615·2616에서 소형 팬틸트 키트와 나사가 보임. 원통형 받침이나 완전한 세트·하중 허용을 확인한 근거는 없음. |
| U자 프레임, 탈착 옆판, 모듈 홀더 | 해당 형상과 호환 부품의 보유 미확인. 학생이 언급한 결합 부품과 강의실 키트를 대조함. |
| 클램프, 공 받침, 절연 지지대 | 그림에 넣은 고정 방식 예시임. 동일 형상의 실물을 확보한 기록은 없음. |

‘공통 회전 받침’은 머리 전체를 한 번에 좌우로 돌리는 바닥 쪽 기구임. Hitec 미보유로 학생이 정정했으며 보유 MG90S와 [사진 속 키트](mg90s-fit-check.md)를 우선 확인함. 강의실 키트 1세트를 실제로 펼쳐 바닥 고정부·회전부·나사·혼이 있는지, 카메라와 헤드를 지탱할 수 있는지부터 확인함. 프레임이 소형 서보 전용이면 가벼운 부분에 사용할 후보로 남기고, 공통 팬 받침은 별도로 확인함. [보유품 표](hardware-inventory.csv) · [강의실 후보](classroom-parts-2026-11-23.md)

사용한 프롬프트

> Create a photorealistic three-quarter view of a finished student-built tabletop camera and optical indicator prototype for an embedded systems class, intended as an assembly reference. Landscape. On a light plywood base that is visibly clamped to a university lab workbench, show ONE shared swivel pedestal near the front and a black U-shaped tilt yoke with support on both sides, carrying a thin lightweight rectangular moving head plate. The yoke is tall enough to give the head and cables visible clearance above the base. On the left half of that head plate mount a small green square Raspberry Pi camera PCB with its single small black lens visible. On the right half of the very same plate mount a detachable small aluminum side bracket holding a miniature separate two-axis hobby gimbal with a small flush circular optical indicator puck, clearly switched off. That optical accessory is compact, much smaller than the camera board, with a short flat face, no protruding tube and fully supported by the side bracket. The side bracket moves with the camera plate. On the stationary plywood base behind the rotating head, show a green Pi 3 size board and a much smaller blue PWM board mounted flat on insulated standoffs, one cream ribbon from the camera looping gently back towards base with obvious slack and a cable clip. The optical module emits no visible light. Slightly to the right of the device, on the same workbench but detached, a single yellow tennis ball sits motionless in a shallow simple lab sample cradle. Ball is a scale cue only. Use visible fastener heads and simple believable brackets, matte black parts, light wood grain, good daylight and neutral lab background. Keep the entire base, clamp and camera head within the frame with clear visual separation between moving and fixed parts. Make it look like a tidy academic camera jig. No text, logos, watermarks, no emitted light or beam, no action, no extra mechanisms or other moving parts.

## 이전 카메라 단독 조립안

학생이 조립 후 형태를 AI로 생성해 달라고 요청함. [카메라 관측대 조립 순서](camera-assembly.md)의 카메라 부분을 바탕으로 내장 이미지 생성 기능에서 새 이미지를 생성함. 학생 사진을 편집하거나 입력 이미지로 사용하지 않음.

이미지에는 한 개의 목재 베이스, 검은 팬틸트 받침, 카메라 기판과 리본 케이블, 베이스에 고정한 Pi와 PWM 보드가 보임. 실제 치수, 기판 모델·핀 배치, 서보 호환성, 최종 배선은 사진으로 검증하기 전임. 이미지의 케이블 연결이나 나사 위치를 그대로 따라 제작하지 않음.

로컬 결과는 작업공간의 `output/imagegen/camera-observation-prototype.png`에 있음.

## 생성 프롬프트

> Use case: product-mockup. Create a brand-new, realistic three-quarter front view product concept photo of a student's finished tabletop tennis-ball camera observation rig in an embedded systems teaching lab. The device is a tidy compact rectangular pale plywood base with visible grain, rounded sanded corners and two small zinc L brackets and screw heads. At the front is one short black hobby pan-tilt camera mount: a low horizontal black round swivel plate on the base, a small black U-shaped yoke, and an exposed small square green Pi camera PCB with one tiny round camera lens between the upright cheeks. This is visibly an ordinary camera stand. Two tiny hobby servo housings are unobtrusively visible in the mount. Toward the rear of the same base, a green single-board computer like a Raspberry Pi 3 with stacked silvery USB ports and one small blue PWM circuit board on screw standoffs sit flat. A short cream ribbon cable curves gently away from the camera and is secured near the base; thin signal cables are neatly clipped. A tennis ball rests on the workbench near the base, a scale and application cue, not part of the fixture. Bright natural window light, pale neutral university lab bench and clean blurred background. Realistic low-cost hand-assembled student prototype, professional product photography, centered with all parts fully in frame. Landscape aspect, no typography, no labels, no watermark, no people, no emitted beams. The only moving payload is the camera PCB. Use a compact low profile proportions, all items plausibly supported, no hanging cables.
