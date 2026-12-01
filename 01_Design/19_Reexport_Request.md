# 재내보내기·재임포트 요청 — 운지법 → 곽경민

**보내는 쪽**: 정근녕 (01_Fingering)
**받는 쪽**: 곽경민 (UE5 임포터 · 피아노 액터)
**작성일**: 2026년 12월 1일
**관련**: `17_Keyboard_Interface_Request.md`(결정 A·B·C) ·
`Docs/Kyungmin/IK_UE_Fingertip_Check_for_Seunghyun.md` 4장

---

## 0. 요청 요약

경민 님 문서 4장에 **"A·B 를 넣은 커밋을 알려 주면 재내보내기·재임포트와
설정 변경을 함께 한다"** 고 적어 주셔서 보냅니다.

| # | 할 일 | 상세 |
|---|---|---|
| 1 | UE 피아노 액터 코드 수정 | §2 — **속성만 바꾸면 안 됩니다** |
| 2 | UE 액터 속성 2개 변경 | §3 |
| 3 | IK 재빌드·재내보내기 | §4 |
| 4 | 운지법 CSV 재임포트 | §5 |
| 5 | 손끝 위치 재측정 | §6 |
| 6 | (선택) 손목 위치 비교 실험 | §7 |

관련 커밋입니다.

| 커밋 | 내용 |
|---|---|
| `df14f42` | **IK 에 A·B 적용** (한승현). 백건 폭 164/7, 흑건 치우침 제거, 건반 메시를 UE 치수로 |
| `b7ba421` | **운지법을 UE/IK 스펙에 맞추고 재생성** (정근녕). CSV 다시 뽑아 둠 |
| `00847d8` | 운지법 CSV 에 `WristXMm` 열 재추가 (18번 열) |
| `53bc3e2` | 손목 자세를 손가락 배치에서 역산 |

---

## 1. 먼저 — 운지법 쪽에서 바뀐 것

`b7ba421` 에서 건반 치수를 UE/IK 에 맞췄습니다. **운지(손가락 배정)는 한 음도
바뀌지 않았습니다.** 손목 값과 타겟 좌표만 달라졌습니다.

| 항목 | 이전 | 현재 | 근거 |
|---|---:|---:|---|
| 백건 타건 접점 Y | 30.0 mm | **40.89 mm** | IK `getKeyPosition` pressX 0.8 |
| 흑건 타건 접점 Y | 85.0 mm | **66.44 mm** | IK pressX 1.3 |
| 엄지 백건 접점 Y | (구분 없음) | **15.33 mm** | IK `kThumbPressXWhite` 0.3 |
| 엄지 흑건 접점 Y | (구분 없음) | **60.0 mm** | IK `kBlackKeyFrontX + 0.5cm` |
| 흑건 폭 | 13.7 mm | **11.71 mm** | 백건 폭 × 0.5 (`BlackWidthRatio`) |
| 흑건 상면 높이 | 12.5 mm | **7.67 mm** | IK `pressY` 차 0.15 단위 |

예전 접점 Y 는 건반 형상만 보고 정한 값이었고, IK 는 다른 곳을 누르고
있었습니다. 손목 자세 역산이 **손끝이 실제로 가는 자리**를 목표로 삼아야
각도가 옳게 나와서 IK 기준으로 맞췄습니다.

deb_clai 1,491음 기준으로 `wrist_yaw_deg` 615음이 평균 0.71°(최대 6.5°),
`wrist_x_mm` 615음이 평균 1.54 mm(최대 11.9 mm) 달라졌습니다.

---

## 2. ★ 주의 — `WhiteKeyWidthCm` 만 바꾸면 건반 높이가 어긋납니다

`PianoKeyboardActor.cpp` 의 `FLayout` 이 **건반 간격과 IK단위→cm 환산을
하나의 값으로 묶고** 있습니다.

```cpp
float CmPerIk() const { return WhiteWidth / IkWhiteWidth; }   // WhiteKeyWidthCm / 0.45
float WhiteTop() const { return IkWhitePressY * CmPerIk(); }  // -0.5 * CmPerIk
float BlackTop() const { return IkBlackPressY * CmPerIk(); }  // -0.35 * CmPerIk
```

그런데 **IK 는 `df14f42` 에서 그 둘을 분리했습니다.**

```cpp
const float kIkUnitPerCm = 0.45f / 2.3f;              // 환산은 2.3 기준 그대로
const float kWhiteKeyWidthCm = 16.4f / 7.0f;          // 건반 폭만 바뀜
const float kWhiteKeyWidth = kWhiteKeyWidthCm * kIkUnitPerCm;
```

