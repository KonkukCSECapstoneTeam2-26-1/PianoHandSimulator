# 운지법 엔진 설계 명세서 (Fingering Engine Design Specification)

**프로젝트**: PianoHandSimulator — `01_Fingering` 모듈
**버전**: V5 Polyphonic
**작성일**: 2026년 5월 25일

---

## 1. 목적 및 범위

본 문서는 `piano_fingering_engine.py` (V5)의 설계를 공식적으로 명세한다.
MIDI 데이터를 입력으로 받아 각 음표에 손가락 번호·손목 회전각을 배정하고, UE5 IK 애니메이션 구동을 위한 JSON을 출력하는 전 과정을 대상으로 한다.

---

## 2. 시스템 구조

### 2.1 처리 파이프라인

```
┌─────────────┐
│  MIDI 파일   │
└──────┬──────┘
       │
       ▼
┌──────────────────────────────────────┐
│  Module 1: MIDI Parser               │
│  parse_midi_to_hand_chords()         │
│  · 전 트랙 set_tempo → 템포맵 구성   │
│  · tick → ms 변환 (구간 누적)        │
│  · pitch별 FIFO (재타격 보존)        │
│  · 88키 범위 밖 음표 제외            │
│  · 트랙 이름 → 손 분류               │
│  · 피치 밀도 최저점 → 동적 분리      │
│  · 30ms 그룹화 → 화음 구성          │
│  · 동일 pitch 중복 병합              │
│  · MELODY / BASS / INNER 태깅        │
└──────────────────┬───────────────────┘
                   │  hand_chords: {0: [[NoteEvent...]], 1: [...]}
                   ▼
┌──────────────────────────────────────┐
│  Module 2: Hand Splitter             │
│  split_wide_chords_between_hands()   │
│  · while 루프: split → merge 반복   │
│  · is_chord_playable() 로 가능성 판정│
│  · 불가 시 반대 손 이관 or drop      │
└──────────────────┬───────────────────┘
                   │
                   ▼
┌──────────────────────────────────────┐
│  Module 3: DP Solver                 │
│  solve_fingering_chord_dp()          │
│  · 화음 단위 상태 공간 탐색          │
│  · 6종 비용 함수 합산               │
│  · 역추적으로 최적 경로 확정         │
└──────────────────┬───────────────────┘
                   │  NoteEvent.finger 배정 완료
                   ▼
┌──────────────────────────────────────┐
│  Module 4: Wrist Physics             │
│  calculate_wrist_rotation_rom()      │
│  · Yaw: 건반 위치 vs 손가락 오프셋  │
│  · Roll: 흑건 담당 손가락 여부       │
└──────────────────┬───────────────────┘
                   │
                   ▼
┌──────────────────────────────────────┐
│  Module 5: Key Hold & Pedal          │
│  parse_pedal_spans()                 │
│  apply_key_hold_and_pedal()          │
│  · CC64 페달 구간 추출               │
│  · key_hold_ms = 손가락 점유 시간    │
│    (소리 지속 duration_ms 와 분리)   │
└──────────────────┬───────────────────┘
                   │
                   ▼
┌─────────────┐
│  JSON 출력   │  → UE5 IK 입력
└─────────────┘
```

### 2.2 모듈 인터페이스 명세

| 함수 | 입력 | 출력 | 부수 효과 |
|------|------|------|----------|
| `parse_midi_to_hand_chords(file_path)` | MIDI 파일 경로 | `{0: chord_list, 1: chord_list}` | NoteEvent.role 태깅 |
| `split_wide_chords_between_hands(hand_chords)` | hand_chords dict | hand_chords dict (수정됨) | NoteEvent.hand 재배정 가능 |
| `solve_fingering_chord_dp(chord_sequence, hand_id)` | 화음 리스트, 손 ID | 없음 | NoteEvent.finger 배정 |
| `calculate_wrist_rotation_rom(chord_group, hand_id)` | 화음 그룹, 손 ID | `(yaw_deg, roll_deg)` | 없음 |
| `is_chord_playable(chord, hand_id)` | 화음, 손 ID | `bool` | 없음 |
| `parse_pedal_spans(file_path)` | MIDI 파일 경로 | `[(start_ms, end_ms)]` | 없음 |
| `apply_key_hold_and_pedal(all_notes, pedal_spans)` | 음표 리스트, 페달 구간 | 보정 건수 | NoteEvent.key_hold_ms / pedal_down 설정 |
| `analyze_polyphonic(file_path)` | MIDI 파일 경로 | 없음 | JSON 파일 저장 |

