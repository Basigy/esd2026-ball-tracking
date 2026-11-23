# 카메라 관측대 시제품 예상 이미지

학생이 조립 후 형태를 AI로 생성해 달라고 요청함. [카메라 관측대 조립 순서](camera-assembly.md)의 카메라 부분을 바탕으로 내장 이미지 생성 기능에서 새 이미지를 생성함. 학생 사진을 편집하거나 입력 이미지로 사용하지 않음.

이미지에는 한 개의 목재 베이스, 검은 팬틸트 받침, 카메라 기판과 리본 케이블, 베이스에 고정한 Pi와 PWM 보드가 보임. 실제 치수, 기판 모델·핀 배치, 서보 호환성, 최종 배선은 사진으로 검증하기 전임. 이미지의 케이블 연결이나 나사 위치를 그대로 따라 제작하지 않음.

로컬 결과는 작업공간의 `output/imagegen/camera-observation-prototype.png`에 있음.

## 생성 프롬프트

> Use case: product-mockup. Create a brand-new, realistic three-quarter front view product concept photo of a student's finished tabletop tennis-ball camera observation rig in an embedded systems teaching lab. The device is a tidy compact rectangular pale plywood base with visible grain, rounded sanded corners and two small zinc L brackets and screw heads. At the front is one short black hobby pan-tilt camera mount: a low horizontal black round swivel plate on the base, a small black U-shaped yoke, and an exposed small square green Pi camera PCB with one tiny round camera lens between the upright cheeks. This is visibly an ordinary camera stand. Two tiny hobby servo housings are unobtrusively visible in the mount. Toward the rear of the same base, a green single-board computer like a Raspberry Pi 3 with stacked silvery USB ports and one small blue PWM circuit board on screw standoffs sit flat. A short cream ribbon cable curves gently away from the camera and is secured near the base; thin signal cables are neatly clipped. A tennis ball rests on the workbench near the base, a scale and application cue, not part of the fixture. Bright natural window light, pale neutral university lab bench and clean blurred background. Realistic low-cost hand-assembled student prototype, professional product photography, centered with all parts fully in frame. Landscape aspect, no typography, no labels, no watermark, no people, no emitted beams. The only moving payload is the camera PCB. Use a compact low profile proportions, all items plausibly supported, no hanging cables.
