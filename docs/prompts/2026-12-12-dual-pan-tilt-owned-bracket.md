# 보유 2축 브래킷 조립 개념도 생성 기록

- 날짜: 2026-12-12
- 학생의 방향: MG90S 호환 2축 브래킷 1세트를 이미 보유하며, 구매 없이 기존 카메라 팬틸트 위에 레이저 전용 2축을 올리는 방법을 AI 그림으로 보고 싶다고 요청함.
- 최종 선택 이미지: [목재 연결판을 사용한 2+2축 조립 개념도](../assets/dual-pan-tilt-owned-bracket-2026-12-12-v2.png).
- 참고 이미지: [기존 B 배치 시제품 개념도](../assets/full-b-prototype-concept-2026-12-07.png). 두 번 모두 새 부품 실측이 아니라 AI 시각화임.
- 검토 범위: 네 서보의 역할, 두 팬틸트의 상대 위치, 보유 목재 직각 연결판, 카메라·레이저의 같은 움직이는 머리 장착 여부를 그림에서 확인함. 실제 보유 프레임의 정확한 홀 패턴·혼·모듈 정격·서보 하중·전원은 그림으로 확인할 수 없음.

## 첫 생성 프롬프트 원문

```text
Edit the reference into a precise, clean educational assembly illustration for a non-weapon classroom ball-tracking and laser-pointing demonstrator. Landscape 16:9 white studio background, two panels. LEFT: completed mechanical assembly based on reference: long wooden base stays fixed with Raspberry Pi 3 and blue PCA9685; one existing black camera pan-tilt bracket with exactly TWO blue micro servos (base yaw and upper pitch) supports a lightweight moving horizontal wooden front plate; Raspberry Pi Camera Module 3 is fixed at front center of that moving plate, ribbon cable slack and looped safely to stationary Pi. Immediately to camera's LEFT, a small existing MG90S-compatible second pan-tilt bracket is attached to the moving wooden front plate using one short rigid L-shaped aluminum angle. That second bracket contains exactly TWO small MG90S servos, one local yaw, one local pitch, and supports ONLY a tiny laser module PCB with a brass cylindrical pointer at its final moving tip. The laser is OFF; no projected beam. RIGHT: large exploded close-up of the connection sequence with numbered visual callouts 1 through 6 only, no tiny unreadable words: 1 common moving front plate; 2 short L-angle screwed to front plate; 3 laser bracket fixed base screwed to angle shelf; 4 local yaw MG90S; 5 local pitch MG90S; 6 tiny carrier and actual laser PCB. Thin color-coded curved arrows around the four axes: blue arrows on two common camera axes, orange arrows on two local laser axes. Explicitly show the second bracket sits ON the moving common head, not on a separate floor pedestal. Show four motors total; no fifth motor, no extra purchase-only bracket or invented bearing. No launcher or projectile equipment. Practical screw heads and structural support, clean uncluttered diagram, clear depth and visible separation of parts, engineering illustration realism.
```

첫 이미지에서는 금속 앵글과 검은 전원 상자가 보였음. 학생이 추가 구매할 시간이 없고 금속 앵글의 보유가 확정되지 않았으므로 보유 목재 연결판으로 바꾸고 미검증 전원 상자를 제거함. 첫 버전은 [비교용 원본](../assets/dual-pan-tilt-owned-bracket-2026-12-12.png)으로 보관함.

## 수정 프롬프트 원문

```text
Edit this existing educational assembly illustration; preserve its two-panel composition, the exact four-servo count, numbered callouts 1-6, camera position, laser module PCB and blue/orange motion arrows. Replace the silver metal L-angle that connects the laser's small two-axis bracket to the camera's moving head with a realistically strong L-shaped connector made from TWO small existing wood offcuts joined at right angles with short screws; show a triangular wood gusset if needed. In BOTH assembled and exploded views, the laser bracket FIXED BASE is screwed to the wood connector's horizontal shelf, while the connector's vertical plate is screwed to the camera's shared moving front plate LEFT of the camera. Remove the black power brick at back left entirely; no power source is shown, so the illustration represents mechanical mock-up only. Pi 3 and PCA9685 stay on fixed wood base. No additional fabricated specialty hardware, no laser beam, no launcher. Crisp photorealistic technical illustration, easily understandable.
```
