# 운지법 → UE5 연동 인계서 (곽경민)

작성 2026-12-06 / 정근녕. **이 문서만 보고 붙일 수 있게 쓴 것.**

---

## 1. 받는 것

```
02_Implementation/01_Fingering/results/ue5/<곡명>_polyphonic_result_datatable.csv
```

UE5 DataTable 로 바로 임포트된다. 구조체는 `tools/FPianoNoteRow.h` 에 있다.
**한 줄 = 음표 하나.** 활성 4곡 + 기준 코퍼스 12곡 = 16개 CSV.

| 곡 | 음표 | 길이 |
|---|---|---|
| `deb_clai` (Debussy 달빛) | 1,491 | 247.7s |
| `prelude-mi-mineur` (Chopin) | 603 | 125.3s |
| `prelude-bwv-846` (Bach) | 549 | 117.0s |
| `sonate-k331-theme` (Mozart) | 480 | 76.4s |

음원(WAV, UE5 임포트 가능)은 `assets/audio/<곡명>.wav`.
저장소에 없다 — `python tools/render_audio.py --stereo` 로 만든다.

---

## 2. 열

| 열 | 뜻 |
|---|---|
| `Pitch` | MIDI 번호 (21=A0 ~ 108=C8) |
| `StartMs` | 누르는 시각 (ms) |
| **`KeyHoldMs`** | **손가락이 건반을 점유하는 시간 (ms) — IK 가 쓸 값** |
| `DurationMs` | 소리가 울리는 시간 (ms) — 오디오·페달용 |
| `Hand` | `Left` / `Right` |
| `Finger` | 1=엄지 … 5=소지 |
| `BoneName` | 본 이름 (`pinky_03_l` 형식). 그대로 쓰면 된다 |
| `FrameIndex` / `ReleaseFrameIndex` | 30fps 기준 프레임 번호 |
| `Pressure` / `KeyDepth` | 0~1. 건반 눌림 깊이 = 음량 |
| `IsBlack` | 흑건 여부 |
| `WristXMm` | 손목 가로 위치 (mm) |
| `WristYawDeg` / `WristRollDeg` | 손목 각도 (도) |
| `WristPosNormalized` | 0~1 로 정규화한 손목 위치 |
| `Role` | `MELODY` / `INNER` / `BASS` (성부) |
| `PedalDown` | 서스테인 페달 상태 |

---

## 3. 반드시 지켜야 할 것 — 이것만 틀리면 자세가 깨진다

### 3.1 `KeyHoldMs` 를 쓸 것. `DurationMs` 가 아니다.

두 값은 **다른 개념**이다. MIDI 의 note_off 는 **페달로 늘어난 소리의 끝**이고,
손가락이 건반에서 떨어진 시점이 아니다.

`DurationMs` 로 손을 붙이면 **한 손가락이 서로 다른 건반을 동시에 누르는
자세**가 만들어진다 (달빛에서 100건 발생). 엔진은 이미 `KeyHoldMs` 로
순간 충돌을 해소해 둔 상태다 — 하드 제약 위반 0건.

- 손가락 애니메이션 / IK 타깃 → **`KeyHoldMs`**
- 소리 길이 / 페달 이펙트 → `DurationMs`

### 3.2 단위는 mm. UE5 는 cm 다.

좌표·거리는 전부 **mm** 이고, 원점은 **A0(MIDI 21) 건반의 좌측 모서리**다.
UE5 로 넘길 때 **10 으로 나눌 것** (`WristXMm` 포함).

### 3.3 건반 좌표는 직접 계산하지 말 것.

`v5_polyphonic/piano_keyboard.py` 가 **좌표의 유일한 산출 경로**다.
백건 폭은 `164.0/7 = 23.4286mm` 이고, 23.4 로 반올림하면 88키에서
**1.5mm 누적 오차**가 난다. 필요하면 이 모듈을 호출해 CSV 를 뽑아 줄 수 있다.

---

## 4. 다시 만드는 방법

```bash
cd 02_Implementation/01_Fingering
PYTHONIOENCODING=utf-8 python tools/run_batch.py --all --export-ue5   # CSV
PYTHONIOENCODING=utf-8 python tools/render_audio.py --stereo          # WAV
```

Windows 콘솔은 cp949 라 `PYTHONIOENCODING=utf-8` 이 없으면 한글 출력이 깨진다.

---

## 5. 지금 상태 / 한계

- 배치 16/16 성공 · **하드 제약 위반 0건** · 음표 유실 총 1개
- 손 배정 정확도: 달빛 악보 대비 **96.4%**
- 운지 일치율: 달빛 **52.1%** (838음), 기준 코퍼스 **75.2%** (290음)
- **미구현**: 피아노 트랙 자동 선별(요구사항 2.3), 손 크기 프리셋(UC-02),
  아르페지오 분산
- 운지가 아직 약한 곳: **왼손의 좁은 음형**. `01_Design/22_Finger_Balance.md` §7.4

문의는 정근녕. 열이 더 필요하면 `tools/export_datatable.py` 에 추가할 수 있다.