---

## 3. 핵심 데이터 구조

### 3.1 NoteEvent

```
NoteEvent
├── pitch          : int      # MIDI 음고 (21~108)
├── velocity       : int      # 타건 강도 (0~127)
├── start_ms       : float    # 시작 시각 (ms)
├── duration_ms    : float    # 지속 시간 (ms)
├── hand           : int      # 0=왼손, 1=오른손, -1=미분류
├── finger         : int      # 배정 손가락 (1~5), 초기값 0
├── role           : str      # "MELODY" | "BASS" | "INNER"
├── is_black       : bool     # 흑건 여부
├── pressure       : float    # velocity / 127.0
├── key_depth      : float    # 건반 누름 깊이 (애니메이션용)
├── key_hold_ms    : float    # 손가락이 건반을 누르고 있는 시간 (운지 확정 후 산출)
└── pedal_down     : bool     # 타건 시점 Sustain 페달(CC64) 상태
```

### 3.2 화음 그룹 (Chord)

- 타입: `list[NoteEvent]`
- 조건: 동일 손에서 `start_ms` 차이 < 30ms인 음표들
- 정렬: 항상 `pitch` 오름차순 유지

### 3.3 DP 상태 공간

- **상태**: 화음 인덱스 `i`에서의 손가락 배정 튜플 `f = (f₁, f₂, ..., fₖ)`
  - `fⱼ ∈ {1, 2, 3, 4, 5}`, 모든 `fⱼ` 서로 다름
  - 오른손: `f₁ < f₂ < ... < fₖ` (피치 오름차순 = 손가락 번호 오름차순)
  - 왼손: `f₁ > f₂ > ... > fₖ` (피치 오름차순 = 손가락 번호 내림차순)
- **전이**: `dp[i][f] = min over f' { dp[i-1][f'] + cost(chord[i-1], f', chord[i], f) }`
- **초기값**: `dp[0][f] = Σ FINGER_DIFFICULTY[fⱼ]`

---

## 4. 비용 함수 설계

### 4.1 전체 비용 공식

```
cost(prev_chord, prev_f, curr_chord, curr_f)
  = WristMove × 2.0
  + FingerDifficulty(curr_f)
  + BlackKeyPenalty(curr_chord, curr_f)
  + SpanPenalty(curr_chord, curr_f)
  + RoleAffinity(curr_chord, curr_f)
  + MelodyContinuity(prev_chord, prev_f, curr_chord, curr_f)
  + SimultaneousConflict(prev_chord, prev_f, curr_chord)
  + ArpeggioRolling(prev_chord, prev_f, curr_chord, curr_f)
  + CrossingPenalty(prev_chord, prev_f, curr_chord, curr_f)
```

### 4.2 항목별 수치 명세

#### SpanPenalty (해부학적 가동 범위)

화음 내 **모든 손가락 쌍** `(fᵢ, fⱼ)` (i < j) 에 대해 검사한다.
인접 쌍만 검사하면 `2-3`(6반음) · `3-5`(9반음)가 각각 통과하면서
`2-5`가 15반음(한계 12)이 되는 물리적으로 불가능한 화음이 통과한다.

손가락 쌍별 허용 최대 반음 간격. **교육학 기준과 실측 손의 기하 상한 중
작은 쪽**을 쓴다 (2026-11-30, `01_Design/16_Hand_Model_Reconciliation.md`).
교육학 값만 쓰던 때에는 10쌍 중 7쌍이 화면의 손으로는 닿지 않는 간격이었다.

