"""손 모델 — UE5 손 에셋 실측값 (01_Fingering ↔ 02_IK 공용)

## 출처

`SKM_MH_Hand_R_Dense`(MetaHuman) 오른손의 기준 자세(reference pose)를 UE 에디터에서
직접 잰 값이다. 측정·정리는 곽경민(2026-11-30).

- 측정 스크립트: `06_Project/pianohand_simulator/Scripts/dump_hand_bones.py`
- 측정 정리: `06_Project/pianohand_simulator/Docs/Kyungmin/Hand_Asset_Measurements.md`
- IK 쪽 반영: `02_Implementation/02_IK/src/Vulkan_IK_Tutorial.cpp`
  (`kSegmentCm` · `kRootCm` · `kRefAbdDeg` · 관절 한계)

**이 수치는 "표준 성인 손"이 아니라 화면에 실제로 그려지는 그 손이다.**
운지법이 이 손으로 불가능한 자세를 계획하면 IK 가 맞출 수 없고, 손가락이
겹치거나 뻗은 모양이 나온다. 그래서 운지법 쪽 해부학 상수도 이 값에서 끌어와야 한다.

## 좌표계

손목(`hand_r`)이 원점인 오른손 기준. 단위 cm, 각도 도.

| 축 | 정의 |
|---|---|
| `fwd` 앞 | 손목 → 중지 뿌리 |
| `lat` 옆 | 검지 뿌리 → 소지 뿌리. **+ = 새끼 쪽** |
| `palm` 손바닥 | 위 둘과 직교. + = 손바닥 쪽(연주 시 아래) |

왼손은 `lat` 부호가 반대다.

## 손가락 번호

피아노 관례를 따른다. 1 = 엄지 … 5 = 소지.
엄지는 손허리뼈 전용 뼈가 없어 마디가 한 칸 밀린다
(`thumb_01` = 손허리뼈/CMC, `_02` = 첫마디/MCP, `_03` = 끝마디/IP).
"""
import math

# ── 1. 마디 길이 (cm) ────────────────────────────────────────────────
# (첫마디, 중간마디, 끝마디). 엄지는 (손허리뼈, 첫마디, 끝마디).
# 끝마디는 뼈가 없어 _03 축에서 1 cm 안의 가장 먼 피부 정점(손톱 끝)까지 잰 값이다.
SEGMENT_CM = {
    1: (4.08, 2.39, 2.59),
    2: (4.01, 1.96, 2.13),
    3: (4.33, 2.56, 1.98),
    4: (3.74, 2.84, 1.80),
    5: (2.55, 1.56, 1.92),
}

# ── 2. 손가락 뿌리 위치 (손 좌표계 cm) ───────────────────────────────
# 엄지는 CMC, 나머지는 MCP. 뿌리 줄은 일직선이 아니라 새끼 쪽으로 갈수록
# 손목 쪽으로 물러나고(소지는 중지보다 1.35 뒤), 검지·소지는 조금 아래에 있다.
ROOT_CM = {
    1: (2.03, -1.92, 1.78),
    2: (7.81, -1.92, 0.89),
    3: (7.65,  0.00, 0.00),
    4: (6.98,  1.87, 0.21),
    5: (6.30,  3.47, 0.89),
}

# ── 3. 기준 자세 (reference pose) ────────────────────────────────────
# MetaHuman 기준 자세는 완전히 편 손이 아니라 살짝 굽어 있다.
# 굽힘 (MCP, PIP, DIP). 엄지는 (CMC, MCP, IP) 이고 CMC 는 baseRot 로 따로 둔다.
REF_FLEX_DEG = {
    1: (0.0, 20.0, 10.0),
    2: (20.0, 12.0, 4.0),
    3: (24.0, 20.0, 4.0),
    4: (18.0, 25.0, 5.0),
    5: (12.0, 20.0, 4.0),
}
# 첫마디 벌림 (손 앞 축 기준, + = 새끼 쪽)
REF_ABD_DEG = {1: 0.0, 2: 3.0, 3: 7.3, 4: 16.9, 5: 25.5}