즉 IK 에서 **1 단위 = 5.1111 cm 는 그대로**이고 건반 폭만 넓어졌습니다.
UE 에서 `WhiteKeyWidthCm` 만 2.34286 으로 바꾸면 환산까지 같이 바뀌어
건반 윗면이 내려갑니다.

| | IK (현재) | UE, 속성만 변경 | 차이 |
|---|---:|---:|---:|
| 1 단위 환산 | 5.1111 cm | 5.2064 cm | 1.9% |
| 백건 윗면 | −2.5556 cm | −2.6032 cm | **0.48 mm** |
| 흑건 윗면 | −1.7889 cm | −1.8222 cm | **0.33 mm** |

**부탁:** `FLayout` 에서 환산을 건반 폭과 떼어 주세요. 예를 들면

```cpp
struct FLayout
{
    float WhiteWidth = 2.3f;     // 건반 좌우 간격 (cm) — 액터 속성
    float BiasScale  = 1.0f;
    // IK 단위 환산은 IK 의 kIkUnitPerCm 과 같은 값으로 고정한다.
    // IK 가 df14f42 에서 건반 폭과 환산을 분리했으므로 여기서도 분리해야 한다.
    static constexpr float CmPerIkUnit = 2.3f / 0.45f;   // = 5.1111
    float CmPerIk() const { return CmPerIkUnit; }
    float WhiteTop() const { return IkWhitePressY * CmPerIk(); }
    float BlackTop() const { return IkBlackPressY * CmPerIk(); }
};
```

이렇게 두면 `WhiteKeyWidthCm` 은 **좌우 간격만** 정하게 되어 IK 와 일치합니다.
`BlackWidth = WhiteWidth × BlackWidthRatio` 는 그대로 두시면 되고,
2.34286 × 0.5 = **11.71 mm** 로 운지법이 쓰는 값과 같아집니다.

> 경민 님이 승현 님께 지적하신 "2.3 이 두 곳에 있다" 와 같은 종류의 문제입니다.
> IK 쪽은 `cmPerUnit = 1.0f / kIkUnitPerCm` 로 고쳐져 있습니다.

---

## 3. UE 액터 속성

§2 를 반영한 뒤, `PH_Piano` 디테일 패널 `PianoKeyboard|Layout` 에서 바꾸고
**Rebuild** 를 눌러 주세요. 헤더 기본값(`PianoKeyboardActor.h` 49·56행)도 같이
바꿔 두면 새로 배치할 때 헷갈리지 않습니다.

| 설정 | 현재 기본값 | 바꿀 값 | 근거 |
|---|---:|---:|---|
| `WhiteKeyWidthCm` | 2.3 | **2.34286** | 17번 결정 A (= 164/7/10) |
| `BlackKeyBiasScale` | 1.0 | **0** | 17번 결정 B (치우침 제거) |

---

## 4. IK 재빌드·재내보내기

`df14f42` 이후로 빌드해 주세요. 경민 님 문서 5장 절차 그대로입니다.

```
PH_EXPORT_CSV=1 PH_EXPORT_ONLY=1 로 실행
→ ik_joints.csv / ik_wrist.csv 생성
→ 06_Project/pianohand_simulator/Saved/IKExport/deb_clai_joints.csv
   06_Project/pianohand_simulator/Saved/IKExport/deb_clai_wrist.csv 로 복사
```

---

## 5. 운지법 CSV — 다시 뽑아 두었습니다

```
02_Implementation/01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv
```

`b7ba421` 기준으로 25곡 전부 재생성해 두었으니 **그대로 가져가시면 됩니다.**

**열이 18 → 19 개로 늘었습니다.** `WristXMm` 을 맨 끝(18번)에 추가했습니다
(`00847d8`). 승현 님이 `loadFingeringCsv()` 에서 `cols[18]` 로 읽는 코드를
넣으셔서 되살린 열입니다.

```
Name,Pitch,StartMs,DurationMs,Hand,Role,Finger,Pressure,KeyDepth,IsBlack,
WristPosNormalized,WristYawDeg,WristRollDeg,KeyHoldMs,PedalDown,
BoneName,FrameIndex,ReleaseFrameIndex,WristXMm
```