| 손가락 쌍 | 교육학 | 기하 상한 | **적용 (MAX_SPAN)** |
|----------|------|------|------|
| (1,2) | 12 | 9 | **9** |
| (2,3) | 6 | 8 | **6** |
| (3,4) | 5 | 8 | **5** |
| (4,5) | 6 | 7 | **6** |
| (1,3) | 14 | 11 | **11** |
| (1,4) | 15 | 12 | **12** |
| (1,5) | 17 | 12 | **12** |
| (2,4) | 10 | 9 | **9** |
| (2,5) | 12 | 9 | **9** |
| (3,5) | 10 | 8 | **8** |

초과 시 항목당 **+5,000** 패널티.

#### ThumbCrossLimit (엄지 교차 한계)

순간 단위 순서 제약(C3)에서 엄지는 순서 판정에서 빠지지만, **지나칠 수 있는
양에는 한계가 있다.** 같은 실측 손에서 유도한다 (2026-12-01).

| 쌍 | MAX_THUMB_CROSS |
|---|---|
| (1,2) | 4반음 |
| (1,3) | 3반음 |
| (1,4) | 1반음 |
| (1,5) | **0반음** (엄지는 소지를 지나칠 수 없다) |

초과 시 항목당 **+1,500** (`OCCUPANCY_ORDER_PENALTY`).
상세: `01_Design/20_Thumb_Cross_Constraint.md`

#### RoleAffinity (성부별 손가락 선호)

표는 `shared_constants.ROLE_AFFINITY` 가 단일 출처다.
**동시에 2음 이상 누르는 순간에만 적용한다** (`ROLE_AFFINITY_CHORD_ONLY`).
성부 선호는 "화음 안에서 어느 음이 위냐" 를 말하는 규칙인데, 오른손 단음이
파싱 단계에서 전부 MELODY 로 태깅되어(전체의 23.4%) 단음에도 걸리고 있었다.

| 성부 | 손 | 보상(-) / 패널티(+) |
|------|-----|-------------------|
| MELODY | 오른손 f=5 | −8 |
| MELODY | 오른손 f=4 | −4 |
| MELODY | 오른손 f=1 | +20 |
| MELODY | 왼손 f=1 | −12 |
| MELODY | 왼손 f=2 | −6 |
| MELODY | 왼손 f=5 | +15 |
| BASS | 오른손 f=1 | −10 |
| BASS | 왼손 f=5 | −12 |
| INNER | f∈{2,3} | −5 |

오른손 MELODY 값은 2026-12-02 에 바꿨다. 이전에는 f4 −12 · f5 −6 이어서
난이도(+6)를 덮고 **약지가 가장 싼 손가락(−6)** 이 되어 있었다.
난이도 표와 선호 표가 서로 다른 말을 하고 있었던 것이다.
상세: `01_Design/22_Finger_Balance.md`

#### HandShape (간격 배분)

화음 내 **모든 손가락 쌍**에 대해 `|실제 반음 간격 − 자연 간격|` 을 더하고
`HAND_SHAPE_PENALTY`(1.0)를 곱한다. 자연 간격은 실측 손의 기준 자세 손끝
위치에서 나온다 — 1-2 2.05 · 2-3 1.81 · 3-4 2.13 · 4-5 1.10 · 1-3 3.86 반음.

왜 필요한가. `MAX_SPAN` 은 상한만 보므로 그 안의 배분에는 기준이 없었다.
도-미-솔을 1-2-5 와 1-3-5 로 짚는 비용이 **완전히 동률**이어서 조합 생성
순서가 먼저 내놓는 1-2-5 가 뽑혔고, 실측상 3음 이상 화음 운지의 1위(21.3%)
였다. 붙어 있는 1-2 에 4반음을 주고 2-5 에 3반음을 주므로 중지·약지가
가운데서 떠 있는 모양이 된다.

| 운지 | 자연 간격 편차 합 |
|---|---:|
| 1-2-5 | 4.08 |
| **1-3-5** | **0.45** |