# 기준 자세 손끝 위치 (앞, 옆). IK 의 쉬는 자세가 이 값을 쓰므로,
# 운지법이 보는 '손가락이 손목 기준 어디에 있는가' 도 여기서 끌어온다.
TIP_REST_CM = {
    1: (9.54, -4.01),
    2: (14.85, -1.21),
    3: (14.99,  1.27),
    4: (13.48,  4.18),
    5: (10.68,  5.68),
}

# 엄지 손허리뼈 기준 방향: 손 앞 축에서 엄지 쪽으로 기울어 있다.
# 엄지의 벌림 가동 범위는 이 각도 위에 더해진다.
THUMB_META_YAW_DEG = 30.8

# ── 4. 관절 가동 범위 ────────────────────────────────────────────────
# 에셋에는 ROM 정보가 없다 (측정 문서 3절). 아래는 **IK 쪽 한계값**이며
# `Vulkan_IK_Tutorial.cpp` `initHand()` 와 같은 값이어야 한다.
# 두 모듈이 다른 한계를 쓰면 운지법이 IK 가 못 만드는 자세를 계획한다.
#
# 엄지가 40 으로 어긋나 있어 `tests/test_hand_model.py` 가 계속 실패했다.
# 2026-12-06 에 IK 값인 35 로 맞췄다. 측정하니 사실상 공짜다 — 바뀌는 것은
# `MAX_THUMB_CROSS` 뿐이고(`{2: 4->3, 3: 3->2}`, 4·5 는 불변), `MAX_SPAN` 은
# 0.29cm 감소가 반음 경계를 넘지 않아 그대로다.
#
#   25곡  음표 19,879 -> 19,880(+1) · 하드 0 · B14 8 불변
#   달빛  일치율 52.1% 불변, **바뀐 음 0개** · 최저층 39.7% 불변
#   기준 코퍼스 Mgen 75.2% 불변 (곡x손 10칸 전부 동일)
#
# +1 음은 기준점 비용에서 잃었던 `Queen - Bohemian Rhapsody` 왼손 1음이
# 돌아온 것이다.
MCP_ABDUCTION_LIMIT_DEG = {1: 35.0, 2: 35.0, 3: 35.0, 4: 35.0, 5: 35.0}

# 손목 회전 한계 (도). IK `kWristYawLimitDeg` · `kWristRollLimitDeg` 와 같아야 한다.
# yaw 는 실제 손목 요측/척측 편위(약 20/30도)를 반영해 25 로 둔다.
WRIST_YAW_LIMIT_DEG = 25.0
WRIST_ROLL_LIMIT_DEG = 20.0


def finger_length_cm(finger):
    """뿌리에서 손끝까지 마디 길이 합."""
    return sum(SEGMENT_CM[finger])


def lateral_reach_cm(finger):
    """손끝이 옆(lat) 방향으로 도달할 수 있는 범위 (최소, 최대) cm.

    **손가락을 완전히 편 상태**로 계산한다. 건반을 누르려면 손가락을 굽혀야 하고
    굽히면 수평 투영 길이가 짧아지므로, 이 값은 실제보다 **넉넉한 상한**이다.
    따라서 이 범위를 넘는 간격은 '어쩌면 어렵다' 가 아니라 **확실히 불가능**하다.

    엄지는 손허리뼈가 이미 앞 축에서 엄지 쪽으로 기울어 있으므로
    그 각도 위에 CMC 벌림 범위를 더한다.
    """
    length = finger_length_cm(finger)
    lat_root = ROOT_CM[finger][1]
    limit = MCP_ABDUCTION_LIMIT_DEG[finger]
    if finger == 1:
        lo_deg, hi_deg = -THUMB_META_YAW_DEG - limit, -THUMB_META_YAW_DEG + limit
    else:
        lo_deg, hi_deg = -limit, limit
    return (lat_root + length * math.sin(math.radians(lo_deg)),
            lat_root + length * math.sin(math.radians(hi_deg)))


def max_pair_spread_cm(a, b):
    """두 손가락 손끝이 벌어질 수 있는 최대 옆 간격 (cm). 상한이다."""
    lo_a, hi_a = lateral_reach_cm(a)
    lo_b, hi_b = lateral_reach_cm(b)
    return max(hi_b - lo_a, hi_a - lo_b)


