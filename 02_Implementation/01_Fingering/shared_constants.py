"""PianoHandSimulator — 공유 상수 모듈 (Shared Constants)

모든 파트(01_Fingering, 02_IK, 03_Skinning)가 공통으로 참조하는 상수를
한 곳에 모아 관리한다. 각 파트가 자기 가정값으로 계산하던 방식의 불일치를
제거하는 것이 목적이다.

근거 문서
  - `01_Design/09_Interface_Parameter_Decisions.md` — 건반 치수·좌표 확정안
  - `01_Design/03_Interface_Design_Spec.md`         — 파트 간 인터페이스 명세
  - `01_Design/11_Temporal_Constraint_Design.md`    — 시간 구간 기반 물리 제약

단위 규약
  - **길이는 밀리미터(mm)가 기준**이다. UE5 는 cm 를 쓰므로 소비측에서 ÷10 한다.
  - 혼동을 막기 위해 cm 값은 따로 두지 않고 `MM_TO_CM` 으로 환산한다.
    (상수를 양쪽 단위로 중복 정의하면 한쪽만 고쳐져 어긋난다)

변경 이력
  2026-09-14 (W03) : 흑건 Y 오프셋·손가락 오프셋 수치 정의
  2026-09-21 (W04) : 공유 상수 분리, IK 본 이름·프레임레이트 동기화
  2026-10-06 (W06) : 물리 제약을 시간 구간 기준으로 재정의. key_hold_ms 신설
  2026-10-18 (W08) : 아래 수치 3건 정정·1건 신규 (근거: 09번 문서)
                     · 백건 폭  2.3 cm  → 164.0/7 mm  (반올림 시 88키 1.5mm 누적 오차)
                     · 흑건 Y   +3.0 cm → +55.0 mm    (건반 형상에서 도출 불가한 값이었음)
                     · 타이밍   duration_ms → key_hold_ms 기준으로 해제 시점 정정
                     · 흑건 상면 높이 12.5 mm 신규 (IK 의 손목 Z 보간이 참조할 값)
  2026-11-30 (W14) : 손 해부학 상수를 UE5 손 에셋 실측에서 끌어옴 (근거: 16번 문서)
                     · MAX_SPAN  교육학 값 → 교육학 값과 기하 상한 중 작은 쪽
                     · 손목 오프셋  {-4,-2,0,2,4} 어림값 → 기준 자세 손끝 실측
                     · 손목 yaw 한계  35° → 25°  (IK kWristYawLimitDeg 와 일치)
"""
import hand_model

# ── 0. 단위 환산 ──────────────────────────────────────────────────────
MM_TO_CM = 0.1    # 엔진 출력(mm) → UE5(cm)

# ── 1. 피아노 건반 물리 치수 ──────────────────────────────────────────
# 1차 규격값은 '옥타브 폭'이며 백건 폭은 여기서 파생된다.
# 백건 폭을 23.4 로 반올림하면 옥타브가 163.8mm 가 되어 88키 끝에서 약 1.5mm 어긋난다.
OCTAVE_WIDTH_MM = 164.0                          # 백건 7개 폭 (표준 규격)
WHITE_KEY_WIDTH_MM = OCTAVE_WIDTH_MM / 7.0       # = 23.4286 mm
# 흑건 폭은 백건 폭의 비율로 둔다. UE 피아노(`APianoKeyboardActor`)의
# `BlackWidthRatio` = 0.5 와 같은 값이다.
# (예전에는 13.7mm 상수였다. 제조사별 9~14mm 범위 안이지만 UE 가 그리는 건반과 달랐다.)
BLACK_KEY_WIDTH_RATIO = 0.5
BLACK_KEY_WIDTH_MM = WHITE_KEY_WIDTH_MM * BLACK_KEY_WIDTH_RATIO   # = 11.71 mm
WHITE_KEY_LENGTH_MM = 150.0
BLACK_KEY_LENGTH_MM = 95.0