가중치 1.0 은 스윕으로 정했다 (`01_Design/22_Finger_Balance.md` 4.2절).

#### MelodyContinuity (레가토 연속성)

멜로디 성부 인접 음표의 피치 거리 `d = |pitch_curr − pitch_prev|`:

| 조건 | 비용 |
|------|------|
| `0 < d ≤ 2` AND 같은 손가락 | **−20** (보상) |
| `d ≥ 3` AND 같은 손가락 | **+30** (패널티) |

#### SimultaneousConflict (동시 누름 방지)

이전 화음 음표 `n`에 대해 `n.start_ms + n.duration_ms > curr_start_ms`이면 `n`에 배정된 손가락은 `busy`. 현재 화음에서 busy 손가락 재사용 시 항목당 **+2,500**.

#### ArpeggioRolling (단음 연속 방향성)

단음→단음 전환(`|prev_chord|=1`, `|curr_chord|=1`)에서:

| 조건 | 비용 |
|------|------|
| 동일 손가락 반복 | **+60** |
| 순차 진행(≤2반음)에서 손가락이 자연스러운 방향으로 한 칸 이동 | **−20** (보상) |
| 엄지 넘기기 — 상대 손가락이 3·4번 | 0 (면제) |
| 엄지 넘기기 — 상대 손가락이 5번 | **+40** (과도한 비틀림) |
| 엄지 넘기기 — 상대 손가락이 2번 | **+20** (포지션 낭비) |
| 그 외 방향 불일치 (오른손 상행에 손가락 감소 등) | **+35** |

**엄지 넘기기(thumb-under) 판정**
- 오른손: 상행 중 현재 손가락이 1번 / 하행 중 이전 손가락이 1번
- 왼손: 하행 중 현재 손가락이 1번 / 상행 중 이전 손가락이 1번

넘기기 자체를 **보상하지 않는다.** 보상하면 `1-4-1-4` 처럼 두 음마다 넘기는 운지가
최적이 되어 버린다 (실제로 그렇게 나왔다). 대신 순차 진행 보상이 쌓이도록 하여
`1-2-3-4` 로 포지션을 다 쓴 뒤 넘기는 운지가 선택되게 한다.

#### CrossingPenalty (손가락 교차 차단)

엄지(1번) 넘기기 외의 손가락 교차 시 **+2,000**.

#### FingerDifficulty & BlackKeyPenalty

| 항목 | 조건 | 비용 |
|------|------|------|
| FingerDifficulty | f=4 | +6 |
| FingerDifficulty | f=5 | +3 |
| BlackKeyPenalty | f=1 AND 흑건 | +25 |
| BlackKeyPenalty | f=5 AND 흑건 | +10 |

---

## 5. 손 분리 알고리즘 설계

### 5.1 우선순위

```
1순위: 트랙 이름 키워드 매칭 (_detect_hand_from_track_name)
   · Left 키워드: left, lh, l, bass, lower → 왼손(0)
   · Right 키워드: right, rh, r, treble, upper, melody, lead → 오른손(1)

2순위: 피치 밀도 최저점 탐색 (_find_split_pitch)
   · 피아노 연주 범위 40~80 MIDI pitch 내
   · 윈도우 크기 5 (±2반음)의 밀도 히스토그램에서 최솟값 위치
   · 해당 pitch 미만 → 왼손, 이상 → 오른손
```

### 5.2 화음 스팬 초과 처리 (split_wide_chords_between_hands)

- **기준**: 다음 둘 중 하나라도 어기면 분리 대상
  1. 한 손 화음의 최고음−최저음 > `max_span` (기본값 17반음)
  2. `is_chord_playable()` 실패 — MAX_SPAN을 모두 만족하는 손가락 조합이 **존재하지 않음**
     (예: `[43, 50, 53, 57, 60]` 은 폭 17로 1번은 통과하나,
      어떤 조합에서도 내부 쌍이 한계를 넘어 연주 불가)