def max_pair_spread_semitones(a, b, octave_width_mm):
    """같은 값을 반음 단위로. 건반 치수는 호출 측(shared_constants)이 준다.

    순환 임포트를 피하려고 상수를 받아 쓴다. 손 모델은 건반을 몰라야 한다.
    """
    return max_pair_spread_cm(a, b) * 10.0 / (octave_width_mm / 12.0)


def max_thumb_cross_cm(finger):
    """엄지가 그 손가락을 **지나칠** 수 있는 최대 옆 거리 (cm).

    엄지 넘기기(thumb-under) 중에는 엄지가 다른 손가락보다 새끼 쪽 건반에
    놓이는 것이 정상 주법이다. 다만 그 양에는 한계가 있다 — 엄지는 손바닥
    아래로 들어가므로 손허리뼈가 기울어 있는 만큼(THUMB_META_YAW_DEG)
    새끼 쪽으로 가져올 수 있는 거리가 제한된다.

    상한은 "엄지는 최대한 새끼 쪽으로, 상대 손가락은 최대한 엄지 쪽으로"
    벌린 극단 자세로 계산한다. `lateral_reach_cm` 과 마찬가지로 손가락을
    완전히 편 상태이고 손가락끼리의 충돌도 보지 않으므로 **넉넉한 상한**이다.
    따라서 이 값을 넘는 교차는 '어렵다' 가 아니라 **확실히 불가능**하다.

    음수면 그 손가락은 엄지가 아예 지나칠 수 없다는 뜻이다(소지가 그렇다).
    """
    return lateral_reach_cm(1)[1] - lateral_reach_cm(finger)[0]


def max_thumb_cross_semitones(finger, octave_width_mm):
    """같은 값을 반음 단위로. 건반 치수는 호출 측(shared_constants)이 준다."""
    return max_thumb_cross_cm(finger) * 10.0 / (octave_width_mm / 12.0)


def fingertip_offset_mm(finger, yaw_deg):
    """손목 기준 손끝 위치 (lat, fwd) mm. 손목 yaw 만큼 돌린 결과.

    좌표는 **손 부호 좌표**다 — `lat` 은 새끼손가락 쪽이 +, `fwd` 는 건반
    안쪽이 + 다. 왼손·오른손 모두 같은 부호를 쓰고, 건반 좌표로 바꿀 때
    호출 측이 `lat` 에만 손 부호(오른손 +1 / 왼손 −1)를 곱한다.

    손가락 자세는 **기준 자세 그대로(강체)** 로 둔다. 손가락이 굽거나 벌어지는
    것은 IK 가 하고, 여기서는 "손목을 어디에 두고 얼마나 돌리면 손끝이 건반에
    가장 가까운가" 만 본다. 그래서 이 식으로 남는 오차가 곧 **손가락이 기준
    자세에서 억지로 벗어나야 하는 양**이 된다.

    yaw + = 새끼손가락 쪽으로 돌림. 돌리면 앞쪽에 있는 손가락(중지가 가장 앞)이
    옆으로 더 많이 움직인다.
    """
    fwd_cm, lat_cm = TIP_REST_CM[finger]
    t = math.radians(yaw_deg)
    cos_t, sin_t = math.cos(t), math.sin(t)
    lat = (lat_cm * cos_t + fwd_cm * sin_t) * 10.0
    fwd = (-lat_cm * sin_t + fwd_cm * cos_t) * 10.0
    return lat, fwd


def wrist_offset_semitones(finger, octave_width_mm, hand_id=1):
    """중지(3번) 기준 손끝의 옆 위치 (반음).

    기준 자세 손끝 위치에서 끌어온다. IK 의 쉬는 자세가 같은 기준 자세 벌림
    (`REF_ABD_DEG`)을 쓰므로, 두 모듈이 '손가락이 손목 기준 어디에 있는가'에
    대해 같은 값을 보게 된다.

    hand_id: 1 = 오른손, 0 = 왼손 (왼손은 옆 축 부호가 반대).
    """
    delta_cm = TIP_REST_CM[finger][1] - TIP_REST_CM[3][1]
    semis = delta_cm * 10.0 / (octave_width_mm / 12.0)
    return semis if hand_id == 1 else -semis