# 백건 상면 대비 흑건 상면 높이.
# **UE 피아노가 실제로 그리는 값**이다 (IK `pressY` 백건 −0.5 / 흑건 −0.35 의 차이
# 0.15 IK 단위 = 7.67 mm. 스펙 문서 3장 '검은 건반이 흰 건반 위로 솟은 높이 0.767 cm').
#
# 주의: 실제 피아노 표준은 12.5 mm 쯤이고 예전 값이 그것이었다. UE 쪽 흑건이
# 표준보다 낮게 그려져 있다. 사실적인 쪽을 원하면 **UE 를 고쳐야** 하고,
# 그때 이 값도 같이 올린다. 지금은 "화면에 있는 피아노"를 따른다.
BLACK_KEY_HEIGHT_MM = 7.67

# 건반 최대 누름 깊이 (key dip). key_depth(0~1) 에 곱해 Z 변위를 얻는다.
MAX_KEY_TRAVEL_MM = 10.0

# ── 2. 타건 접점 Y ────────────────────────────────────────────────────
# 백건 150.0 / 흑건 95.0 이므로 흑건 앞단은 백건 앞단에서 55.0mm 후방에 있다.
# 기존 명세의 '흑건 Y = +3.0cm' 는 이 형상에서 도출될 수 없는 값이었다.
BLACK_KEY_FRONT_Y_MM = WHITE_KEY_LENGTH_MM - BLACK_KEY_LENGTH_MM   # = 55.0

# 타건 접점은 **IK 가 실제로 겨냥하는 지점**에 맞춘다 (`getKeyPosition` ·
# `getFingerPressPosition`). 예전에는 건반 형상에서 "이쯤이 좋겠다"로 정했는데
# (백건 30.0 = 노출 구간 중앙, 흑건 85.0 = 흑건 앞단 + 30.0), IK 는 다른 곳을 눌렀다.
#
# 이 값이 맞아야 하는 이유는 손목 자세 역산(`solve_wrist_pose`) 때문이다.
# 그 식은 손끝이 **실제로 가는 자리**를 목표로 삼아야 yaw 가 옳게 나온다.
# 겨냥점이 틀리면 손목 각도가 그만큼 틀어진다.
#
# IK 값 환산 (1 IK 단위 = 2.3/0.45 = 5.1111 cm):
#   백건  pressX 0.8 단위 = 40.89 mm
#   흑건  pressX 1.3 단위 = 66.44 mm  (흑건 앞단 55.0 에서 11.4 mm 안쪽)
WHITE_TOUCH_Y_MM = 40.89     # IK getKeyPosition pressX 0.8
BLACK_TOUCH_Y_MM = 66.44     # IK getKeyPosition pressX 1.3

# 엄지는 뿌리(CMC)가 손목 쪽에 있어 다른 손가락보다 짧다. IK 는 엄지만
# 건반 앞쪽을 누르게 따로 잡는다 (`getFingerPressPosition`).
#   백건  kThumbPressXWhite 0.3 단위 = 15.33 mm
#   흑건  kBlackKeyFrontX + 0.5cm    = 60.0 mm  (흑건 앞단 55.0 + 5.0)
THUMB_WHITE_TOUCH_Y_MM = 15.33
THUMB_BLACK_TOUCH_Y_MM = 60.0

# ── 3. MIDI 범위 (88건반) ─────────────────────────────────────────────
MIDI_MIN = 21    # A0
MIDI_MAX = 108   # C8
WHITE_KEY_COUNT = 52

# ── 3b. GM 음색 분류 (피아노 트랙 자동 선별용 / 요구사항 2.3) ─────────
# General MIDI 규격에서 10번 채널(0-base 9)은 타악 전용이다.
# 이 채널의 note 번호는 음높이가 아니라 **악기 번호**(35=Bass Drum 등)이므로
# 건반 좌표로 해석할 수 없다. 그런데 값이 35~81 로 88키 범위(21~108) 안에
# 들어오기 때문에 음역 필터만으로는 걸러지지 않는다.
GM_PERCUSSION_CHANNEL = 9

# GM program 0~7 = Piano 계열 (0 Acoustic Grand ~ 7 Clavi)
GM_PIANO_PROGRAM_MIN = 0
GM_PIANO_PROGRAM_MAX = 7