- **분리 방법**: 화음 내 최대 간격 위치에서 이분(Binary Split)
- **이관 조건**:
  - 반대 손에 동일 시간대(30ms 이내) 화음 없음 → 이관
  - 있을 경우 합산 스팬 재검사 → 허용 시 이관, 초과 시 drop
- **수렴 조건**: split·merge 반복 후 모든 화음 스팬 ≤ max_span

---

## 6. 물리 제약 상수 체계

### 6.1 손목 가동 범위 (WRIST_ROM)

| 축 | 범위 | 의미 |
|----|------|------|
| Yaw | ±35.0° | 손목 좌우 회전 |
| Roll | ±20.0° | 손목 기울기 |

### 6.2 손가락-손목 오프셋 (반음 단위)

손목 중심(3번 손가락 기준)으로부터의 오프셋:

| 손가락 | 오른손 | 왼손 |
|--------|--------|------|
| 1 (엄지) | −4 | +4 |
| 2 (검지) | −2 | +2 |
| 3 (중지) | 0 | 0 |
| 4 (약지) | +2 | −2 |
| 5 (새끼) | +4 | −4 |

### 6.3 Wrist Yaw 계산

```
yaw_score = Σ [ (note.pitch − avg_pitch) − OFFSET[note.finger] ]
yaw_deg   = clamp(yaw_score × 2.5 × sign, −35.0, +35.0)
  where sign = +1 (오른손), −1 (왼손)
```

### 6.4 Wrist Roll 계산

```
roll_score = 0
if 엄지(1번)가 흑건: roll_score += 12
if 새끼(5번)가 흑건: roll_score -= 12
roll_deg = clamp(roll_score × sign, −20.0, +20.0)
  where sign = +1 (오른손), −1 (왼손)
```

---

## 7. 출력 JSON 스키마

```json
{
  "pitch":                 int,    // MIDI 음고 (21~108)
  "start_ms":              float,  // 시작 시각 (ms)
  "duration_ms":           float,  // 소리가 울리는 시간 (ms) — 페달로 늘어남
  "key_hold_ms":           float,  // 손가락이 건반을 누르고 있는 시간 (ms) ★IK 사용
  "pedal_down":            bool,   // 타건 시점 Sustain 페달 상태
  "hand":                  string, // "Left" | "Right"
  "role":                  string, // "MELODY" | "BASS" | "INNER"
  "finger":                int,    // 1~5
  "pressure":              float,  // 0.0~1.0 (velocity 기반)
  "key_depth":             float,  // 건반 누름 깊이
  "is_black":              bool,   // 흑건 여부
  "wrist_pos_normalized":  float,  // 0.0~1.0 (88키 기준 손목 위치)
  "wrist_yaw_deg":         float,  // ±35.0°
  "wrist_roll_deg":        float,  // ±20.0°
  "target_x_mm":           float,  // 건반 목표 X (mm) — piano_keyboard 모듈 산출
  "target_y_mm":           float,  // 건반 타건 접점 Y (mm)
  "target_z_mm":           float   // 건반 목표 Z (mm)
}
```

---

## 8. 알려진 설계 이슈 및 개선 계획