IK 가 번호로 읽는 1·2·3·4·6·7·11·12·13 번은 **자리가 그대로**입니다.
`PianoKeyboardActor` 가 쓰는 `Pitch`·`StartMs`·`KeyHoldMs`·`Hand` 도 그대로이고,
UE DataTable 은 이름으로 맞추므로 열 추가의 영향이 없습니다.

`FPianoNoteRow.h` 에 `WristXMm` 멤버를 복원해 두었습니다.

---

## 6. 재측정 부탁드립니다

경민 님 문서 3장에서 재 주신 **누르는 손가락의 좌우 오차**가 이번 변경의
직접 대상입니다. 같은 방법으로 다시 재 주시면 효과를 확인할 수 있습니다.

| 손가락 | 흰 건반 (이전) | 검은 건반 (이전) | 이번 |
|---|---:|---:|---|
| 엄지 | 0.63 | **2.02** | ( ) |
| 검지 | 0.93 | 0.37 | ( ) |
| 중지 | 0.39 | 0.21 | ( ) |
| 약지 | 0.35 | 0.54 | ( ) |
| 소지 | 0.92 | **1.26** | ( ) |

특히 **흑건 치우침 제거**가 엄지·소지 흑건 오차에 바로 작용할 것으로 봅니다.
치우침이 ±0.345 cm 였고, 엄지 흑건 오차가 2.02 cm 였으니 전부는 아니어도
일부는 여기서 나온 것일 수 있습니다.

백건 폭 변경은 **고음으로 갈수록** 효과가 큽니다. C4 기준으로
C8 에서 약 12 mm, A0 에서 약 −10 mm 차이가 나던 것이 사라집니다.

---

## 7. (선택) 손목 좌우 위치 비교 실험

승현 님이 `PH_WRIST_X_FINGERING=1` 플래그를 넣어 두셨습니다. 켜면 손목 좌우
위치를 IK 자체 계산 대신 운지법의 `WristXMm`(18번 열)으로 씁니다.

운지법 쪽은 `53bc3e2` 에서 손목 위치를 **손가락 배치에서 역산**하도록 바꿨습니다.
예전에는 화음에 속한 건반 X 의 단순 평균이라 **어느 손가락이 어느 건반을
맡는지를 보지 않았습니다.** 강체 손 가정으로 재니 손끝이 자기 건반에서
평균 21.4 mm 벗어나 있었고(백건 폭이 23.4 mm 입니다), 지금은 10.1 mm 입니다.

끄고 한 번, 켜고 한 번 돌려 손끝 오차를 비교해 주시면
운지법 손목 값이 쓸 만한지 판단할 수 있습니다. 급하지 않습니다.

---

## 8. 결정이 필요한 것 — 흑건 상면 높이

운지법을 UE 에 맞추면서 흑건 상면 높이를 12.5 → **7.67 mm** 로 내렸습니다
(IK `pressY` 백건 −0.5 / 흑건 −0.35 의 차이 0.15 단위 = 0.767 cm).

**그런데 실제 피아노는 12.5 mm 쯤입니다.** UE 쪽 흑건이 표준보다 낮게
그려져 있습니다. 지금은 "화면에 있는 피아노" 를 따랐지만, 사실적인 비율을
원하시면 UE 와 IK 를 올리는 쪽이 맞습니다.

| 선택 | 바꿀 곳 |
|---|---|
| 지금대로 7.67 mm | 없음 (이미 맞춰 둠) |
| 표준 12.5 mm 로 | IK `getKeyPosition` 의 `pressY` 흑건 값, UE `IkBlackPressY`, 운지법 `BLACK_KEY_HEIGHT_MM` |

어느 쪽이든 **세 곳을 같이** 바꿔야 합니다. 정해 주시면 운지법 쪽은 한 줄입니다.

---

## 9. 참고

| 경로 | 내용 |
|---|---|
| `01_Design/09_Interface_Parameter_Decisions.md` | 건반 치수 확정값 (§4.2 좌표, §5 접점·높이) |
| `01_Design/17_Keyboard_Interface_Request.md` | A·B·C 결정과 처리 결과 |
| `01_Design/18_Wrist_Pose_Solver.md` | 손목 자세 역산 — 수치와 한계 |
| `02_Implementation/01_Fingering/shared_constants.py` | 운지법 쪽 건반 치수 단일 출처 |
| `02_Implementation/01_Fingering/tools/README_DataTable.md` | CSV 열 전체 설명 |
| `02_Implementation/01_Fingering/tools/measure_wrist_fit.py` | 손목 품질 측정 도구 |