# GM program 112~127 = Percussive(112~119) + Sound Effects(120~127).
# 음고 의미가 없거나 건반 연주 대상이 아닌 효과음 구간이다.
GM_UNPLAYABLE_PROGRAM_MIN = 112

# program_change 메시지가 없는 채널의 기본 음색 (GM 규격: Acoustic Grand Piano)
GM_DEFAULT_PROGRAM = 0

# ── 4. 피치 분류 ──────────────────────────────────────────────────────
BLACK_KEY_PITCH_CLASSES = {1, 3, 6, 8, 10}
WHITE_KEY_PITCH_CLASSES = {0, 2, 4, 5, 7, 9, 11}

# 옥타브 내에서 해당 pitch_class 앞에 있는 백건 수 (백건 인덱스 산출용)
WHITE_BEFORE = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3,
                6: 4, 7: 4, 8: 5, 9: 5, 10: 6, 11: 6}

# ── 5. 손가락 해부학적 제약 ───────────────────────────────────────────
# 손가락 쌍 간 최대 허용 반음 간격 (하드 제약)
# 주의: 인접 쌍만이 아니라 화음 내 **모든 쌍**을 검사해야 한다.
#       인접만 보면 2-3(6) · 3-5(9) 가 각각 통과하면서 2-5 가 15반음이 되는
#       물리적으로 불가능한 화음이 빠져나간다.
#
# 값의 출처는 두 가지이고, **둘 중 작은 쪽**을 쓴다.
#
#   (a) 교육학 기준 — 아래 PEDAGOGICAL_MAX_SPAN. 인접 손가락을 과도하게 벌리는
#       운지를 막는다. 닿더라도 연주상 바람직하지 않은 자세가 있다.
#   (b) 기하 상한 — `hand_model.py` 의 실측 손에서 계산한 도달 가능 간격.
#       손가락을 완전히 편 상태로 계산하므로 넉넉한 상한이고, 이를 넘는 간격은
#       **확실히 불가능**하다.
#
# (a) 만 쓰던 때에는 10쌍 중 7쌍이 (b) 를 넘고 있었다. 즉 운지법이 화면의 손으로는
# 누를 수 없는 화음을 계획하고 있었고, IK 가 맞추지 못해 손가락이 겹치거나
# 뻗은 모양이 나왔다. 상세: `01_Design/16_Hand_Model_Reconciliation.md`
PEDAGOGICAL_MAX_SPAN = {
    (1, 2): 12, (2, 3): 6, (3, 4): 5, (4, 5): 6,
    (1, 3): 14, (1, 4): 15, (1, 5): 17,
    (2, 4): 10, (2, 5): 12, (3, 5): 10,
}

def _geometric_max_span(pair):
    """실측 손에서 그 쌍이 도달할 수 있는 최대 간격 (반음, 내림)."""
    return int(hand_model.max_pair_spread_semitones(
        pair[0], pair[1], OCTAVE_WIDTH_MM))

MAX_SPAN = {pair: min(limit, _geometric_max_span(pair))
            for pair, limit in PEDAGOGICAL_MAX_SPAN.items()}

DEFAULT_MAX_SPAN = 12    # 표에 없는 쌍(같은 손가락 등)의 기본 한계

# 엄지가 다른 손가락을 지나칠 수 있는 최대 반음 — 손가락 순서 제약(C3)의 예외 폭.
#
# 왜 필요한가. 순간 단위 순서 제약에서 **엄지를 판정에서 통째로 빼고 있었다.**
# 엄지 넘기기 중에는 엄지가 다른 손가락보다 새끼 쪽 건반에 놓이는 것이 정상
# 주법이라는 이유였는데, 그 면제가 **잡고 있는 자세**에까지 적용됐다.
# 1.1초 동안 소지보다 높은 건반을 누르고 있는 엄지는 지나가는 동작이 아니라
# 손을 뒤집은 정지 자세다.
#
# 실측(2026-12-01, 25곡 19,860음): 교차쌍 531개가 전부 엄지를 끼고 있었고
# (엄지 무관 쌍 0개), 그중 440개는 아래 기하 한계를 넘었다. 기준 코퍼스
# ref_12_wide_sustain 162개 · ref_04_pedal_arpeggio 1개가 포함되므로
# 입력의 연주 가능성 문제가 아니라 **엔진 정확도 문제**다.
# 상세: `01_Design/20_Thumb_Cross_Constraint.md`
#
# 값은 실측 손(hand_model)과 IK 벌림 한계에서 계산한다 — MAX_SPAN 과 같은 방식.
# 교육학 기준을 따로 두지 않는다. 교차는 '바람직한가' 가 아니라 '닿는가' 의
# 문제이고, 닿는 범위 안이라면 비용 함수의 cross 벌점이 이미 억제하고 있다.
def _geometric_max_thumb_cross(finger):
    """엄지가 그 손가락을 지나칠 수 있는 최대 반음 (내림, 음수는 0)."""
    semis = hand_model.max_thumb_cross_semitones(finger, OCTAVE_WIDTH_MM)
    return max(0, int(semis))

