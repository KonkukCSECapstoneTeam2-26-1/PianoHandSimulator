import mido
import json
import os
import math
from itertools import combinations
from bisect import bisect_right

# 건반 3D 좌표 변환 공유 모듈 (01_Fingering <-> 02_IK 공용)
# 근거: 01_Design/09_Interface_Parameter_Decisions.md
try:
    import piano_keyboard
except ImportError:  # 다른 작업 디렉터리에서 임포트되는 경우 대비
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import piano_keyboard

# 공유 상수 (01/02/03 파트 공용) — 수치의 단일 출처
try:
    import shared_constants
except ImportError:
    import sys as _sys
    _sys.path.insert(0, os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
    import shared_constants

# 손 에셋 실측 모델 (01_Fingering 쪽 단일 출처)
try:
    import hand_model
except ImportError:
    import sys as _sys
    _sys.path.insert(0, os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
    import hand_model

# --- Constants & Anatomical Limits ---
# 수치는 `02_Implementation/01_Fingering/shared_constants.py` 가 단일 출처다.
# 아래 이름들은 기존 소비측(metrics.py·테스트)과의 호환을 위해 그대로 노출한다.
BLACK_KEYS = set(shared_constants.BLACK_KEY_PITCH_CLASSES)

# 피아노 88키 음역 (A0 ~ C8)
PIANO_MIN_PITCH = shared_constants.MIDI_MIN
PIANO_MAX_PITCH = shared_constants.MIDI_MAX

# 손가락 쌍별 최대 허용 반음 간격 (하드 제약)
MAX_SPAN = shared_constants.MAX_SPAN
MAX_THUMB_CROSS = shared_constants.MAX_THUMB_CROSS
CONNECTION_DECAY_MS = shared_constants.CONNECTION_DECAY_MS

# 손목 가동 범위 (도)
WRIST_ROM = {
    "yaw_max": shared_constants.WRIST_YAW_MAX_DEG,
    "roll_max": shared_constants.WRIST_ROLL_MAX_DEG,
}

# 손가락별 손목 기준점 오프셋 (반음, 손목 중심 기준)
FINGER_WRIST_OFFSET_L = shared_constants.FINGER_WRIST_OFFSET_L
FINGER_WRIST_OFFSET_R = shared_constants.FINGER_WRIST_OFFSET_R
ANCHOR_MOVE_THRESHOLD = shared_constants.ANCHOR_MOVE_THRESHOLD
ANCHOR_MOVE_WEIGHT = shared_constants.ANCHOR_MOVE_WEIGHT
ANCHOR_THUMB_RELIEF = shared_constants.ANCHOR_THUMB_RELIEF
SAME_FINGER_REPEAT_PENALTY = shared_constants.SAME_FINGER_REPEAT_PENALTY
THUMB_PIVOT_PINKY_PENALTY = shared_constants.THUMB_PIVOT_PINKY_PENALTY
THUMB_PIVOT_INDEX_PENALTY = shared_constants.THUMB_PIVOT_INDEX_PENALTY
POSITION_QUANTUM = shared_constants.POSITION_QUANTUM
POSITION_BAND = shared_constants.POSITION_BAND
POSITION_REACH_WEIGHT = shared_constants.POSITION_REACH_WEIGHT
POSITION_MOVE_WEIGHT = shared_constants.POSITION_MOVE_WEIGHT

# ── 피아노 교육학 기반 손가락 비용 ───────────────────────────────
FINGER_DIFFICULTY = shared_constants.FINGER_DIFFICULTY
CHORD_DIFFICULTY_SCALE = shared_constants.CHORD_DIFFICULTY_SCALE
SEQ_SHAPE_WEIGHT = shared_constants.SEQ_SHAPE_WEIGHT
STEP_SAME_FINGER_REWARD = shared_constants.STEP_SAME_FINGER_REWARD
LEAP_SAME_FINGER_PENALTY = shared_constants.LEAP_SAME_FINGER_PENALTY
DIRECTION_MISMATCH_PENALTY = shared_constants.DIRECTION_MISMATCH_PENALTY
SEQUENTIAL_STEP_REWARD = shared_constants.SEQUENTIAL_STEP_REWARD
WRIST_MOVE_WEIGHT = shared_constants.WRIST_MOVE_WEIGHT
CROSSING_PENALTY = shared_constants.CROSSING_PENALTY
BLACK_KEY_THUMB_PENALTY = shared_constants.BLACK_KEY_THUMB_PENALTY
BLACK_KEY_PINKY_PENALTY = shared_constants.BLACK_KEY_PINKY_PENALTY

# 성부별 손가락 선호. 실험 시 이 이름들을 바꿔치기한다 (tools/measure_finger_balance.py).
ROLE_AFFINITY = shared_constants.ROLE_AFFINITY
ROLE_AFFINITY_CHORD_ONLY = shared_constants.ROLE_AFFINITY_CHORD_ONLY
HAND_SHAPE_PENALTY = shared_constants.HAND_SHAPE_PENALTY
HAND_SHAPE_FORM = shared_constants.HAND_SHAPE_FORM
HAND_SHAPE_TOLERANCE = shared_constants.HAND_SHAPE_TOLERANCE
CHORD_SHAPE_TOLERANCE = shared_constants.CHORD_SHAPE_TOLERANCE

#: 손가락 쌍의 '자연 간격' (반음). 실측 손의 기준 자세 손끝 위치에서 나온다.
#: 오른손 기준이지만 간격의 절댓값이므로 양손 공통이다.
NATURAL_GAP = {
    (a, b): abs(shared_constants.FINGER_WRIST_OFFSET_R[b]
                - shared_constants.FINGER_WRIST_OFFSET_R[a])
    for a in range(1, 6) for b in range(a + 1, 6)
}


def implied_wrist(notes, f_tuple, hand_id):
    """운지가 암시하는 손목 위치(반음 단위, 화음 평균).

    손가락마다 자연 자세의 손끝 위치가 다르다(`FINGER_WRIST_OFFSET`). 어떤 음을
    어느 손가락으로 누르느냐에 따라 손목이 있어야 할 자리가 달라지므로, 음높이를
    그 offset 만큼 되돌리면 '이 운지라면 손목이 여기 있다' 는 값이 나온다.

    `wrist_move`(음높이 평균)와 달리 **운지에 의존한다.** 그래서 전이 비용에서
    후보를 가를 수 있다. 근거는 `shared_constants.ANCHOR_MOVE_THRESHOLD` 주석.
    """
    off = FINGER_WRIST_OFFSET_R if hand_id == 1 else FINGER_WRIST_OFFSET_L
    return sum(n.pitch - off[f] for n, f in zip(notes, f_tuple)) / len(notes)


def _quantize_pos(anchor):
    """커밋된 손 포지션을 양자화한다. DP 상태에 들어가므로 정수여야 한다.

    양자화 폭 1반음은 측정으로 정했다 — 교과서 음계의 포지션 체류가 ±1.0 에서
    날카롭고 ±2.0 으로 넓혀도 구간이 합쳐지지 않는다
    (`shared_constants.POSITION_QUANTUM` 주석).
    """
    return int(round(anchor / POSITION_QUANTUM))


def connection_decay(prev_notes, curr_notes):
    """연결 벌점에 곱할 감쇠 계수 (0.0~1.0).

    전환 비용의 '연결' 항들은 **앞 음과 이어 치는 상황**을 전제한다. 쉼표가
    길어지면 손이 자유롭게 이동할 수 있으므로 그 전제가 사라진다.

        gap    = (현재 화음의 가장 이른 온셋) − (직전 화음의 발음이 끝나는 시각)
        factor = clamp(1 − gap / CONNECTION_DECAY_MS, 0, 1)

    **`duration_ms`(발음 구간)를 쓴다.** 세 후보를 비교해 고른 결과다.

      · `key_hold_ms` (손가락 점유) — 운지가 정해져야 알 수 있고 DP 는 그 운지를
        정하는 중이다. 순환 의존이라 쓸 수 없다.
      · `required_hold_ms` (페달 고려 최소 점유) — 운지와 무관해 쓸 수 있지만
        **틀린 값이다.** 이 값은 "손가락이 최소한 눌러야 하는 시간" 이라서 페달이
        눌린 구간에서는 MIN_STRIKE_HOLD_MS(30ms)까지 떨어진다. 실제로 이것을 쓴
        첫 구현에서, 레가토로 이어지는 음(실측 간격 1~30ms) 사이에 긴 쉼표가 있는
        것처럼 계산되어 같은 손가락 반복(B9)이 35건 → 666건으로 늘었다.
      · `duration_ms` (발음 구간) — 채택. 앞 음이 다음 음까지 울리고 있으면
        gap <= 0 이 되어 감쇠하지 않는다. 페달로 늘어난 구간도 자동으로
        "이어진 것" 으로 처리되므로 보수적이다 — 감쇠는 **진짜 쉼표에만** 걸린다.

    `CONNECTION_DECAY_MS` 가 0 또는 None 이면 항상 1.0 — 변경 전 동작과 같다.

    한계: 직전 화음만 본다. 더 앞 화음의 음표가 아직 눌려 있어 손이 자유롭지
    않은 경우는 반영하지 않는다. 그 상황은 occupancy_penalty 가 따로 본다.
    근거: 01_Design/13_Cost_Function_Design.md §8
    """
    if not CONNECTION_DECAY_MS:
        return 1.0
    sound_end = max(n.start_ms + n.duration_ms for n in prev_notes)
    gap = min(n.start_ms for n in curr_notes) - sound_end
    if gap <= 0:
        return 1.0
    if gap >= CONNECTION_DECAY_MS:
        return 0.0
    return 1.0 - gap / CONNECTION_DECAY_MS




def _chord_tol():
    """화음 손 모양의 허용폭. None 이면 연속 항과 같은 값을 쓴다.

    근거: shared_constants.CHORD_SHAPE_TOLERANCE 주석.
    """
    return (HAND_SHAPE_TOLERANCE if CHORD_SHAPE_TOLERANCE is None
            else CHORD_SHAPE_TOLERANCE)

def difficulty_sum(f_tuple):
    """약한 손가락 벌점 합. 화음(2음 이상)에서는 배율을 적용한다.

    근거: shared_constants.CHORD_DIFFICULTY_SCALE 주석.
    배율이 1.0 이면 변경 전 식과 비트 단위로 같다.
    """
    total = sum(FINGER_DIFFICULTY[f] for f in f_tuple)
    if len(f_tuple) >= 2 and CHORD_DIFFICULTY_SCALE != 1.0:
        return total * CHORD_DIFFICULTY_SCALE
    return total

def hand_shape_cost(notes, fingers):
    """간격 배분이 손의 자연 모양에서 벗어난 양 (반음 합).

    `MAX_SPAN` 은 상한만 보므로, 그 안에서 간격을 어떻게 나눠 짚을지에 대한
    기준이 없었다. 그 결과 도-미-솔을 1-2-5 로 짚어 중지·약지가 가운데서
    떠 있는 모양이 나왔다 (1-3-5 와 비용이 동률이어서 조합 순서로 갈렸다).

    쌍마다 `|실제 간격 − 자연 간격|` 을 더한다. 호출 측이 가중치를 곱한다.
    상세: `01_Design/22_Finger_Balance.md`
    """
    if len(notes) < 2:
        return 0.0
    devs = []
    for i in range(len(notes)):
        for j in range(i + 1, len(notes)):
            fa, fb = fingers[i], fingers[j]
            if fa == fb:
                continue
            nat = NATURAL_GAP[(fa, fb) if fa < fb else (fb, fa)]
            devs.append(abs(abs(notes[j].pitch - notes[i].pitch) - nat))
    if not devs:
        return 0.0
    # 공식 선택 — 근거는 shared_constants.HAND_SHAPE_FORM 주석
    if HAND_SHAPE_FORM == "max":
        return max(devs)
    if HAND_SHAPE_FORM == "hinge":
        tol = _chord_tol()
        return sum(d for d in (x - tol for x in devs) if d > 0.0)
    if HAND_SHAPE_FORM == "maxhinge":
        return max(0.0, max(devs) - _chord_tol())
    return sum(devs)

# 포지션(5지 묶음) 전환 임계값 (반음)
POSITION_SHIFT_THRESHOLD = shared_constants.POSITION_SHIFT_THRESHOLD

class NoteEvent:
    def __init__(self, pitch, velocity, start_ms, duration_ms, hand,
                 channel=0, program=shared_constants.GM_DEFAULT_PROGRAM,
                 track_index=0, track_name=""):
        self.pitch = pitch
        self.velocity = velocity
        self.start_ms = start_ms
        self.duration_ms = duration_ms
        self.hand = hand
        # 음원 출처 (피아노 트랙 자동 선별용 / 요구사항 2.3).
        # program 은 해당 음표의 타격 시점에 그 채널에 걸려 있던 음색이다.
        self.channel = channel
        self.program = program
        self.track_index = track_index
        self.track_name = track_name
        self.finger = 0
        self.role = "INNER" # Default role
        self.is_black = (pitch % 12) in BLACK_KEYS
        self.pressure = velocity / 127.0
        self.key_depth = self.pressure * 1.0
        # duration_ms(소리 지속)와 손가락 점유를 구분한다.
        # MIDI의 note_off는 Sustain 페달로 길게 늘어난 '소리'의 끝이지,
        # 손가락이 건반에서 떨어진 시점이 아니다. 아래 두 값은 운지 확정 후 채워진다.
        self.key_hold_ms = duration_ms   # 손가락이 실제로 건반을 누르고 있는 시간
        self.pedal_down = False          # 타건 시점에 Sustain 페달(CC64)이 눌려 있었는지
        self.required_hold_ms = duration_ms  # 페달을 고려한 최소 필수 점유 (운지와 무관)
        self.dropped = False             # 순간 단위 충돌 해소에서 제외된 음표
        # 버려진 단계 이름. 어떤 성부가 어느 단계에서 유실되는지 집계하기 위한
        # 기록용이며 운지 결정에는 쓰이지 않는다. (tools/measure_drops.py)
        self.drop_stage = None
        # 타격 시점에 울리던 음 중 최고음인가 (mark_top_voice 가 채운다).
        # 폐기 우선순위에서 낡을 수 있는 role 태그보다 먼저 본다.
        self.is_top_voice = False

    def to_dict(self):
        # 건반 중심 X / 타건 접점 Y / 누름 깊이 반영 Z (공유 모듈 위임)
        # 엄지는 타건 지점이 다르다(건반 앞쪽). 운지가 정해지기 전(finger=0)에는
        # 손가락별 구분 없이 기본 지점을 쓴다.
        target_x, target_y, target_z = piano_keyboard.key_target_position(
            self.pitch, self.key_depth, self.finger or None
        )
        return {
            "pitch": self.pitch,
            "start_ms": round(self.start_ms, 2),
            "duration_ms": round(self.duration_ms, 2),
            # IK는 건반 누름/해제에 key_hold_ms를 써야 한다 (duration_ms는 소리 지속)
            # 내림 처리: 반올림으로 점유 시간이 늘어나 겹침이 되살아나는 것을 방지
            "key_hold_ms": math.floor(self.key_hold_ms * 100) / 100,
            "pedal_down": self.pedal_down,
            "hand": "Left" if self.hand == 0 else "Right",
            "role": self.role,
            "finger": self.finger,
            "pressure": round(self.pressure, 3),
            "key_depth": round(self.key_depth, 3),
            "is_black": self.is_black,
            # 건반 3D 타겟 좌표(mm) — piano_keyboard 모듈이 유일한 산출 경로
            "target_x_mm": round(target_x, 2),
            "target_y_mm": round(target_y, 2),
            "target_z_mm": round(target_z, 2)
        }

# --- 1. MIDI Parser with Voice Tagging ---
def _detect_hand_from_track_name(name: str):
    """트랙 이름에서 왼손/오른손 힌트 추출. 0=Left, 1=Right, None=불명확

    두 가지를 일부러 힌트로 보지 않는다. 둘 다 실곡 측정에서 손 배정을 틀리게
    만든 것이 확인되었다 (15번 문서 4.2.4).

    **한 글자 `l` · `r` 은 쓰지 않는다.** 게임 MIDI 에서 `Marinba-R`/`Marinba-L`,
    `Light Bell-R`/`Light Bell-L`, `R_Harmonica`/`L_Harmonica` 처럼 쓰이는
    한 글자 L/R 은 피아노의 왼손·오른손이 아니라 **스테레오 채널 쌍**이다.
    `Light Bell-L`(음역 84~88)이 왼손으로 가는 식의 오배정이 생긴다.
    왼손·오른손을 실제로 뜻할 때는 `Piano left` 처럼 온전한 단어를 쓴다.

    **양쪽 단어가 함께 있으면 불명확으로 본다.** 기존 코드는 왼손을 먼저 검사해서
    `Bass and Lead`(음역 68~90, 선율 트랙)를 조용히 왼손으로 보냈다. 이 한 건이
    `nds-mkds-titlescreen` 선율 유실 36건의 원인이었다.
    """
    import re
    words = set(re.split(r'[_\s\-]', name.lower()))
    left = bool(words & {'left', 'lh', 'bass', 'lower'})
    right = bool(words & {'right', 'rh', 'treble', 'upper', 'melody', 'lead'})
    if left and right:
        return None
    if left:
        return 0
    if right:
        return 1
    return None

def _find_split_pitch(all_notes):
    """전체 음표 피치 분포에서 밀도가 가장 낮은 지점을 손 분리 기준으로 반환."""
    if not all_notes:
        return 55
    from collections import Counter
    hist = Counter(n.pitch // 1 for n in all_notes)
    # 피아노 연주 범위(40~80)에서 탐색
    min_density, best_pitch = float('inf'), 55
    for p in range(40, 80):
        density = sum(hist.get(q, 0) for q in range(p - 2, p + 3))
        if density < min_density:
            min_density, best_pitch = density, p
    return best_pitch

# ── 피아노 트랙 자동 선별 (요구사항 2.3) ────────────────────────────
# 입력 MIDI 가 피아노 독주 악보라는 보장이 없다. 게임·밴드 편곡 MIDI 에는
# 드럼·베이스·효과음 트랙이 함께 들어 있고, 지금까지는 그 음표가 전부
# 건반 운지 대상으로 들어갔다. 특히 GM 타악 채널은 note 번호가 악기 번호인데
# 그 값이 88키 음역 안에 들어오기 때문에 음역 필터로는 걸러지지 않았다.
#
# 2단계로 거른다.
#   1단계 (무조건) — 건반으로 연주할 수 없는 음원을 제외한다.
#       · GM 타악 채널(10번) : note 번호가 음높이가 아니다
#       · program 112~127    : Percussive / Sound Effects
#   2단계 (조건부) — 1단계를 통과한 음표 중 피아노 음색(program 0~7)이
#       PIANO_ARRANGEMENT_SHARE 이상을 차지하면 **피아노 트랙만** 쓴다.
#       그 비율에 못 미치면 이미 피아노 독주 편곡이 아니므로, 피아노 트랙만
#       남기면 반주와 선율이 함께 날아간다. 그 경우 1단계 결과를 그대로 쓴다.
#
# 임계값 근거: 01_Design/15_Piano_Track_Selection.md (실곡 10곡 전수 측정)
PIANO_ARRANGEMENT_SHARE = 0.80

def _is_unplayable_source(note):
    """건반으로 연주할 수 없는 음원인지 (1단계)."""
    if note.channel == shared_constants.GM_PERCUSSION_CHANNEL:
        return True
    if note.program >= shared_constants.GM_UNPLAYABLE_PROGRAM_MIN:
        return True
    return False

def _is_piano_program(note):
    return (shared_constants.GM_PIANO_PROGRAM_MIN
            <= note.program <= shared_constants.GM_PIANO_PROGRAM_MAX)

def select_piano_sources(all_notes, share_threshold=PIANO_ARRANGEMENT_SHARE,
                         report=None):
    """피아노 연주 대상 음표만 남겨 반환한다 (요구사항 2.3).

    원본 리스트는 바꾸지 않고 새 리스트를 돌려준다.
    `report` 에 dict 를 넘기면 어떤 근거로 몇 개를 빼고 어떤 판정을
    내렸는지 채워 넣는다 (활동서·설계 문서에 쓸 근거).
    """
    if report is None:
        report = {}
    total = len(all_notes)

    playable = [n for n in all_notes if not _is_unplayable_source(n)]
    percussion = sum(1 for n in all_notes
                     if n.channel == shared_constants.GM_PERCUSSION_CHANNEL)
    effects = sum(1 for n in all_notes
                  if n.channel != shared_constants.GM_PERCUSSION_CHANNEL
                  and n.program >= shared_constants.GM_UNPLAYABLE_PROGRAM_MIN)

    piano = [n for n in playable if _is_piano_program(n)]
    share = (len(piano) / len(playable)) if playable else 0.0
    # 피아노 음색이 충분히 지배적일 때만 그 트랙만 남긴다.
    # 음표가 하나도 없으면(피아노 트랙 부재) 판정 자체를 하지 않는다.
    piano_only = bool(piano) and share >= share_threshold
    kept = piano if piano_only else playable

    report.update({
        "total": total,
        "percussion_dropped": percussion,
        "effects_dropped": effects,
        "playable": len(playable),
        "piano_notes": len(piano),
        "piano_share": share,
        "piano_only": piano_only,
        "kept": len(kept),
    })
    return kept

def build_program_timeline(mid):
    """채널별 음색 변경 이력을 파일 전체 시간 순으로 만든다.

    GM 에서 program_change 는 **채널 단위 상태**이고, 그 상태는 파일 전체에
    걸쳐 시간 순으로 바뀐다. 트랙별로 따로 추적하면 format 1 에서 한 채널을
    여러 트랙이 공유할 때 규격과 다른 음색이 잡힌다.

    반환: {channel: [(tick, program), ...]} — tick 오름차순
    """
    timeline = {}
    tick = 0
    for msg in mido.merge_tracks(mid.tracks):
        tick += msg.time
        if msg.type == 'program_change':
            timeline.setdefault(msg.channel, []).append((tick, msg.program))
    return timeline

def program_at(timeline, channel, tick):
    """해당 채널이 그 tick 시점에 쓰고 있던 program.

    앞선 program_change 가 없으면 GM 기본값(0, Acoustic Grand Piano).
    """
    entries = timeline.get(channel)
    if not entries:
        return shared_constants.GM_DEFAULT_PROGRAM
    idx = bisect_right([t for t, _ in entries], tick)
    if idx == 0:
        return shared_constants.GM_DEFAULT_PROGRAM
    return entries[idx - 1][1]

DEFAULT_TEMPO = 500000  # us/beat = 120 BPM

def _build_tempo_map(mid):
    """모든 트랙의 set_tempo를 절대 tick 기준으로 수집하여 [(tick, tempo)] 반환.

    Format 1 MIDI는 템포 이벤트가 별도 트랙(보통 track 0)에만 존재하므로,
    트랙마다 독립적으로 템포를 추적하면 음표 트랙이 템포 변화를 놓친다.
    """
    events = []
    for track in mid.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == 'set_tempo':
                events.append((tick, msg.tempo))
    events.sort(key=lambda e: e[0])

    tempo_map = []
    for tick, tempo in events:
        if tempo_map and tempo_map[-1][0] == tick:
            tempo_map[-1] = (tick, tempo)  # 동일 tick이면 마지막 값 채택
        else:
            tempo_map.append((tick, tempo))

    if not tempo_map or tempo_map[0][0] > 0:
        tempo_map.insert(0, (0, DEFAULT_TEMPO))
    return tempo_map

def _make_tick_to_ms(tempo_map, ticks_per_beat):
    """템포맵 구간별 누적 시간을 선계산하여 tick → ms 변환 함수를 반환."""
    ticks = [t for t, _ in tempo_map]
    cum_ms = [0.0]
    for i in range(1, len(tempo_map)):
        prev_tick, prev_tempo = tempo_map[i - 1]
        cum_ms.append(cum_ms[-1] +
                      mido.tick2second(ticks[i] - prev_tick, ticks_per_beat, prev_tempo) * 1000)

    def tick_to_ms(tick):
        i = bisect_right(ticks, tick) - 1
        seg_tick, seg_tempo = tempo_map[i]
        return cum_ms[i] + mido.tick2second(tick - seg_tick, ticks_per_beat, seg_tempo) * 1000

    return tick_to_ms

def parse_pedal_spans(file_path):
    """Sustain 페달(CC64) 눌림 구간을 [(start_ms, end_ms)] 로 반환.

    CC64 값 >= 64 를 눌림으로 본다 (MIDI 표준 관례).
    페달이 눌린 동안에는 건반에서 손가락을 떼도 소리가 유지되므로,
    손가락 점유 시간(key_hold_ms)을 소리 지속(duration_ms)보다 짧게 잡을 근거가 된다.
    """
    mid = mido.MidiFile(file_path)
    tick_to_ms = _make_tick_to_ms(_build_tempo_map(mid), mid.ticks_per_beat)

    events = []
    for track in mid.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == 'control_change' and msg.control == 64:
                events.append((tick, msg.value))
    events.sort(key=lambda e: e[0])

    spans, down_at = [], None
    last_ms = 0.0
    for tick, value in events:
        t_ms = tick_to_ms(tick)
        last_ms = max(last_ms, t_ms)
        if value >= 64 and down_at is None:
            down_at = t_ms
        elif value < 64 and down_at is not None:
            spans.append((down_at, t_ms))
            down_at = None
    if down_at is not None:          # 페달을 밟은 채 곡이 끝나는 경우
        spans.append((down_at, last_ms))
    return spans

# 타건 자체에 필요한 최소 점유 시간(ms).
# 페달이 처음부터 눌려 있어 건반을 즉시 떼도 되는 경우에도, 건반을 누르는 동작
# 자체에 시간이 걸리므로 하한을 둔다. (화음 그룹화 임계값과 동일한 30ms)
MIN_STRIKE_HOLD_MS = shared_constants.MIN_STRIKE_HOLD_MS

def _merge_spans(spans):
    """겹치거나 맞닿는 구간을 병합해 정렬된 [(a, b)] 반환."""
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged

def compute_required_hold(all_notes, pedal_spans):
    """페달을 고려한 '필수 점유 구간'(ms)을 각 음표에 산출해 넣는다.

    소리는 건반 또는 Sustain 페달 중 하나가 유지한다. 따라서 건반은 발음 구간
    [start, start+duration) 중 **페달이 떠 있는 동안에만** 눌려 있으면 되고,
    페달이 눌린 뒤로는 손가락을 떼도 소리가 이어진다.

    required_hold = (발음 구간 안에서 페달이 떠 있는 마지막 시점) − start

    이 값은 MIDI 음표와 CC64 만으로 결정되므로 **운지 배정과 무관**하다.
    key_hold_ms 는 "같은 손가락/건반이 다시 필요한 시점"에 의존하므로 운지가
    정해져야 알 수 있는데, DP 는 그 운지를 정하는 중이라 순환 의존이 생긴다.
    required_hold 는 그 고리를 끊어, DP 가 시작 전에 "어떤 음표들이 반드시 함께
    눌려 있어야 하는가"를 알 수 있게 한다. (설계안 11번 문서 3.3절)
    """
    spans = _merge_spans(pedal_spans)
    starts = [a for a, _ in spans]

    for note in all_notes:
        s0 = note.start_ms
        e0 = s0 + note.duration_ms

        # 발음 구간과 겹치는 페달 구간을 훑으며 '페달이 떠 있는 마지막 시점'을 찾는다
        up_sup = s0
        cursor = s0
        i = bisect_right(starts, e0) - 1
        lo = max(0, bisect_right(starts, s0) - 1)
        for a, b in spans[lo:i + 1] if i >= lo else []:
            if b <= s0:
                continue
            if a >= e0:
                break
            if a > cursor:          # cursor ~ a 구간은 페달이 떠 있었다
                up_sup = a
            cursor = max(cursor, b)
        if cursor < e0:             # 끝까지 페달이 떠 있다
            up_sup = e0

        required = up_sup - s0
        required = max(required, min(MIN_STRIKE_HOLD_MS, note.duration_ms))
        note.required_hold_ms = min(required, note.duration_ms)

def apply_key_hold_and_pedal(all_notes, pedal_spans):
    """운지 확정 후, 손가락 점유 시간(key_hold_ms)과 페달 상태를 산출.

    같은 손·같은 손가락이 다음 음표에 다시 필요하면, 그 시점에 건반을 떼야 한다.
    따라서 key_hold_ms = min(duration_ms, 다음 동일 손가락 음표의 start - start).
    이로써 '한 손가락이 서로 다른 건반을 동시에 누르는' 물리적 모순을 구조적으로 제거한다.
    소리의 지속은 duration_ms 와 페달이 담당하므로 음악적 정보는 유실되지 않는다.
    """
    spans = sorted(pedal_spans)

    def is_pedal_down(t):
        lo, hi = 0, len(spans) - 1
        while lo <= hi:
            mid_i = (lo + hi) // 2
            a, b = spans[mid_i]
            if t < a:   hi = mid_i - 1
            elif t > b: lo = mid_i + 1
            else:       return True
        return False

    for note in all_notes:
        note.pedal_down = is_pedal_down(note.start_ms)

    clipped = 0

    def _clip_by(key_fn):
        """같은 키로 묶인 음표들에서, 다음 음표가 시작하면 이전 점유를 끝낸다."""
        nonlocal clipped
        buckets = {}
        for note in all_notes:
            if note.finger:
                buckets.setdefault(key_fn(note), []).append(note)
        for notes in buckets.values():
            notes.sort(key=lambda n: n.start_ms)
            for curr, nxt in zip(notes, notes[1:]):
                limit = nxt.start_ms - curr.start_ms
                if limit < curr.key_hold_ms:
                    curr.key_hold_ms = max(limit, 0.0)
                    clipped += 1

    # (1) 같은 손가락 재사용 — 손가락 하나는 한 번에 건반 하나만 누른다
    _clip_by(lambda n: (n.hand, n.finger))
    # (2) 같은 건반 재타격 — 건반 하나는 한 번에 손가락 하나만 누른다.
    #     손가락이 달라도 떼었다가 다시 누르는 것이므로 이전 점유가 끝나야 한다.
    _clip_by(lambda n: (n.hand, n.pitch))

    return clipped

def _chord_time(chord):
    """화음의 기준 시각 = 구성 음표 중 가장 이른 온셋.

    화음 리스트는 pitch 오름차순으로 정렬되어 있으므로 chord[0] 은 '최저음'이지
    '가장 먼저 눌린 음'이 아니다. chord[0].start_ms 를 화음의 시각으로 쓰면
    병합·이관 판정이 실제 시간 관계와 어긋난다.
    """
    return min(n.start_ms for n in chord)

def _dedupe_chord(chord):
    """화음 내 동일 pitch를 하나로 병합한다 (pitch 오름차순 정렬 결과 반환).

    두 트랙이 같은 음을 동시에 연주하는 중복 보이싱(doubling)은 MIDI에서 흔하지만,
    건반 하나는 손가락 하나로만 누른다. 중복을 남기면
      · Monotonicity: 같은 pitch에 서로 다른 손가락이 배정됨
      · Span: 간격 0인 쌍이 생겨 비정상 운지를 유도
      · 화음 크기 부풀림 → 5음 초과로 _trim_chord가 유효 음표를 버림
    이 세 가지가 연쇄적으로 발생한다.
    병합 시 velocity가 큰(더 또렷한) 음표를 남기고, 지속 시간은 가장 긴 값을 취한다.
    """
    best = {}
    for note in chord:
        prev = best.get(note.pitch)
        if prev is None:
            best[note.pitch] = note
        else:
            keep, drop = (note, prev) if note.velocity > prev.velocity else (prev, note)
            # 소리는 둘 중 늦게 끝나는 시점까지 유지된다
            keep.duration_ms = max(
                keep.start_ms + keep.duration_ms, drop.start_ms + drop.duration_ms
            ) - keep.start_ms
            keep.key_hold_ms = keep.duration_ms
            best[note.pitch] = keep
    return sorted(best.values(), key=lambda n: n.pitch)

def parse_midi_to_hand_chords(file_path):
    mid = mido.MidiFile(file_path)
    tick_to_ms = _make_tick_to_ms(_build_tempo_map(mid), mid.ticks_per_beat)
    all_notes = []

    # 채널별 음색 이력 (요구사항 2.3). 음표마다 그 타격 시점에 그 채널에
    # 걸려 있던 program 을 붙인다.
    program_timeline = build_program_timeline(mid)

    # 트랙별로 처리하여 트랙 이름 힌트 활용
    for track_index, track in enumerate(mid.tracks):
        hand_hint = _detect_hand_from_track_name(track.name)
        # pitch별 FIFO 큐: 떼기 전에 같은 음을 재타격하는 경우 선행 음이 유실되지 않도록 함
        active_notes = {}
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == 'note_on' and msg.velocity > 0:
                prog = program_at(program_timeline, msg.channel, tick)
                active_notes.setdefault(msg.note, []).append(
                    (tick, msg.velocity, msg.channel, prog))
            elif (msg.type == 'note_off') or (msg.type == 'note_on' and msg.velocity == 0):
                pending = active_notes.get(msg.note)
                if pending:
                    start_tick, vel, ch, prog = pending.pop(0)
                    start_ms = tick_to_ms(start_tick)
                    # 트랙 힌트가 없으면 -1로 보관 (후처리에서 pitch 기반 결정)
                    all_notes.append(NoteEvent(msg.note, vel, start_ms,
                                               tick_to_ms(tick) - start_ms,
                                               hand_hint if hand_hint is not None else -1,
                                               channel=ch, program=prog,
                                               track_index=track_index,
                                               track_name=track.name))

        # note_off 없이 트랙이 끝난 음표는 트랙 종료 시점에서 닫아 유실을 막음
        end_ms = tick_to_ms(tick)
        for pitch, pending in active_notes.items():
            for start_tick, vel, ch, prog in pending:
                start_ms = tick_to_ms(start_tick)
                all_notes.append(NoteEvent(pitch, vel, start_ms, end_ms - start_ms,
                                           hand_hint if hand_hint is not None else -1,
                                           channel=ch, program=prog,
                                           track_index=track_index,
                                           track_name=track.name))

    # 피아노 트랙 자동 선별 (요구사항 2.3).
    # 음역 필터보다 **먼저** 돌려야 한다. GM 타악 채널의 note 번호는 악기 번호이고
    # 그 값(35~81)이 88키 음역 안에 들어오기 때문에, 음역 필터만으로는 걸러지지
    # 않고 드럼 한 대가 건반 한 개로 운지되어 버린다.
    select_report = {}
    all_notes = select_piano_sources(all_notes, report=select_report)
    if select_report["percussion_dropped"] or select_report["effects_dropped"]:
        print(f"  [선별] 타악 채널 {select_report['percussion_dropped']}개 · "
              f"효과음 {select_report['effects_dropped']}개 제외 "
              f"(전체 {select_report['total']}개 중)")
    if select_report["piano_only"]:
        print(f"  [선별] 피아노 음색 점유율 {select_report['piano_share']*100:.1f}% "
              f"→ 피아노 트랙만 사용 ({select_report['kept']}개)")
    elif select_report["playable"]:
        print(f"  [선별] 피아노 음색 점유율 {select_report['piano_share']*100:.1f}% "
              f"(임계 {PIANO_ARRANGEMENT_SHARE*100:.0f}% 미달) "
              f"→ 연주 가능 트랙 전체 사용 ({select_report['kept']}개)")

    # 피아노 88키 범위(A0~C8) 밖 음표 제거.
    # 선별을 통과한 트랙에도 피아노 음역을 벗어나는 음표(초저역 베이스 등)가
    # 남아 있을 수 있고, 그 음표는 건반 좌표가 정의되지 않는다.
    out_of_range = [n for n in all_notes if not (PIANO_MIN_PITCH <= n.pitch <= PIANO_MAX_PITCH)]
    if out_of_range:
        lo = min(n.pitch for n in out_of_range)
        hi = max(n.pitch for n in out_of_range)
        print(f"  [경고] 88키 범위 밖 음표 {len(out_of_range)}개 제외 "
              f"(pitch {lo}~{hi}, 허용 {PIANO_MIN_PITCH}~{PIANO_MAX_PITCH})")
        all_notes = [n for n in all_notes if PIANO_MIN_PITCH <= n.pitch <= PIANO_MAX_PITCH]

    all_notes.sort(key=lambda x: x.start_ms)

    # 트랙 힌트가 없는 음표(-1)는 피치 기반 동적 분리
    unassigned = [n for n in all_notes if n.hand == -1]
    if unassigned:
        split_pitch = _find_split_pitch(all_notes)
        for n in unassigned:
            n.hand = 1 if n.pitch >= split_pitch else 0

    hand_chords = {0: [], 1: []}
    for h in [0, 1]:
        h_notes = [n for n in all_notes if n.hand == h]
        if not h_notes: continue
        curr_group = [h_notes[0]]
        for i in range(1, len(h_notes)):
            # 동일 온셋 음표는 30ms 윈도우를 넘더라도 반드시 같은 화음에 둔다.
            # (같은 순간에 눌리는 음이 서로 다른 화음으로 갈라지면 물리 제약을
            #  화음 단위로 거는 의미가 사라진다)
            same_onset = h_notes[i].start_ms == curr_group[-1].start_ms
            if same_onset or h_notes[i].start_ms - curr_group[0].start_ms < 30:
                curr_group.append(h_notes[i])
            else:
                curr_group.sort(key=lambda x: x.pitch)
                # Role Tagging
                if h == 1: # Right Hand: Top is Melody
                    for n in curr_group[:-1]: n.role = "INNER"
                    curr_group[-1].role = "MELODY"
                else: # Left Hand: Bottom is Bass
                    curr_group[0].role = "BASS"
                    for n in curr_group[1:]: n.role = "INNER"
                hand_chords[h].append(curr_group)
                curr_group = [h_notes[i]]
        
        curr_group.sort(key=lambda x: x.pitch)
        if h == 1:
            for n in curr_group[:-1]: n.role = "INNER"
            curr_group[-1].role = "MELODY"
        else:
            curr_group[0].role = "BASS"
            for n in curr_group[1:]: n.role = "INNER"
        hand_chords[h].append(curr_group)
    return hand_chords

def _finger_combinations(k, hand_id):
    """화음 음표 수 k에 대한 손가락 조합 (pitch 오름차순 기준)."""
    k = min(k, 5)
    combos = list(combinations(range(1, 6), k))
    if hand_id == 0:  # 왼손: 최저음이 5번, 최고음이 1번
        return [tuple(reversed(c)) for c in combos]
    return combos

def is_chord_playable(chord, hand_id):
    """이 화음을 한 손으로 실제 배정할 수 있는 손가락 조합이 하나라도 있는지 판정.

    span(최고음-최저음)만 보던 기존 기준으로는, 전체 폭은 (1,5)=17반음 이내여도
    내부 음 배치 때문에 어떤 조합으로도 MAX_SPAN을 만족할 수 없는 화음이 통과했다.
    (예: [43, 50, 53, 57, 60] — 폭 17은 허용이지만 f5-f4가 7반음(>6)이 되어 불가)
    그 경우 DP는 +5000 패널티를 물고 물리적으로 불가능한 운지를 출력한다.
    """
    if len(chord) < 2:
        return True
    if len(chord) > 5:
        return False
    for f_tuple in _finger_combinations(len(chord), hand_id):
        ok = True
        for i in range(len(f_tuple)):
            for j in range(i + 1, len(f_tuple)):
                pair = tuple(sorted((f_tuple[i], f_tuple[j])))
                if (chord[j].pitch - chord[i].pitch) > MAX_SPAN.get(pair, 12):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return True
    return False

def mark_top_voice(hand_chords):
    """각 음표가 '타격 시점에 울리던 음 중 최고음'인지 표시한다.

    왜 필요한가. `role` 태그(MELODY / BASS / INNER)는 파싱 시점에 **원래 화음·한 손
    기준**으로 붙고, 이후 화음 병합·손 사이 이동에서 갱신되지 않는다. 그래서
    왼손 화음에 속한 음은 전체 최고음이어도 MELODY 가 될 수 없고, 병합으로 구성이
    바뀌어도 옛 서열이 남는다. 실측(15번 문서 4.2.2)에서 `hand_split` 이 버린
    707개가 태그상 전부 INNER 였는데 그중 48개가 실제로는 그 순간의 최고음이었다.

    여기서 계산하는 값은 태그와 무관하게 **양손 전체**를 보고, 폐기 우선순위를
    정할 때 태그보다 먼저 본다. 선율은 대개 최상성부이므로 이것이 선율 보존의
    직접 기준이 된다.

    '울리고 있다' 의 기준은 소리(duration_ms)다. 손가락 점유가 아니라 소리로 보는
    이유는, 선율선의 연속성은 들리는 음으로 판단해야 하기 때문이다.
    """
    notes = [n for h in (0, 1) for chord in hand_chords[h] for n in chord]
    for n in notes:
        n.is_top_voice = False
    if not notes:
        return

    # 시작 시각 순으로 훑으며 '아직 울리는 음'을 최대 힙으로 유지한다 (O(n log n)).
    # 같은 시각에 시작하는 음은 모두 넣은 뒤에 판정해야 서로를 볼 수 있다.
    import heapq
    notes.sort(key=lambda n: n.start_ms)
    live = []          # (-pitch, end_ms)
    i, total = 0, len(notes)
    while i < total:
        t = notes[i].start_ms
        j = i
        while j < total and notes[j].start_ms == t:
            heapq.heappush(live, (-notes[j].pitch,
                                  notes[j].start_ms + max(notes[j].duration_ms, 1e-9)))
            j += 1
        # 이미 끝난 음은 버린다 (지연 삭제)
        while live and live[0][1] <= t:
            heapq.heappop(live)
        if live:
            top_pitch = -live[0][0]
            for k in range(i, j):
                if notes[k].pitch == top_pitch:
                    notes[k].is_top_voice = True
        i = j

def split_wide_chords_between_hands(hand_chords, max_span=17, max_iter=50, report=None):
    """report: dict 를 넘기면 버려진 음표 수/예시를 기록한다."""
    dropped = []
    changed = True
    iters = 0
    while changed and iters < max_iter:   # 분리↔병합 진동 시 폭주 방지
        changed = False
        iters += 1

        # merge: 매 반복마다 30ms 이내 화음 합치기 (split 후 생긴 조각 포함)
        for h in [0, 1]:
            hand_chords[h].sort(key=_chord_time)
            merged = []
            for chord in hand_chords[h]:
                if merged and _chord_time(chord) - _chord_time(merged[-1]) < 30:
                    merged[-1] = _dedupe_chord(merged[-1] + chord)
                else:
                    merged.append(_dedupe_chord(chord))
            hand_chords[h] = merged

        # split: span 초과 화음을 반대 손으로 분리
        for h in [0, 1]:
            other = 1 - h
            new_chords = []
            for chord in hand_chords[h]:
                # span 한계와 '배정 가능한 손가락 조합 존재' 둘 다 만족해야 통과
                if len(chord) < 2 or (chord[-1].pitch - chord[0].pitch <= max_span
                                      and is_chord_playable(chord, h)):
                    new_chords.append(chord)
                    continue
                changed = True
                gaps = [chord[i+1].pitch - chord[i].pitch for i in range(len(chord)-1)]
                split_idx = gaps.index(max(gaps))
                lower, upper = chord[:split_idx+1], chord[split_idx+1:]
                keep, move = (lower, upper) if h == 0 else (upper, lower)
                new_chords.append(keep)

                # 반대 손에 같은 시간대 화음이 있으면 합쳤을 때 span 미리 체크
                move_time = _chord_time(move)
                existing = next((c for c in hand_chords[other]
                                 if abs(_chord_time(c) - move_time) < 30), None)
                if existing is None:
                    for n in move: n.hand = other
                    hand_chords[other].append(move)
                else:
                    def _fits(chord, hand):
                        return (chord[-1].pitch - chord[0].pitch <= max_span
                                and is_chord_playable(chord, hand))

                    combined = _dedupe_chord(existing + move)
                    if _fits(combined, other):
                        for n in move: n.hand = other
                        hand_chords[other].append(move)
                    else:
                        # 통째로 버리지 않고 최대한 살린다.
                        # 1) 반대 손에 중요도 순으로 한 음씩 넣어 본다.
                        #    최고음(선율선)을 role 태그보다 먼저 본다. 태그는 병합 뒤
                        #    갱신되지 않아 실제 선율을 INNER 로 표시하는 일이 있다
                        #    (15번 문서 4.2.2).
                        order = {"MELODY": 0, "BASS": 1, "INNER": 2}
                        ranked = sorted(move, key=lambda n: (0 if n.is_top_voice else 1,
                                                             order.get(n.role, 2),
                                                             -n.velocity))
                        accepted = []
                        for note in ranked:
                            if _fits(_dedupe_chord(existing + accepted + [note]), other):
                                accepted.append(note)
                        if accepted:
                            for n in accepted: n.hand = other
                            hand_chords[other].append(sorted(accepted, key=lambda n: n.pitch))

                        # 2) 반대 손이 받지 못한 음은 원래 손에 되돌릴 수 있는지 본다.
                        #    분리 지점은 '최대 간격'으로 정해지므로, 연주 가능성 기준으로는
                        #    남은 음 일부가 원래 손에 들어갈 여지가 있다.
                        leftover = [n for n in ranked if n not in accepted]
                        returned = []
                        for note in leftover:
                            if _fits(_dedupe_chord(keep + returned + [note]), h):
                                returned.append(note)
                        if returned:
                            keep.extend(returned)
                            keep.sort(key=lambda n: n.pitch)

                        # 3) 그래도 남으면 버린다 (편곡이 두 손 연주 범위를 넘는 경우)
                        for n in leftover:
                            if n not in returned:
                                n.drop_stage = "hand_split"
                                dropped.append(n)

            hand_chords[h] = sorted(new_chords, key=_chord_time)

    if report is not None:
        report["dropped"] = len(dropped)
        report["dropped_notes"] = dropped
        report["examples"] = [
            f"t={n.start_ms:.0f}ms pitch={n.pitch} ({n.role})" for n in dropped[:5]]
    return hand_chords

# --- 2. Polyphonic DP Solver ---
def _trim_chord(chord, hand_id):
    """화음이 5음 초과일 때 중요 성부(MELODY/BASS) 우선으로 5개만 남김."""
    if len(chord) <= 5:
        return chord
    priority = {"MELODY": 0, "BASS": 1, "INNER": 2}
    sorted_chord = sorted(chord, key=lambda n: (priority[n.role], n.pitch if hand_id == 0 else -n.pitch))
    for n in sorted_chord[5:]:
        n.drop_stage = "chord_trim"
    return sorted(sorted_chord[:5], key=lambda n: n.pitch)

# --- 순간 단위(점유 기반) 제약 파라미터 -----------------------------------
# 설계안: 01_Design/11_Temporal_Constraint_Design.md (3단계)
HELD_DEPTH_LIMIT = 4        # 점유 정보를 기억할 최대 화음 거리 (실측상 96.8% 커버)
DP_BEAM_WIDTH = 120         # 화음당 유지할 최대 상태 수 (상태 폭발 방지)
OCCUPANCY_TOL_MS = 1.0      # 점유 종료 판정 허용오차 (반올림 경계)

OCCUPANCY_SPAN_PENALTY = 5000    # 순간 손 범위 초과 (화음 내 SpanPenalty와 동일 수준)
OCCUPANCY_FINGER_PENALTY = 4000  # 한 손가락이 두 건반
OCCUPANCY_ORDER_PENALTY = 1500   # pitch 순 ↔ 손가락 순 어긋남

# --- 코스트 결합 방식 (13_Cost_Function_Design.md 4절 · 6.3절) ----------------
# 전이 비용을 '하드 제약 위반'(화음 span 5000 · 동시 누름 2500 · 교차 2000 · 순간 점유 위반)과
# '선호도'(나머지 전부)로 나눈 뒤, 경로 전체를 아래 방식 중 하나로 평가한다.
#   "add"     : 위반 + 선호도를 그냥 더한다 (기존 동작, 기본값)
#   "max"     : 경로에서 가장 큰 한 번의 위반을 먼저 비교하고, 같으면 선호도 합으로 비교
#   "product" : 전이마다 실현 가능성 f = 1 / (1 + 위반 / PRODUCT_VIOLATION_SCALE) 를 곱하고,
#               선호도 합 + PRODUCT_VIOLATION_CEILING × (1 − Π f) 로 평가 (위반 비용이 상한에서 포화)
#   "lex"     : (위반한 전이의 개수, 선호도 합) 을 사전식으로 비교
#   "lex_sum" : (위반 크기의 합, 선호도 합) 을 사전식으로 비교
#
# lex · lex_sum 은 2차 발표에서 지도교수가 제시한 순서 — "제약을 가해서 (연주가) 터지는
# 경우를 거르고, 그 다음 코스트로 선택" — 를 그대로 옮긴 것이다. 위반과 선호도를 같은
# 축에 올리지 않으므로, 선호도가 아무리 싸져도 위반 하나를 살 수 없다.
# max · product 와 다른 점은 **위반이 누적된다**는 것이다(6.3절 참조).
#
# 환경 변수 PH_COST_COMBINE 이나 모듈 속성(engine.COST_COMBINE = "max")으로 바꾼다.
COST_COMBINE_MODES = ("add", "max", "product", "lex", "lex_sum")
COST_COMBINE = os.environ.get("PH_COST_COMBINE", "add")
PRODUCT_VIOLATION_SCALE = 1000.0    # 위반 1000 = 실현 가능성 1/2
PRODUCT_VIOLATION_CEILING = 5000.0  # 위반 비용 상한 (화음 span 위반 1건과 같은 수준)

def _occupies_at(note, t_ms):
    """음표가 시각 t 에 아직 건반을 점유하고 있는가.

    점유 길이는 required_hold_ms(페달을 고려한 최소 의무)를 쓴다. key_hold_ms 는
    운지가 정해져야 알 수 있어 DP 중에는 사용할 수 없다. (설계안 3.3절)
    """
    return note.start_ms + note.required_hold_ms > t_ms + OCCUPANCY_TOL_MS

def count_order_violations(items, hand_id):
    """(pitch, finger) 쌍 목록이 손가락 순서 제약(C3)을 어기는 횟수.

    한 순간에 **동시에 눌려 있는** 건반 집합에 대해 쓴다. 두 부분으로 나뉜다.

    **(1) 2~5번의 상호 순서** — pitch 순으로 늘어놓았을 때 손가락 번호도
    단조여야 한다(오른손 증가, 왼손 감소). 어기면 손가락이 서로를 통과한
    자세가 된다.

    **(2) 엄지의 교차량** — 엄지는 손바닥 아래로 들어가므로 다른 손가락보다
    새끼 쪽 건반에 놓일 수 있다(엄지 넘기기). 다만 **무한히는 아니다.**
    `MAX_THUMB_CROSS` 가 실측 손에서 계산한 손가락별 한계이며, 이를 넘으면
    손을 뒤집어야 하는 자세다.

    예전에는 (2) 를 검사하지 않고 엄지를 판정에서 통째로 뺐다. 그래서 1.1초
    동안 소지보다 높은 건반을 잡고 있는 엄지가 통과했다.
    근거와 실측: `01_Design/20_Thumb_Cross_Constraint.md`
    """
    items = sorted(items)
    count = 0

    others = [f for _p, f in items if f != 1]
    for k in range(len(others) - 1):
        if hand_id == 1:
            if others[k] >= others[k + 1]:
                count += 1
        else:
            if others[k] <= others[k + 1]:
                count += 1

    return count + count_thumb_cross_violations(items, hand_id)


def count_thumb_cross_violations(items, hand_id):
    """엄지가 다른 손가락을 `MAX_THUMB_CROSS` 보다 많이 지나친 쌍의 수.

    `count_order_violations` 의 (2) 부분만 따로 뽑은 것이다. 2~5번의 상호 순서는
    "바람직한가" 가 섞인 선호도 성격이 있지만, 이쪽은 실측 손의 기하 한계이므로
    **span 과 같은 등급의 하드 제약**이다. 빔 가지치기(`_state_violates`)가
    이것만 보는 이유다.
    """
    thumbs = [p for p, f in items if f == 1]
    if not thumbs:
        return 0
    count = 0
    for p, f in items:
        if f == 1:
            continue
        limit = MAX_THUMB_CROSS.get(f, 0)
        for tp in thumbs:
            cross = (tp - p) if hand_id == 1 else (p - tp)
            if cross > limit:
                count += 1
    return count


def _state_violates(curr_f, held, curr_chord, chord_sequence, hand_id):
    """이 DP 상태가 하드 제약을 어기는가 (빔 가지치기 정렬용).

    0 = 위반 없음, 1 = 위반. 비용과 달리 '정도'를 재지 않고 있고/없고만 본다.
    불가능은 양이 아니므로 두 번 어긴 상태를 한 번 어긴 상태의 두 배로 다루지 않는다.

    판정 범위는 사후 측정(`_instant_violation`)과 같게 맞춘다. 좁게 보면 '깨끗하다'고
    판단해 남긴 상태가 실제로는 위반인 경우가 생겨, 정렬이 의도대로 동작하지 않는다.
      - 한 손가락이 두 건반을 동시에 (현재 화음 + 아직 눌려 있는 음)
      - 현재 화음과 점유 중인 음을 합친 집합에서 손가락 쌍의 손 범위 초과
      - 엄지가 다른 손가락을 MAX_THUMB_CROSS 보다 많이 지나침
    2~5번의 상호 순서 역전은 선호도 성격이 섞여 있어 제외한다. 엄지 교차량은
    실측 손의 기하 한계이므로 span 과 같은 등급으로 보고 포함한다.
    """
    items = [(n.pitch, f) for n, f in zip(curr_chord, curr_f)]
    for (ci, pi, f) in held:
        try:
            items.append((chord_sequence[ci][pi].pitch, f))
        except (IndexError, AttributeError):
            continue
    fingers = [f for _, f in items]
    if len(fingers) != len(set(fingers)):
        return 1
    items.sort()
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            lim = MAX_SPAN.get(tuple(sorted((items[a][1], items[b][1]))), 12)
            if items[b][0] - items[a][0] > lim:
                return 1
    if count_thumb_cross_violations(items, hand_id):
        return 1
    return 0


def solve_fingering_chord_dp(chord_sequence, hand_id):
    if not chord_sequence: return
    chord_sequence = [_trim_chord(c, hand_id) for c in chord_sequence]

    def get_combinations(k):
        if k > 5:
            k = 5
        combos = list(combinations(range(1, 6), k))
        if hand_id == 0: # Left Hand: Lowest pitch gets highest finger number (5 -> 1)
            return [tuple(reversed(c)) for c in combos]
        return combos

    chord_times = [_chord_time(c) for c in chord_sequence]
    EMPTY_HELD = frozenset()

    def advance_held(held, prev_idx, prev_f, t_now, curr_idx):
        """이전 상태의 점유 집합을 현재 화음 시점으로 갱신.

        - 아직 점유 중이고
        - 화음 거리가 HELD_DEPTH_LIMIT 이내인
        항목만 남기고, 직전 화음에서 새로 이어지는 점유를 더한다.
        항목은 (화음 인덱스, 화음 내 위치, 손가락).
        """
        out = []
        for entry in held:
            ci, pos, fg = entry
            if curr_idx - ci <= HELD_DEPTH_LIMIT and _occupies_at(chord_sequence[ci][pos], t_now):
                out.append(entry)
        prev_chord = chord_sequence[prev_idx]
        for pos, note in enumerate(prev_chord):
            if pos < len(prev_f) and _occupies_at(note, t_now):
                out.append((prev_idx, pos, prev_f[pos]))
        return frozenset(out)

    def occupancy_penalty(curr_chord, curr_f, held):
        """현재 화음 + 아직 눌려 있는 음표를 합쳐 순간 단위 제약을 검사.

        화음 단위 검사만으로는 지속음과의 충돌을 볼 수 없다. 이 함수가 설계안의
        C1(손가락 유일) · C2(손 범위) · C3(순서)를 한 순간에 대해 평가한다.
        """
        if not held:
            return 0
        items = [(n.pitch, f) for n, f in zip(curr_chord, curr_f)]
        items += [(chord_sequence[ci][pos].pitch, fg) for ci, pos, fg in held]
        items.sort()
        fingers = [f for _, f in items]

        penalty = (len(fingers) - len(set(fingers))) * OCCUPANCY_FINGER_PENALTY

        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                limit = MAX_SPAN.get(tuple(sorted((items[a][1], items[b][1]))), 12)
                if items[b][0] - items[a][0] > limit:
                    penalty += OCCUPANCY_SPAN_PENALTY

        # 2~5번의 상호 순서 + 엄지의 교차량 한계. 엄지 넘기기는 정상 주법이지만
        # 지나칠 수 있는 양에는 실측 손 기준 한계가 있다 (count_order_violations 주석).
        penalty += count_order_violations(items, hand_id) * OCCUPANCY_ORDER_PENALTY
        return penalty

    dp = []
    first_chord = chord_sequence[0]
    first_states = {}
    for f_tuple in get_combinations(len(first_chord)):
        is_possible = True
        # 인접 쌍만 보면 비인접 쌍(예: 2-5)의 한계 초과가 통과된다 → 모든 쌍을 검사
        for i in range(len(f_tuple)):
            for j in range(i+1, len(f_tuple)):
                f_pair = tuple(sorted((f_tuple[i], f_tuple[j])))
                if (first_chord[j].pitch - first_chord[i].pitch) > MAX_SPAN.get(f_pair, 12):
                    is_possible = False; break
            if not is_possible: break
        if is_possible:
            cost = (difficulty_sum(f_tuple)
                    + HAND_SHAPE_PENALTY * hand_shape_cost(first_chord, f_tuple))
            first_states[(f_tuple, EMPTY_HELD,
                          _quantize_pos(implied_wrist(first_chord, f_tuple,
                                                      hand_id)))] = (cost, None)

    if not first_states:
        _fb = get_combinations(len(first_chord))[0]
        first_states[(_fb, EMPTY_HELD,
                      _quantize_pos(implied_wrist(first_chord, _fb,
                                                  hand_id)))] = (0, None)
    dp.append(first_states)

    def calc_transition_cost(prev_notes, prev_f_tuple, curr_notes, curr_f_tuple):
        """(전체 비용, 하드 위반분, thumb_turn, 감쇠계수)를 돌려준다.

        뒤의 두 값은 포지션 비용(`position_step`)이 쓴다. 포지션 비용은 DP 상태에
        커밋된 위치를 알아야 하므로 이 함수 안에서 계산할 수 없다.

        전체 비용은 기존 식 그대로다(add 모드의 결과가 바뀌지 않도록 합산 순서도 유지).
        위반분은 결합 방식(COST_COMBINE)이 위반과 선호도를 따로 다룰 때 쓴다.
        """
        penalty = 0
        hard = 0
        # 쉼표 길이에 따라 감쇠하는 '연결' 벌점은 따로 모은다.
        # (현재 화음만 보는 항 — span·성부선호·난이도·손모양 — 은 감쇠하지 않는다)
        link = 0
        link_hard = 0
        # 1. Span Check — 인접 쌍뿐 아니라 모든 손가락 쌍을 검사한다.
        #    인접만 보면 2-3(6) · 3-5(9)가 각각 통과하면서 2-5가 15반음(한계 12)이 되는
        #    물리적으로 불가능한 화음이 DP를 통과한다.
        for i in range(len(curr_f_tuple)):
            for j in range(i+1, len(curr_f_tuple)):
                f_pair = tuple(sorted((curr_f_tuple[i], curr_f_tuple[j])))
                if (curr_notes[j].pitch - curr_notes[i].pitch) > MAX_SPAN.get(f_pair, 12):
                    penalty += 5000
                    hard += 5000

        # 2. Role Affinity (손마다 해부학적으로 다르게 적용)
        #
        # 표는 `shared_constants.ROLE_AFFINITY` 가 단일 출처다.
        #
        # **단음에는 적용하지 않는다.** 성부 선호는 "화음 안에서 어느 음이 위냐" 를
        # 말하는 규칙인데, 오른손 단음은 파싱 단계에서 전부 MELODY 로 태깅되므로
        # (비교 대상이 없는데도 그 순간의 최상성부이기 때문) 선호가 "특정 손가락을
        # 무조건 좋아하는" 규칙으로 변질된다. 실측상 그 결과가 오른손 약지
        # 27.2% · 중지 12.8% 였다. 상세: `01_Design/22_Finger_Balance.md`
        role_penalty = 0
        if not (ROLE_AFFINITY_CHORD_ONLY and len(curr_notes) == 1):
            table = ROLE_AFFINITY[hand_id]
            for i, f in enumerate(curr_f_tuple):
                role_penalty += table.get(curr_notes[i].role, {}).get(f, 0)

        # 3. Melody Continuity
        # step motion(반음~온음)에서 같은 손가락을 유지하면 레가토에 유리 → 보상
        # 반대로 도약(3반음 이상)에서 같은 손가락을 고집하면 손목 이동이 큼 → 패널티
        prev_m_idx = next((i for i, n in enumerate(prev_notes) if n.role == "MELODY"), None)
        curr_m_idx = next((i for i, n in enumerate(curr_notes) if n.role == "MELODY"), None)
        if prev_m_idx is not None and curr_m_idx is not None:
            pm_note, cm_note = prev_notes[prev_m_idx], curr_notes[curr_m_idx]
            pm_f, cm_f = prev_f_tuple[prev_m_idx], curr_f_tuple[curr_m_idx]
            p_dist = abs(cm_note.pitch - pm_note.pitch)
            # 레가토 전제 항 → 쉼표로 감쇠 (connection_decay 주석)
            if 0 < p_dist <= 2 and pm_f == cm_f: link -= STEP_SAME_FINGER_REWARD
            if p_dist >= 3 and pm_f == cm_f:     link += LEAP_SAME_FINGER_PENALTY

        # 5. 동시 누름 충돌 방지
        # 이전 음표가 아직 눌린 상태(duration 내)인데 현재 화음에서 같은 손가락 재사용 시 패널티
        curr_start = curr_notes[0].start_ms
        busy_fingers = {
            prev_f_tuple[i]
            for i, n in enumerate(prev_notes)
            if n.start_ms + n.duration_ms > curr_start
        }
        for f in curr_f_tuple:
            if f in busy_fingers:
                penalty += 2500  # 물리적으로 불가능에 가까움
                hard += 2500

        # 6. 아르페지오 롤링
        # 연속 단음에서 피치 방향과 손가락 방향이 일치해야 자연스러운 롤링
        #
        # thumb_turn 은 아래 기준점 벌점에서도 쓰므로 전이 수준에서 초기화한다.
        # 엄지 교차는 손이 **정당하게** 이동하는 수단이다. 달빛 악보에서도
        # 손가락↔음높이 방향이 어긋난 31건이 전부 엄지 교차였다(어긋남 중 100%).
        thumb_turn = False
        if len(prev_notes) == 1 and len(curr_notes) == 1:
            p_f, c_f = prev_f_tuple[0], curr_f_tuple[0]
            pitch_dir = curr_notes[0].pitch - prev_notes[0].pitch
            if pitch_dir != 0:
                if p_f == c_f:
                    # 단음 연속에서 같은 손가락으로 다른 건반 — 지표 B9.
                    # 기준점 이동 비용과 경쟁한다 (상수 주석 참조).
                    link += SAME_FINGER_REPEAT_PENALTY
                else:
                    # 엄지 넘기기(thumb-under)와 손가락 넘어가기(cross-over)는 스케일·
                    # 아르페지오의 표준 주법이다. 방향이 역전되어 보이지만 정상이므로
                    # 패널티 대상에서 제외하고, 포지션을 다 쓴 뒤에 일어나면 보상한다.
                    #   오른손: 상행 중 엄지로 내려오기 / 하행 중 엄지 위로 넘어가기
                    #   왼손  : 하행 중 엄지로 올라가기 / 상행 중 엄지 아래로 넘어가기
                    if hand_id == 1:
                        thumb_turn = (pitch_dir > 0 and c_f == 1) or (pitch_dir < 0 and p_f == 1)
                    else:
                        thumb_turn = (pitch_dir < 0 and c_f == 1) or (pitch_dir > 0 and p_f == 1)

                    if thumb_turn:
                        # 엄지를 넘기는 '상대 손가락'이 무엇이냐로 자연스러움이 갈린다.
                        # 보상하지 않는다 — 넘기기 자체를 보상하면 1-4-1-4 처럼 두 음마다
                        # 넘기는 운지가 최적이 되어 버린다. 자연스러운 음계는 아래의
                        # '순차 진행 보상'으로 1-2-3 을 쌓은 뒤 넘기도록 유도한다.
                        pivot = p_f if c_f == 1 else c_f
                        if pivot == 5:
                            # 5번 밑으로 엄지를 넘기는 것은 과도한 비틀림
                            link += THUMB_PIVOT_PINKY_PENALTY
                        elif pivot == 2:
                            # 2번에서 넘기면 포지션을 2음만 쓰고 버린다
                            link += THUMB_PIVOT_INDEX_PENALTY
                    else:
                        # 오른손: 상행=손가락 증가, 하행=손가락 감소
                        # 왼손: 상행=손가락 감소(5→1 방향), 하행=손가락 증가
                        rh_mismatch = (hand_id == 1 and ((pitch_dir > 0 and c_f < p_f) or (pitch_dir < 0 and c_f > p_f)))
                        lh_mismatch = (hand_id == 0 and ((pitch_dir > 0 and c_f > p_f) or (pitch_dir < 0 and c_f < p_f)))
                        if rh_mismatch or lh_mismatch:
                            link += DIRECTION_MISMATCH_PENALTY

                    # 순차 진행(반음~온음)에서 손가락이 한 칸씩 이동하면 자연스럽다.
                    # 오른손 상행/왼손 하행은 +1, 그 반대는 -1 방향이 자연스러운 진행이며,
                    # 이 보상이 쌓여야 1-2-3 을 거친 뒤 엄지를 넘기는 표준 음계 운지가 된다.
                    if abs(pitch_dir) <= 2:
                        natural = 1 if ((hand_id == 1) == (pitch_dir > 0)) else -1
                        if c_f - p_f == natural:
                            link -= SEQUENTIAL_STEP_REWARD

                    # 연속 손 모양 — |실제 간격 - 자연 간격|.
                    # hand_shape_cost 와 같은 셈을 시간축에 적용한 것이다.
                    # 같은 손가락은 간격 개념이 없으므로 제외한다
                    # (그쪽은 SAME_FINGER_REPEAT_PENALTY 가 본다).
                    # 연결 항이므로 아래에서 decay 가 곱해진다 — 쉼표로 끊긴 뒤
                    # 손을 들어 옮기는 데는 손 모양 제약이 없다.
                    # 근거: shared_constants.SEQ_SHAPE_WEIGHT 주석
                    # 엄지 넘기기·손가락 넘어가기는 면제한다. 손이 회전하는
                    # 동작이라 정지 자세의 자연 간격이 적용되지 않는다 — 음계의
                    # 3->1(E->F, 1반음)은 NATURAL_GAP[1,3]=3.86 이라 편차 2.86 이
                    # 되어, 표준 음계 운지가 가장 비싼 선택이 된다. 면제 전에는
                    # ref_08_scale 오른손이 100% -> 86.2% 로 깨졌다.
                    if SEQ_SHAPE_WEIGHT and p_f != c_f and not thumb_turn:
                        nat = NATURAL_GAP[(p_f, c_f) if p_f < c_f else (c_f, p_f)]
                        dev = abs(abs(pitch_dir) - nat)
                        # 화음 쪽과 같은 허용폭을 쓴다. 한 쌍뿐이라 sum/max 는
                        # 같지만 허용폭은 의미가 크다 — 음계 걸음(1-2 편차 0.05 ·
                        # 2-3 0.19)이 공짜가 되고 4~5도만 비싸진다. 즉 표준 음계
                        # 운지를 건드리지 않고 인접 쌍 과용만 겨냥할 수 있다.
                        if HAND_SHAPE_FORM in ("hinge", "maxhinge"):
                            dev = max(0.0, dev - HAND_SHAPE_TOLERANCE)
                        link += SEQ_SHAPE_WEIGHT * dev

        # 4. Wrist & Crossing (Standard V4 logic updated for LH)
        p_diff = curr_notes[0].pitch - prev_notes[-1].pitch
        crossings = 0
        if hand_id == 1: # Right Hand
            if p_diff > 0 and curr_f_tuple[0] < prev_f_tuple[-1] and curr_f_tuple[0] != 1: crossings += 1
            if p_diff < 0 and curr_f_tuple[-1] > prev_f_tuple[0] and prev_f_tuple[0] != 1: crossings += 1
        else: # Left Hand (Fingers 5->1)
            if p_diff < 0 and curr_f_tuple[-1] < prev_f_tuple[0] and curr_f_tuple[-1] != 1: crossings += 1
            if p_diff > 0 and curr_f_tuple[0] > prev_f_tuple[-1] and prev_f_tuple[-1] != 1: crossings += 1
        # 쉰 뒤에는 손을 들어 옮기는 것이지 교차가 아니다 → 감쇠 대상
        for _ in range(crossings):
            link += CROSSING_PENALTY
            link_hard += CROSSING_PENALTY

        # wrist_move 는 음높이 평균만 본다 — 한 전이에서 음표가 고정이므로
        # 모든 운지 후보에 같은 값이 더해지고, 따라서 운지 선택에는 영향이 없다.
        # 총비용의 크기에만 들어간다. 운지를 가르는 것은 아래 anchor_move 다.
        wrist_move = abs((sum(n.pitch for n in curr_notes)/len(curr_notes)) - (sum(n.pitch for n in prev_notes)/len(prev_notes)))
        if wrist_move > POSITION_SHIFT_THRESHOLD: penalty += (wrist_move - POSITION_SHIFT_THRESHOLD) * 2

        # 손 기준점 이동 — 운지가 암시하는 손목 위치의 전후 차이.
        # 손가락마다 자연 간격 offset 을 빼므로 **운지에 따라 값이 달라진다.**
        # 근거와 임계값: shared_constants.ANCHOR_MOVE_THRESHOLD 주석.
        anchor_move = abs(implied_wrist(curr_notes, curr_f_tuple, hand_id)
                          - implied_wrist(prev_notes, prev_f_tuple, hand_id))
        # 엄지 교차는 감면한다. 음계·아르페지오에서 손을 옮기는 정상 주법이라
        # 그대로 벌하면 교과서 운지가 비싸진다 — 가중치를 올렸을 때 손실이 전부
        # ref_08_scale 한 곡에 몰렸다(72.4% -> 50.0% at am=8). 다만 전면 면제는
        # 과하다(근거: ANCHOR_THUMB_RELIEF 주석).
        anchor_pen = (max(0.0, anchor_move - ANCHOR_MOVE_THRESHOLD)
                      * ANCHOR_MOVE_WEIGHT)
        if thumb_turn:
            anchor_pen *= (1.0 - ANCHOR_THUMB_RELIEF)

        note_penalty = difficulty_sum(curr_f_tuple)
        for i, f in enumerate(curr_f_tuple):
            if curr_notes[i].is_black and f == 1:
                note_penalty += BLACK_KEY_THUMB_PENALTY
            if curr_notes[i].is_black and f == 5:
                note_penalty += BLACK_KEY_PINKY_PENALTY

        # 7. 손 모양 — 간격 배분이 손의 자연 모양에서 벗어난 양.
        #    MAX_SPAN 은 상한만 보므로 그 안의 배분에는 기준이 없었다
        #    (hand_shape_cost 주석 참조).
        shape = HAND_SHAPE_PENALTY * hand_shape_cost(curr_notes, curr_f_tuple)

        # 연결 항 감쇠. CONNECTION_DECAY_MS 가 0/None 이면 decay == 1.0 이고
        # link 가 정수이므로 link 항은 변경 전 식과 비트 단위로 같다.
        # anchor_pen 도 연결 항이다 — 쉼표로 끊긴 뒤 손을 옮기는 것은 공짜다.
        # ANCHOR_MOVE_WEIGHT == 0 이면 anchor_pen 은 0.0 이고 합은 불변이다.
        decay = connection_decay(prev_notes, curr_notes)
        penalty += link * decay
        penalty += anchor_pen * decay
        hard += link_hard * decay

        return (wrist_move * WRIST_MOVE_WEIGHT + note_penalty + penalty + role_penalty + shape,
                hard, thumb_turn, decay)

    def position_step(pos_q, curr_notes, curr_f_tuple, thumb_turn, decay):
        """커밋된 포지션에서 이 운지를 치는 비용과 갱신된 포지션.

        `anchor_pen`(인접 기준점 차)과 달리 **기억이 있다.** 띠 안에 머무르면
        싸므로, 손을 옮긴 뒤의 음들이 실제로 싸진다 — 그것이 이동의 보상이다.
        상수 주석(shared_constants.POSITION_*)에 측정 근거가 있다.

        가중치가 둘 다 0 이면 비용 0.0 을 돌려주고 포지션만 따라 움직인다.
        """
        if not (POSITION_REACH_WEIGHT or POSITION_MOVE_WEIGHT):
            # 가중치가 둘 다 0 이면 포지션 차원을 아예 접는다. 상수를 돌려주어
            # 상태가 예전처럼 병합되게 한다.
            #
            # 비용이 0 이어도 **포지션이 상태에 들어가면 예전에 병합되던 상태가
            # 분리**되고, 탐색이 넓어져 DP 가 다른(더 싼) 경로를 찾는다. 측정하니
            # B14 자기 비일관성이 8 -> 9 로 나빠졌다(실곡 일치율·최저층·Mgen·
            # 하드·음표는 전부 불변). 비용 함수가 자기 일관성을 완전히 담지
            # 못하기 때문이다. 이득 없는 회귀이므로 접어 둔다.
            return 0.0, 0
        pos = pos_q * POSITION_QUANTUM
        a = implied_wrist(curr_notes, curr_f_tuple, hand_id)
        # **화음은 면제한다.** 화음 안의 손 모양은 이미 `hand_shape_cost` 가
        # 자연 간격 모형으로 재고 있다. 포지션 이탈량을 음별로 재면 같은 것을
        # 두 항이 다르게 모델링해 서로 싸운다. 2026-12-06 곡x손 측정에서 손상이
        # 정확히 그 겹치는 곳에 났다 — ref_02_block_chords 오른손 88.9% ->
        # 72.2%, ref_08_scale 오른손 100% -> 86.2%. 반면 단음 사례(알베르티)는
        # 50.0% -> 75.0% 로 예측대로 올랐다. 그래서 단음 전환에만 건다.
        if len(curr_notes) != 1:
            return 0.0, _quantize_pos(a)
        off = FINGER_WRIST_OFFSET_R if hand_id == 1 else FINGER_WRIST_OFFSET_L
        # **음별 편차의 평균**이다. 평균 기준점의 편차(|mean(...) - pos|)로 처음
        # 구현한 것이 틀렸다 — 평균은 화음 안의 간격 분포를 지우므로, 간격이
        # 엉망이어도 평균만 포지션에 맞으면 공짜가 된다. 그러면 DP 가 간격을
        # 희생해 평균을 맞추는 거래를 얻는다. 2026-12-06 측정: 그 식으로는
        # 화음 간격 어긋남이 12.58% -> 15.2~17.8% 로 상한 0.15 를 넘었다.
        # 단음에서는 두 식이 완전히 같으므로 단음 사례의 동작은 바뀌지 않는다.
        dev = sum(abs(n.pitch - (pos + off[f]))
                  for n, f in zip(curr_notes, curr_f_tuple)) / len(curr_notes)
        if dev <= POSITION_BAND:
            return dev * POSITION_REACH_WEIGHT, pos_q
        cost = (dev - POSITION_BAND) * POSITION_MOVE_WEIGHT
        if thumb_turn:
            cost *= (1.0 - ANCHOR_THUMB_RELIEF)
        return cost * decay, _quantize_pos(a)

    # 경로 누적값 acc = (전체 비용 합, 위반 합, 한 전이의 최대 위반, 실현 가능성 곱,
    #                    위반한 전이의 개수).
    # DP 상태값은 (비교 키, 이전 상태, acc) 이고, 비교 키는 결합 방식에 따라 정해진다.
    mode = COST_COMBINE
    if mode not in COST_COMBINE_MODES:
        raise ValueError(f"COST_COMBINE must be one of {COST_COMBINE_MODES}, got {mode!r}")

    def path_key(acc):
        total, hard_sum, hard_max, feas, hard_count = acc
        if mode == "add":
            return total
        pref = total - hard_sum
        if mode == "max":
            return (hard_max, pref)
        if mode == "lex":
            return (hard_count, pref)
        if mode == "lex_sum":
            return (hard_sum, pref)
        return pref + PRODUCT_VIOLATION_CEILING * (1.0 - feas)

    def extend(acc, transition, occ):
        """경로 누적값에 전이 하나를 더한다. occ(순간 점유 위반)는 전부 하드 제약 위반이다."""
        total, hard_sum, hard_max, feas, hard_count = acc
        trans_total, trans_hard = transition[0], transition[1]
        step_hard = trans_hard + occ
        if step_hard:
            feas *= 1.0 / (1.0 + step_hard / PRODUCT_VIOLATION_SCALE)
            hard_count += 1
        # 합산 순서는 기존 식 (이전 비용 + 전이 비용) + 점유 위반 그대로 — add 모드 결과를 비트 단위로 보존
        return ((total + trans_total) + occ, hard_sum + step_hard,
                max(hard_max, step_hard), feas, hard_count)

    # 첫 화음 상태도 같은 형식으로 바꾼다 (첫 화음은 span 위반 조합을 이미 걸렀으므로 위반 0)
    dp[0] = {s: (path_key(acc), None, acc)
             for s, (c, _) in dp[0].items() for acc in [(c, 0, 0, 1.0, 0)]}

    for c_idx in range(1, len(chord_sequence)):
        curr_chord, prev_chord = chord_sequence[c_idx], chord_sequence[c_idx-1]
        t_now = chord_times[c_idx]
        prev_states = dp[c_idx-1]
        curr_states = {}

        # 이전 상태별로 점유 집합을 한 번만 갱신해 재사용
        advanced = {}
        for st in prev_states:
            prev_f, prev_held = st[0], st[1]
            key = (prev_f, prev_held)
            if key not in advanced:
                advanced[key] = advance_held(prev_held, c_idx - 1, prev_f,
                                             t_now, c_idx)

        # 전이 비용은 (이전 운지, 현재 운지) 에만 의존하므로 포지션별로 다시
        # 계산하지 않는다. 포지션 비용만 상태별로 더한다.
        trans_cache = {}
        for curr_f in get_combinations(len(curr_chord)):
            for prev_state, (_prev_key, _, prev_acc) in prev_states.items():
                prev_f, prev_held, prev_pos = prev_state
                held_now = advanced[(prev_f, prev_held)]
                tkey = (prev_f, curr_f)
                trans = trans_cache.get(tkey)
                if trans is None:
                    trans = calc_transition_cost(prev_chord, prev_f,
                                                 curr_chord, curr_f)
                    trans_cache[tkey] = trans
                pos_cost, new_pos = position_step(prev_pos, curr_chord, curr_f,
                                                  trans[2], trans[3])
                acc = extend(prev_acc,
                             (trans[0] + pos_cost, trans[1]),
                             occupancy_penalty(curr_chord, curr_f, held_now))
                key = path_key(acc)
                state = (curr_f, held_now, new_pos)
                known = curr_states.get(state)
                if known is None or key < known[0]:
                    curr_states[state] = (key, prev_state, acc)

        # 빔 가지치기: 상위 DP_BEAM_WIDTH 개만 유지해 상태 폭발을 막는다.
        # 점유 집합이 상태에 포함되면서 경로마다 서로 다른 상태가 생기므로,
        # 제한하지 않으면 긴 곡에서 상태 수가 급격히 늘어난다.
        #
        # 정렬 기준은 (하드 제약 위반 여부, 비용) 이다. 비용만으로 자르면 위반이 없는
        # 상태가 선호도 때문에 순위에서 밀려 잘려 나가고, 한 번 잘리면 복구되지 않는다.
        # 실측(13_Cost_Function_Design.md 5.4절): ref_04_pedal_arpeggio 에서 위반 없는
        # 상태 455개를 버리면서 위반 있는 상태 1,247개를 남겼다. 연주 가능함이 보장된
        # 입력에서도 일어난다.
        if len(curr_states) > DP_BEAM_WIDTH:
            kept = sorted(
                curr_states.items(),
                key=lambda kv: (_state_violates(kv[0][0], kv[0][1], curr_chord,
                                                chord_sequence, hand_id),
                                kv[1][0]))[:DP_BEAM_WIDTH]
            curr_states = dict(kept)

        dp.append(curr_states)

    # 역추적
    state = min(dp[-1], key=lambda k: dp[-1][k][0])
    for i in range(len(chord_sequence) - 1, -1, -1):
        curr_f = state[0]
        for j, finger in enumerate(curr_f):
            if j < len(chord_sequence[i]):
                chord_sequence[i][j].finger = finger
        state = dp[i][state][1]

def _instant_violation(held, hand_id):
    """이 순간의 점유 집합이 물리 제약을 위반하는가 (C1 유일 / C2 범위 / C3 순서)."""
    items = sorted(((n.pitch, n.finger) for n in held))
    fingers = [f for _, f in items]
    if len(set(fingers)) != len(fingers):
        return True
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            limit = MAX_SPAN.get(tuple(sorted((items[a][1], items[b][1]))), 12)
            if items[b][0] - items[a][0] > limit:
                return True
    # 2~5번의 상호 순서 + 엄지의 교차량 한계 (count_order_violations 주석 참조)
    return count_order_violations(items, hand_id) > 0

def resolve_instant_conflicts(all_notes):
    """순간 단위 물리 제약 위반을 해소한다 (설계안 11번 문서 4단계).

    DP(3단계)는 운지 배정만 바꿀 수 있어, 그 순간의 음표 집합 자체가 연주 불가능한
    경우에는 손을 쓸 수 없다. 실측상 위반의 81.6% 가 그런 경우였다.
    여기서는 '무엇을 눌러야 하는가' 자체를 조정한다.

    처리 순서 (음악적 손실이 적은 것부터):
      1) 점유 단축 — 앞서 눌린 음의 건반을 지금 뗀다. 연주자가 실제로 하는 동작이며
         페달이 눌려 있으면 소리도 유지되므로 손실이 없다.
      2) 소리 희생을 동반한 단축 — 페달이 없으면 건반을 떼는 순간 소리도 끊긴다.
         연주 불가 상태를 유지하는 것보다는 낫다고 보고 허용하되 별도로 집계한다.
      3) drop — 동시에 타건되는 음끼리 충돌해 단축으로 풀 수 없을 때. 성부 중요도가
         낮은 음(INNER → BASS → MELODY)부터 버리며, 버린 사실을 반드시 보고한다.

    점유 단축은 이후 시점의 점유 집합을 줄이기만 하므로 새로운 위반을 만들지 않는다.
    따라서 온셋을 시간순으로 한 번만 훑으면 충분하다.
    """
    stats = {"released": 0, "released_cutting_sound": 0, "sound_cut_ms": 0.0,
             "dropped": 0, "unresolved": 0, "drop_examples": []}

    for hand_id in (0, 1):
        notes = sorted((n for n in all_notes if n.hand == hand_id and n.finger),
                       key=lambda n: n.start_ms)
        if not notes:
            continue
        for t in sorted({n.start_ms for n in notes}):
            held = [n for n in notes
                    if not n.dropped and n.start_ms <= t
                    and n.start_ms + max(n.key_hold_ms, 1e-9) > t + OCCUPANCY_TOL_MS]

            guard = 0
            while len(held) >= 2 and _instant_violation(held, hand_id) and guard < 10:
                guard += 1
                # 단축으로 풀 수 있으려면 '이미 충분히 눌려 있던' 음이어야 한다.
                # 타건 후 MIN_STRIKE_HOLD_MS 도 지나지 않은 음을 떼는 것은 물리적으로
                # 불가능하므로(누르고 떼는 동작 자체에 시간이 든다), 그런 음은
                # 사실상 동시 타건으로 보고 아래 drop 경로로 보낸다.
                carried = [n for n in held
                           if t - n.start_ms >= min(MIN_STRIKE_HOLD_MS, n.duration_ms)]

                if carried:
                    # 1·2) 지금 타건되는 음들의 음역에서 가장 먼 '유지음'을 뗀다
                    fresh = [n.pitch for n in held if n not in carried]  # 방금 눌린 음들
                    center = (sum(fresh) / len(fresh) if fresh
                              else sum(n.pitch for n in held) / len(held))
                    victim = max(carried, key=lambda n: (abs(n.pitch - center), n.start_ms))
                    new_hold = max(0.0, t - victim.start_ms)
                    if new_hold < victim.required_hold_ms - OCCUPANCY_TOL_MS:
                        stats["released_cutting_sound"] += 1
                        stats["sound_cut_ms"] += victim.required_hold_ms - new_hold
                    victim.key_hold_ms = new_hold
                    stats["released"] += 1
                else:
                    # 3) 전부 동시 타건 → 단축으로 풀 수 없으므로 버린다
                    # 최고음(선율선)은 마지막까지 남긴다. role 태그는 그 다음이다.
                    priority = {"INNER": 0, "BASS": 1, "MELODY": 2}
                    center = sum(n.pitch for n in held) / len(held)
                    victim = min(held, key=lambda n: (1 if n.is_top_voice else 0,
                                                      priority.get(n.role, 0),
                                                      -abs(n.pitch - center)))
                    victim.dropped = True
                    victim.drop_stage = "instant_conflict"
                    stats["dropped"] += 1
                    if len(stats["drop_examples"]) < 5:
                        stats["drop_examples"].append(
                            f"{'왼손' if hand_id == 0 else '오른손'} "
                            f"t={t:.0f}ms pitch={victim.pitch} ({victim.role}) "
                            f"점유={[n.pitch for n in held]}")

                held = [n for n in held if not n.dropped
                        and n.start_ms + max(n.key_hold_ms, 1e-9) > t + OCCUPANCY_TOL_MS]

            if len(held) >= 2 and _instant_violation(held, hand_id):
                stats["unresolved"] += 1

    return stats

# --- 3. Wrist Physics ---
def calculate_wrist_rotation_rom(chord_group, hand_id):
    """화음 하나에 대한 손목 회전 **힌트**를 낸다. (yaw, roll) 단위는 도(°).

    이 값은 최종 손목 궤적이 아니다. 궤적을 정하는 것은 IK 쪽이며(설계서 C2),
    운지법은 "이 화음을 치려면 손목이 어느 쪽으로 얼마나 비틀려야 하는가"만 알려 준다.
    운지법만이 아는 정보 — 어느 손가락이 어느 건반을 맡는가 — 에서 나오는 값이라
    IK 가 스스로 계산할 수 없다.

    ── 부호 규약 (두 손 공통) ──────────────────────────────────────────
      yaw  +  = 새끼손가락 쪽으로 돌림,  −  = 엄지 쪽으로 돌림
      roll +  = 엄지 쪽을 들어 올림,     −  = 새끼 쪽을 들어 올림

    오른손은 새끼가 고음 쪽, 왼손은 저음 쪽이라 pitch 기준으로는 방향이 반대다.
    그래서 왼손에 −1 을 곱해 **해부학적 기준(새끼 쪽)으로 부호를 통일**한다.
    IK 는 손의 좌우를 따지지 말고 이 규약 그대로 쓰면 된다.

    ── roll 이 0 이 되는 경우 ──────────────────────────────────────────
    엄지와 소지가 **둘 다** 흑건을 누르면 +12 와 −12 가 상쇄되어 0 이 된다.
    한쪽만 기울일 이유가 없고, 이때는 손 전체가 건반 안쪽(Y+)으로 들어가는 것이
    실제 동작이기 때문이다. 엄지가 흑건인 음 1,758개 중 251개가 이 경우라서
    롤 값이 들어 있는 음은 1,507개다.
    """
    if not chord_group:
        return 0, 0
    _wrist_x, yaw_deg = solve_wrist_pose(chord_group, hand_id)
    return yaw_deg, calculate_wrist_roll(chord_group, hand_id)


def calculate_wrist_roll(chord_group, hand_id):
    """손목 기울기(roll, 도). 흑건을 누르는 손가락 쪽을 들어 올린다.

    yaw 와 달리 최소제곱으로 풀지 않는다. roll 은 손끝의 **좌우·앞뒤** 위치를
    거의 바꾸지 않고 높이만 바꾸기 때문에, 건반 평면 위의 도달 문제로는
    결정되지 않는다. 흑건이 백건보다 12.5 mm 높다는 사실에서 바로 낸다.

    엄지와 소지가 둘 다 흑건이면 +12 와 −12 가 상쇄되어 0 이 된다. 한쪽만
    기울일 이유가 없고, 이때는 손 전체가 건반 안쪽으로 들어가는 것이 실제 동작이다.

    ±12° 라는 크기 자체는 **측정에서 나온 값이 아니다.** 흑건이 백건보다 높다는
    사실에서 방향만 가져온 어림값이다 (흑건 상면 높이는 2026-12-01 에 UE 기준
    7.67 mm 로 바뀌었다). 손끝 높이만 바꾸는 양이라 건반 평면 도달 문제로는
    크기가 결정되지 않는다. 18번 문서 6절 참조.
    """
    if not chord_group:
        return 0
    roll_deg = 0
    thumb = next((n for n in chord_group if n.finger == 1), None)
    pinky = next((n for n in chord_group if n.finger == 5), None)
    if thumb and thumb.is_black:
        roll_deg += 12      # 엄지가 흑건 → 엄지 쪽을 든다
    if pinky and pinky.is_black:
        roll_deg -= 12      # 소지가 흑건 → 소지 쪽을 든다
    roll_deg = max(min(roll_deg * (-1 if hand_id == 0 else 1),
                       WRIST_ROM["roll_max"]), -WRIST_ROM["roll_max"])
    return round(roll_deg, 2)


def solve_wrist_pose(chord_group, hand_id):
    """화음을 칠 때의 손목 자세를 **손가락 배치에서 역산**한다 → (가로 위치 mm, yaw 도).

    ── 무엇이 문제였나 ────────────────────────────────────────────────
    예전에는 손목 가로 위치를 `화음에 속한 건반 X 의 단순 평균` 으로 냈다.
    **어느 손가락이 어느 건반을 맡는지를 전혀 보지 않았다.** 그래서 같은 건반을
    1-2-3 으로 치든 3-4-5 로 치든 손목이 같은 자리에 갔고, 차이는 손가락이
    억지로 벌어져 메울 수밖에 없었다. 실측으로 손끝이 건반에서 평균 21.2 mm
    (백건 한 칸이 23.4 mm) 벗어나 있었고, 절반이 한 칸을 넘었다.
    yaw 도 근거 없는 계수(반음 편차 합 × 2.5)로 내고 있었다.

    ── 어떻게 푸는가 ──────────────────────────────────────────────────
    손을 **기준 자세 그대로의 강체**로 보고, 손목 (가로 위치, 깊이, yaw) 를 움직여
    각 손끝을 자기 건반의 타건 지점에 가장 가깝게 놓는 최소제곱 문제를 푼다.

        최소화  Σ |손끝(손목, yaw, 손가락) − 건반 타건 지점|²  +  λ · yaw²

    깊이(건반 안쪽 방향)까지 함께 맞춘다. 흑건 타건 지점은 백건보다 55 mm 안쪽이라,
    깊이를 빼고 좌우만 보면 손목 회전이 할 일이 거의 없어진다.

    λ(`WRIST_TWIST_PENALTY`)가 없으면 안 된다. 단음·2음 화음은 손끝을 정확히
    올리는 해가 무수히 많아, 벌점이 없으면 실측상 80% 의 화음에서 yaw 가
    한계(±25°)에 고착됐다.

    ── 남는 오차의 뜻 ────────────────────────────────────────────────
    손가락을 기준 자세로 고정했으므로, 남는 오차는 곧 **손가락이 기준 자세에서
    억지로 벗어나야 하는 양**이다. 실제로 그만큼은 손가락이 벌어지거나 굽어서
    메운다(그것은 IK 의 몫이다). 이 값이 작을수록 손 모양이 자연스러워진다.

    깊이는 반환하지 않는다. 건반 좌표의 단일 출처는 02_IK 이고 손목 앞뒤 이동은
    IK 가 자체 계산한다(17번 문서 요청 C → C-1). 여기서는 yaw 를 제대로 풀기
    위한 중간 변수로만 쓴다.
    """
    if not chord_group:
        return 0.0, 0.0

    side = 1.0 if hand_id == 1 else -1.0
    # 손 부호 좌표로 옮긴 목표점 (lat: 새끼 쪽 +, fwd: 건반 안쪽 +)
    targets = [(side * piano_keyboard.key_center_x_mm(n.pitch),
                piano_keyboard.key_touch_y_mm(n.pitch, n.finger),
                n.finger) for n in chord_group]

    lam = shared_constants.WRIST_TWIST_PENALTY
    step = shared_constants.WRIST_YAW_SEARCH_STEP_DEG
    yaw_max = WRIST_ROM["yaw_max"]

    best = None
    steps = int(round(yaw_max / step))
    for i in range(-steps, steps + 1):
        yaw = i * step
        offs = [hand_model.fingertip_offset_mm(f, yaw) for _tl, _tf, f in targets]
        # yaw 를 고정하면 손목 위치는 평균으로 바로 나온다 (최소제곱의 닫힌 해)
        w_lat = sum(t[0] - o[0] for t, o in zip(targets, offs)) / len(targets)
        w_fwd = sum(t[1] - o[1] for t, o in zip(targets, offs)) / len(targets)
        sse = sum((w_lat + o[0] - t[0]) ** 2 + (w_fwd + o[1] - t[1]) ** 2
                  for t, o in zip(targets, offs))
        sse += lam * yaw * yaw
        if best is None or sse < best[0]:
            best = (sse, w_lat, yaw)

    _sse, w_lat, yaw = best
    return round(side * w_lat, 2), round(yaw, 2)


def calculate_wrist_x_mm(chord_group, hand_id=1):
    """화음을 칠 때 손목이 놓일 가로 위치(mm). 원점은 A0(MIDI 21) 좌측 모서리.

    `solve_wrist_pose` 의 가로 성분만 돌려준다. 기존 소비처와의 호환을 위해 남긴다.
    """
    return solve_wrist_pose(chord_group, hand_id)[0]

# --- 4. Main Analysis ---
def analyze_polyphonic(file_path, output_dir=None, drop_report=None):
    """운지법 분석 전체 파이프라인.

    `drop_report` 에 dict 를 넘기면 버려진 음표 객체를 단계별로 담아 준다
    (`tools/measure_drops.py` 용). 운지 결정에는 영향이 없다.
    """
    print(f"Analyzing with Polyphonic Voice Leading (V5): {file_path}...")
    split_report = {}
    hand_chords = parse_midi_to_hand_chords(file_path)
    # 화음 병합·분리 전에 '그 순간의 최고음' 을 표시해 둔다. 폐기 우선순위가
    # 낡은 role 태그 대신 이 값을 먼저 본다 (15번 문서 4.2.2).
    mark_top_voice(hand_chords)
    hand_chords = split_wide_chords_between_hands(hand_chords, report=split_report)
    if split_report.get("dropped"):
        print(f"  [경고] 양손 어디에도 배정할 수 없어 제외한 음표 "
              f"{split_report['dropped']}개 (편곡이 두 손 연주 범위를 넘음)")
        for ex in split_report["examples"]:
            print(f"    [제외] {ex}")
    # 5음 초과 화음은 _trim_chord로 줄인 결과를 그대로 보관한다.
    # (기존에는 DP 내부에서만 잘라, 잘려나간 음표가 finger=0 으로 JSON에 새어나갔음)
    # DP 가 점유 제약을 평가하려면 required_hold 가 먼저 있어야 한다 (설계안 3.3절)
    pedal_spans = parse_pedal_spans(file_path)
    compute_required_hold(
        [n for h in [0, 1] for chord in hand_chords[h] for n in chord], pedal_spans)

    trimmed_out = 0
    trimmed_notes = []
    for h in [0, 1]:
        kept = []
        for chord in hand_chords[h]:
            t = _trim_chord(chord, h)
            trimmed_out += len(chord) - len(t)
            trimmed_notes.extend(n for n in chord if n not in t)
            kept.append(t)
        hand_chords[h] = kept
        solve_fingering_chord_dp(hand_chords[h], h)
    if trimmed_out:
        print(f"  [경고] 5음 초과 화음에서 음표 {trimmed_out}개 제외 (한 손 손가락 5개 한계)")

    # 운지 확정 후: 손가락 점유 시간(key_hold_ms)과 페달 상태 산출
    all_notes = [n for h in [0, 1] for group in hand_chords[h] for n in group]
    compute_required_hold(all_notes, pedal_spans)
    clipped = apply_key_hold_and_pedal(all_notes, pedal_spans)
    print(f"  페달 구간 {len(pedal_spans)}개 / 손가락 점유 보정 {clipped}건")

    # 순간 단위 충돌 해소 (4단계)
    rs = resolve_instant_conflicts(all_notes)
    print(f"  순간 충돌 해소: 점유 단축 {rs['released']}건"
          f" (소리 희생 {rs['released_cutting_sound']}건, {rs['sound_cut_ms']/1000:.1f}s)"
          f" / 음표 제외 {rs['dropped']}개 / 미해결 {rs['unresolved']}시점")
    for ex in rs["drop_examples"]:
        print(f"    [제외] {ex}")

    if drop_report is not None:
        drop_report["hand_split"] = list(split_report.get("dropped_notes", []))
        drop_report["chord_trim"] = trimmed_notes
        drop_report["instant_conflict"] = [n for n in all_notes if n.dropped]
        drop_report["kept"] = [n for n in all_notes if not n.dropped]

    final_notes = []
    for h in [0, 1]:
        for group in hand_chords[h]:
            group = [n for n in group if not n.dropped]   # 4단계에서 제외된 음표
            if not group:
                continue
            wrist_pos = round((sum(n.pitch for n in group)/len(group) - 21) / (108 - 21), 3)
            # 손목 가로 위치와 yaw 는 같은 최소제곱의 해다 — 한 번만 푼다
            wrist_x, yaw = solve_wrist_pose(group, h)
            roll = calculate_wrist_roll(group, h)
            for n in group:
                d = n.to_dict()
                d.update({"wrist_pos_normalized": wrist_pos, "wrist_x_mm": wrist_x,
                          "wrist_yaw_deg": yaw, "wrist_roll_deg": roll})
                final_notes.append(d)
    final_notes.sort(key=lambda x: x["start_ms"])
    
    # 스크립트 위치 기준으로 상위 폴더(01_Fingering) 내의 결과 폴더 지정
    # output_dir 를 주면 그곳에 쓴다 (비교 도구가 results/ 를 덮어쓰지 않도록)
    if output_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.abspath(os.path.join(base_dir, "../results"))
    
    if not os.path.exists(output_dir): os.makedirs(output_dir)
    midi_name = os.path.splitext(os.path.basename(file_path))[0]
    output_path = os.path.join(output_dir, f"{midi_name}_polyphonic_result.json")
    with open(output_path, "w") as f: json.dump(final_notes, f, indent=4)
    print(f"\n--- POLYPHONIC ANALYSIS COMPLETE: {output_path} ---")
    return output_path   # 배치 실행기(tools/run_batch.py)가 결과 경로를 받기 위함

if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    midi_path = os.path.abspath(os.path.join(base_dir, "../assets/midi/deb_clai.mid"))
    
    if os.path.exists(midi_path): analyze_polyphonic(midi_path)
    else: print(f"Error: File not found at {midi_path}")