| # | 이슈 | 영향 | 개선 방향 |
|---|------|------|----------|
| 1 | MelodyContinuity(항목 3)와 ArpeggioRolling(항목 6)이 단음 연속 구간에서 동시 적용 | 이중 비용 발생 가능 | 단음 구간 감지 플래그로 항목 3 비활성화 |
| 2 | 성부 태깅이 화음 단위 최고/최저음 기반으로만 동작 | 멜로디 선율이 내성부로 오분류될 수 있음 | 인접 화음 간 피치 연속성 추적으로 고도화 |
| 3 | ~~Thumb-under 미지원~~ → **해결 (2026-10-06)**. 방향 불일치 패널티에서 면제하고, 순간 단위 순서 제약에서 엄지를 예외 처리했다. 순차 진행 보상으로 포지션을 다 쓴 뒤 넘기도록 유도한다. 실곡 연속 단음 전환의 12.4% 에서 발생. **단, 그때의 예외 처리에 양의 한계가 없어 2026-12-01 에 이슈 8로 다시 고쳤다** | — | 음계 시작 손가락 선택 등 세부 운지는 추가 조정 여지 있음 |
| 4 | 단일 트랙 MIDI에서 손 분리 정확도가 피치 밀도에 의존 | 교차하는 손 패시지에서 오분류 가능 | 음역 이력(history) 기반 손 추적 보완 |
| 5 | ~~span 제약이 화음 단위로만 적용~~ → **해결 (2026-10-06)**. 제약을 구간 겹침 기준으로 재정의하고 0~4단계를 구현했다. 전 결과 파일 하드 제약 위반 0건. 상세: `01_Design/11_Temporal_Constraint_Design.md` |
| 6 | 화음 스팬/연주 가능성 위반 시 음표 drop. **2026-10-06 개선** — 통째로 버리지 않고 ① 성부 중요도(MELODY→BASS→INNER) 순으로 반대 손에 한 음씩 넣어 보고 ② 받지 못한 음은 원래 손에 되돌릴 수 있는지 재검사한다 | drop 2,525 → **1,394개로 44.8% 복구**. 전체 보존율 80.8% → 85.2% | 남은 1,394개는 아르페지오 분산(온셋 미세 분할)으로 추가 복구 가능 |
| 7 | ~~피아노 트랙 자동 선별(요구사항 2.3) 미구현~~ → **해결 (2026-11-21)**. 원인은 GM 타악 채널(10번)의 note 번호가 음높이가 아니라 악기 번호인데 그 값(35~81)이 88키 음역 안에 들어와 음역 필터를 통과하던 것이었다. 실곡 10곡 중 8곡에 타악 채널이 있었고 최대 69.6%(anicro_am1)가 드럼이었다. 타악 채널·효과음 음색(program 112~127)을 무조건 제외하고, 피아노 음색 점유율이 임계(0.80) 이상일 때만 피아노 트랙만 쓴다. 상세: `01_Design/15_Piano_Track_Selection.md` | 실곡 음표 손실 6.8% → **4.3%**, 3곡은 0%. 기준 코퍼스 12곡 결과 완전 동일(회귀 0) | 요구사항 2.3 의 3번 기준("노트 수 최다 트랙")은 양손 편곡에서 한 손을 잃으므로 채택하지 않았음 — 요구사항 문구 수정 필요 |
| 8 | ~~엄지 교차 면제에 양의 한계가 없음~~ → **해결 (2026-12-01)**. 엄지 넘기기 면제가 '지나가는 동작' 과 '잡고 있는 자세' 에 똑같이 적용돼, 엄지가 소지보다 12반음 위 건반을 1.1초간 누르는 자세가 통과했다. 실측 손에서 유도한 `MAX_THUMB_CROSS` 로 한계를 두었다. 계기는 곽경민의 UE 재생 보고 | 한계 초과 교차 **440쌍 → 0쌍** (25곡). 음표 손실 증가 0(25곡 중 24곡은 남긴 음표 집합까지 동일), 기준 코퍼스 12곡 위반 0 유지. 대가는 점유 단축 +132건(소리 희생 +39.9 s, 전부 실곡·기준 코퍼스는 0 s) | 겹침 지속은 보지 않음 — 한계 이내라도 몇 초씩 유지되는 교차는 IK 결과를 보고 재판단. 상세: `01_Design/20_Thumb_Cross_Constraint.md` |
| 9 | ~~약지·소지가 과도하게 쓰임~~ → **해결 (2026-12-02)**. 재생 화면에서 약지·소지가 어색하다는 보고. 원인 둘: ① 오른손 MELODY 선호(f4 −12)가 난이도(+6)를 덮어 약지가 가장 싼 손가락이 됐고, 그 선호가 단음(전체의 23.4%)에도 걸렸다 ② 화음 간격 배분 기준이 없어 1-2-5 와 1-3-5 가 동률이었고 조합 순서로 1-2-5 가 뽑혔다. 선호 표 수정 + 단음 제외 + HandShape 비용 도입 | 오른손 약지 **27.2% → 13.4%**, 중지 12.8% → 19.4%. 약한 손가락 교대 189 → 37회. 엄지·검지 없는 단음 구간 9.2% → 2.7%. 화음 간격 어긋남 21.7% → 12.0%, 화음 운지 1위가 1-2-5 → 1-3-5. 하드 위반 0 · 음표 손실 증가 0 · 남긴 음표 집합 22곡 전부 동일 | 포지션(5지 묶음) 개념이 없어 음계가 교과서와 완전히 같지는 않음. 엄지 비중 23.7% → 30.2% 는 정답 분포를 모르므로 측정만 남겨 둠. 상세: `01_Design/22_Finger_Balance.md` |