MAX_THUMB_CROSS = {f: _geometric_max_thumb_cross(f) for f in (2, 3, 4, 5)}
#   실측 손 기준 결과: {2: 4, 3: 3, 4: 1, 5: 0} 반음
#   소지가 0 인 것은 엄지가 소지를 아예 지나칠 수 없다는 뜻이다(기하적으로 −0.48 cm).

# 피아노 교육학 기반 손가락 난이도 (DP 비용 항목)
FINGER_DIFFICULTY = {1: 0, 2: 0, 3: 0, 4: 6, 5: 3}

# 포지션(5지 묶음) 전환 임계값 (반음) — 초과 시 손목 이동 비용 가산
POSITION_SHIFT_THRESHOLD = 5

# 타건 동작 자체에 필요한 최소 건반 점유 시간.
# 이보다 짧게 누르고 떼는 것은 물리적으로 불가능하다.
MIN_STRIKE_HOLD_MS = 30.0

# ── 6. 손목 가동 범위 (ROM) ───────────────────────────────────────────

# 손목 비틀림 벌점 (mm² / 도²). 손목 자세를 손가락 배치에서 역산할 때,
# 손끝이 건반에서 벗어난 거리(mm²)와 함께 최소화하는 항이다.
#
# 왜 필요한가. 단음이나 2음 화음은 (손목 위치, yaw) 로 손끝을 건반에 정확히
# 올리는 해가 **무수히 많다.** 벌점이 없으면 그중 아무거나 골라, 실측상 80%
# 의 화음에서 yaw 가 한계(±25°)에 고착됐다. 손이 내내 끝까지 비틀린 자세가 된다.
#
# 값의 근거 (01_Design/18_Wrist_Pose_Solver.md 3절, deb_clai 기준):
#   λ=0    yaw 한계 고착 80.1% — 쓸 수 없음
#   λ=0.5  좌우 잔차 9.6mm · yaw 변화 최대 50.0° — 기존(27.6°)보다 더 들썩임
#   λ=4    좌우 잔차 10.3mm · yaw 변화 최대 26.0° — 잔차·들썩임 모두 기존보다 개선
#   λ=8    좌우 잔차 10.5mm · yaw 변화 최대 14.0° — 회전이 거의 사라짐
# λ=4 는 "손끝 2 mm 를 더 맞추자고 손목을 1° 더 비틀지는 않는다" 정도의 무게다.
WRIST_TWIST_PENALTY = 4.0

# 손목 자세 역산 시 yaw 탐색 간격 (도). 0.5° 가 손끝에 주는 차이는 가장 앞선
# 손가락(중지, 손목에서 약 150 mm) 기준 1.3 mm 다.
WRIST_YAW_SEARCH_STEP_DEG = 0.5

# IK 쪽 한계(`kWristYawLimitDeg` · `kWristRollLimitDeg`)와 같은 값이어야 한다.
# 운지법이 더 넓은 범위를 내보내면 IK 가 잘라 버리므로, 그만큼은 계산만 하고
# 화면에는 반영되지 않는 값이 된다. yaw 는 실제 손목 요측/척측 편위(약 20/30도)를
# 반영해 25 다. (예전 35 는 근거 없는 값이었고 IK 는 25 로 자르고 있었다)
WRIST_YAW_MAX_DEG = hand_model.WRIST_YAW_LIMIT_DEG    # 좌우 회전
WRIST_ROLL_MAX_DEG = hand_model.WRIST_ROLL_LIMIT_DEG  # 기울기

