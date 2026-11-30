# UE 피아노 건반 치수 (승현 전달용, 2026-11-30)

UE 피아노 `PH_Piano`(`APianoKeyboardActor`, [PianoKeyboardActor.cpp](../../Source/pianohand_simulator/Piano/PianoKeyboardActor.cpp))가 쓰는 값을 모두 정리했다. IK 건반을 고칠 때 이 문서를 기준으로 쓰면 된다.

**한 줄 요약:** IK 손끝 목표(`getKeyLayout()` / `getKeyPosition()`)와 **타건 좌표는 같다**. 다른 것은 **그려지는 건반 메시**(길이, 앞뒤 위치, 틈, 두께, 범위)뿐이다.

- 단위 변환: **1 IK 단위 = 2.3 / 0.45 = 5.1111 cm** (`kIkUnitPerCm = 0.45 / 2.3`).
- 아래 표의 IK 단위 값은 모두 이 비율로 환산했다.

## 1. 좌표계

UE 피아노 액터의 원점은 IK 원점과 같은 자리에 놓인다(`PlaceUnderHand()`, 손목 이동과 같은 매핑을 쓴다).

| UE 액터 로컬 축 | IK 축 | 뜻 |
|---|---|---|
| X | X | 앞뒤. 0 = 흰 건반 앞끝, + = 피아노 안쪽 |
| Y | Z (× LateralSign) | 좌우. 0 = C4 중심, 음이 높아지는 쪽이 + |
| Z | Y | 높이 |

## 2. IK와 같은 값 (타건 좌표)

이 값들은 IK와 반드시 같아야 한다. IK 쪽을 바꾸면 UE 쪽도 같이 바꿔야 한다.

| 항목 | IK 값 | UE 값 (cm) | IK 위치 | UE 위치 |
|---|---|---|---|---|
| 흰 건반 폭(간격) | 0.45 | 2.3 | `kWhiteKeyWidth` (158행) | 액터 속성 `WhiteKeyWidthCm` |
| 실제 흰 건반 폭 | 2.3 cm | 2.3 | 159행, 2338행 | `WhiteKeyWidthCm` (같은 값) |
| C4(MIDI 60) 좌우 위치 | 0 | 0 | `getKeyLayout()` | `Lateral()` |
| 검은 건반 치우침 | C# −0.15, D# +0.15, F# −0.15, A# +0.15 (G#은 0) | 같은 표 × `BlackKeyBiasScale`(기본 1) | `blackKeyBias` (261행) | 액터 속성 `BlackKeyBiasScale` |
| 검은 건반 폭 비율 | 0.5 | 0.5 → 1.15 cm | `blackKeyWidthRatio` (719행) | `BlackWidthRatio` |
| 흰 건반 윗면(누르는 높이) | −0.5 | −2.556 | `pressY` (283행), `whiteTopY` | `IkWhitePressY` |
| 검은 건반 윗면(누르는 높이) | −0.35 | −1.789 | `pressY` (283행), `blackTopY` | `IkBlackPressY` |
| 흰 건반 누르는 깊이 | X 0.8 | 4.089 | `pressX` (282행) | (메시가 이 점을 덮도록만 맞춤) |
| 검은 건반 누르는 깊이 | X 1.3 | 6.644 | `pressX` (282행) | (같음) |

한 옥타브의 건반 좌우 중심(cm, C4 옥타브, 현재 값):

| 음 | C | C# | D | D# | E | F | F# | G | G# | A | A# | B |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 좌우 | 0 | 0.805 | 2.3 | 3.795 | 4.6 | 6.9 | 7.705 | 9.2 | 10.35 | 11.5 | 12.995 | 13.8 |

## 3. UE에만 있는 값 (건반 메시)

실제 피아노 비율로 만든 값이다. IK 손끝 목표에는 영향을 주지 않는다.