---

## 8-1. 해결된 이슈 (2026-10-05)

| 이슈 | 증상 | 조치 |
|------|------|------|
| 템포맵 미적용 | Format 1에서 `set_tempo`가 음표 트랙에 반영되지 않아 타이밍 58.7% 오차 (드뷔시 '달빛' 244초 → 387초) | 전 트랙 `set_tempo`를 절대 tick으로 수집해 템포맵 구성, 구간 누적시간 선계산 후 이분 탐색 변환. MIDI 13곡 오차 **0.00000 ms** |
| 재타격 음표 유실 | `active_notes[pitch]` dict 덮어쓰기로 음표 유실 (달빛 25개) | pitch별 FIFO 큐로 전환 |
| 미종료 음표 유실 | `note_off` 없이 트랙이 끝나는 음표가 버려짐 | 트랙 종료 시점으로 닫아 복구 |
| 손가락 점유 ≠ 소리 지속 | `duration_ms`를 건반 누름 시간으로 취급. 페달(CC64 327개)을 전부 무시해 한 손가락이 서로 다른 건반을 동시에 누르는 운지 111건 (최대 3000ms) | `key_hold_ms` · `pedal_down` 신설. 같은 손가락 재사용 시점에 점유 종료. **충돌 0건** |
| SpanPenalty 인접 쌍만 검사 | `2-5` 15반음(한계 12) 등 비인접 쌍 위반이 통과 | 모든 손가락 쌍 검사로 교체 |
| 화음 내 pitch 중복 | 중복 보이싱으로 같은 건반에 손가락 2개 배정 → Monotonicity·span 연쇄 붕괴 (`wii` 1427화음 중 558개) | `_dedupe_chord()` 로 병합 (velocity 큰 음표 유지, 지속은 최대값) |
| `_trim_chord` 누출 | 5음 초과분이 `finger=0` 으로 JSON에 출력 | 자른 결과를 보관하고 제외 건수를 경고 출력 |
| 분리 기준이 span 수치 | 폭 17 이내라도 어떤 조합으로도 불가능한 화음이 통과 | `is_chord_playable()` 기반 판정으로 교체 |
| 88키 범위 밖 음표 크래시 | pitch 12에서 `ValueError`로 분석 전체 중단 | 경고 출력 후 제외 |

검증: `02_Implementation/01_Fingering/tools/metrics.py` 기준 **MIDI 13곡 중 12곡 하드 제약 위반 0건**
(남은 1곡 Bohemian Rhapsody 3건은 위 이슈 5번)

---

## 9. UE5 연동 인터페이스 계획 (향후)

```
JSON 출력
    │
    ▼
Python 변환 스크립트
· JSON → UE5 DataTable 포맷 (CSV / 구조체)
· pitch → 건반 액터 매핑 테이블 참조
    │
    ▼
UE5 DataTable
    │
    ▼
AnimBP (Animation Blueprint)
· start_ms / duration_ms → 타임라인 트리거
· finger → Control Rig 본 타겟
· wrist_yaw_deg / wrist_roll_deg → IK Solver 입력
    │
    ▼
MetaHuman Hand Control Rig
```

---

*문서 종료*