# 손가락별 손목 중심 기준 오프셋 (반음 단위, 3번 중지 = 0)
# 예전 값 {1:-4, 2:-2, 3:0, 4:2, 5:4} 는 균등 간격의 어림값이었다.
# 손 에셋 기준 자세의 손끝 옆 위치에서 끌어온다 — IK 의 쉬는 자세가 같은
# 기준 자세 벌림을 쓰므로, 두 모듈이 같은 위치를 보게 된다.
# 결과: 1 −3.86 · 2 −1.81 · 3 0 · 4 +2.13 · 5 +3.23 (소지가 어림값보다 0.8 안쪽)
FINGER_WRIST_OFFSET_R = {
    f: hand_model.wrist_offset_semitones(f, OCTAVE_WIDTH_MM, hand_id=1)
    for f in (1, 2, 3, 4, 5)}
FINGER_WRIST_OFFSET_L = {
    f: hand_model.wrist_offset_semitones(f, OCTAVE_WIDTH_MM, hand_id=0)
    for f in (1, 2, 3, 4, 5)}

# ── 7. IK 인터페이스 — UE5 본(bone) 이름 매핑 ─────────────────────────
BONE_NAME_R = {1: "thumb_03_r", 2: "index_03_r", 3: "middle_03_r",
               4: "ring_03_r",  5: "pinky_03_r"}
BONE_NAME_L = {1: "thumb_03_l", 2: "index_03_l", 3: "middle_03_l",
               4: "ring_03_l",  5: "pinky_03_l"}

# UE5 AnimSequence 출력 프레임레이트
IK_FRAME_RATE = 30   # fps

# ── 8. IK 타이밍 프로토콜 ─────────────────────────────────────────────
# ★ 해제 시점은 duration_ms 가 아니라 key_hold_ms 기준이다.
#   duration_ms 는 Sustain 페달로 늘어난 '소리'의 지속이며, 손가락은 그보다 먼저
#   건반에서 떨어진다. duration_ms 로 건반을 떼면 한 손가락이 서로 다른 건반을
#   동시에 누르는 자세가 만들어진다. (드뷔시 '달빛'에서 111건 발생)
#
#   t = start_ms
#       Fingertip → Target Position 도달 완료
#       Z = (흑건 ? BLACK_KEY_HEIGHT_MM : 0.0) − key_depth × MAX_KEY_TRAVEL_MM
#
#   t = start_ms ~ (start_ms + key_hold_ms)
#       해당 위치 유지
#
#   t = start_ms + key_hold_ms
#       Fingertip Z → 건반 상면 복귀 (백건 0 / 흑건 BLACK_KEY_HEIGHT_MM)
#       복귀 속도 = (1.0 − pressure) 에 반비례 (강타일수록 천천히 복귀)
#
#   t = start_ms + duration_ms
#       소리 종료. pedal_down=true 면 손가락이 떨어진 뒤에도 이 시점까지 울린다.
#       → 오디오 측에서만 처리하며 손 자세와 무관하다.
#
#   항상 key_hold_ms ≤ duration_ms 가 성립한다.

# ── 9. pitch → 건반 3D 좌표 변환 ──────────────────────────────────────
# 변환 식은 본 모듈이 아니라 `v5_polyphonic/piano_keyboard.py` 가 **유일하게** 구현한다.
# 상수를 복제하지 말고 그 모듈의 함수를 호출할 것.
#
#   X : A0(MIDI 21) 좌측 모서리 = 0, 고음 방향으로 증가
#       백건 = white_key_index × WHITE_KEY_WIDTH_MM + WHITE_KEY_WIDTH_MM / 2
#       흑건 = (좌측 인접 백건 인덱스 + 1) × WHITE_KEY_WIDTH_MM   (두 백건의 경계)
#   Y : 백건 앞단 = 0, 건반 안쪽으로 증가 (WHITE/BLACK_TOUCH_Y_MM)
#   Z : 백건 상면 = 0, 위쪽이 양(+)