| 항목 | UE (cm) | IK 단위 환산 | 현재 IK 메시 (`initPianoKeyboard`, 714~760행) |
|---|---|---|---|
| 건반 범위 | A0~C8 (88건반), 전체 폭 119.6 | — | 곡의 최저음~최고음만 |
| 흰 건반 앞뒤 범위 | 0 ~ 15.0 | 0 ~ 2.935 | X 0.5 ~ 1.6 (2.56 ~ 8.18 cm) |
| 검은 건반 앞뒤 범위 | 5.5 ~ 15.0 (길이 9.5) | 1.076 ~ 2.935 | X 0.9 ~ 1.4 (4.60 ~ 7.16 cm) |
| 흰 건반 사이 틈 | 0.15 | 0.029 | 0.04 (0.20 cm) |
| 흰 건반 두께 | 2.2 | 0.430 | 0 (평면) |
| 검은 건반이 흰 건반 위로 솟은 높이 | 0.767 | 0.15 | 0.15 (같음) |
| 흰 건반 모양 | 앞 5.5 cm는 전체 폭, 뒤쪽은 검은 건반 사이로 좁아짐 | — | 직사각형 |

누르는 점이 건반 안에서 어디쯤인지:

| | UE: 건반 앞끝에서 | IK 메시: 건반 앞끝에서 |
|---|---|---|
| 흰 건반 (X 0.8) | 4.1 cm 안쪽 | 1.5 cm 안쪽 |
| 검은 건반 (X 1.3) | 1.1 cm 안쪽 | 2.0 cm 안쪽 |

IK 메시를 UE와 똑같이 맞추려면 714~760행에서 아래처럼 바꾸면 된다.

```cpp
const float whiteKeyGap = 0.15f * kIkUnitPerCm;                  // 0.029
const float whiteFrontX = 0.0f,                whiteBackX = 15.0f * kIkUnitPerCm;  // 0 ~ 2.935
const float blackFrontX = 5.5f * kIkUnitPerCm, blackBackX = 15.0f * kIkUnitPerCm;  // 1.076 ~ 2.935
```

(IK 코드에서 이름이 `whiteFrontX = 1.6, whiteBackX = 0.5`로 되어 있어 앞/뒤가 UE와 반대다. `addKeyQuad`는 두 값 사이를 채우기만 하므로 순서는 상관없다.)

## 4. 누름 재생 (UE에만 있음)

| 항목 | 값 |
|---|---|
| 데이터 | 운지 DataTable CSV (`Pitch`, `StartMs`, `KeyHoldMs`, `Hand`), 기본 `01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv` |
| 시계 | 손 애니메이션 재생 시간 (IK 내보내기, 운지와 같은 시계) |
| 누름 깊이 | 앞끝 기준 1.0 cm (`PressDepthCm`) |
| 회전축 | 앞끝에서 40 cm 뒤. 그래서 흰 건반 누르는 점(4.1 cm)은 약 0.9 cm 내려간다 |
| 내려가고 올라오는 시간 | 0.03 s (`PressRampSeconds`) |
| 손 | 오른손만 켜짐 (왼손은 화면에 없어서 꺼 둠) |

IK 손끝은 눌리기 전 윗면 높이를 목표로 한다. 그래서 건반이 눌려 있는 동안 UE에서는 손끝이 건반 위로 최대 약 0.9 cm 떠 보일 수 있다. 맞추려면 IK에서 누르는 동안 `pressY`를 약 0.18 IK 단위(0.9 cm) 낮추면 된다.

## 5. IK를 바꿀 때 알려줄 것

| IK에서 바꾸는 것 | UE에서 할 일 |
|---|---|
| 흰 건반 실제 폭 (159행·2338행의 2.3, 17번 결정 A면 2.34286) | `WhiteKeyWidthCm`을 같은 값으로 |
| `blackKeyBias` 제거 (17번 결정 B) | `BlackKeyBiasScale` = 0 |
| `blackKeyBias` 값 자체 변경 | UE 코드 `BlackBias[12]` 수정 필요 (알려 달라) |
| `kWhiteKeyWidth`(0.45), `pressY`, `blackKeyWidthRatio` | UE 코드 상수 수정 필요 (알려 달라) |
| IK 메시만 변경 (3장) | 없음 |

`WhiteKeyWidthCm`과 `BlackKeyBiasScale`은 UE 에디터의 `PH_Piano` 디테일 패널에서 바꾸고 **Rebuild** 버튼을 누르면 바로 반영된다.
