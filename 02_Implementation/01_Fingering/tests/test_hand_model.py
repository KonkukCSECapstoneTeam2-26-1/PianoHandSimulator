"""손 모델 일치 검증 — 운지법 ↔ IK ↔ 기하 상한.

## 왜 필요한가

같은 손을 두 모듈이 각자 들고 있다. 운지법은 `hand_model.py`(Python),
IK 는 `Vulkan_IK_Tutorial.cpp`(C++) 다. 둘이 어긋나면 운지법이 IK 가 만들 수
없는 자세를 계획하고, 화면에서는 손가락이 겹치거나 뻗은 모양이 된다.

2026-11-30 실측 전까지 실제로 어긋나 있었다.

- `MAX_SPAN` 10쌍 중 **7쌍**이 실측 손의 기하 상한을 넘었다
  (예: 엄지–소지 17반음 = 23.2 cm 를 요구했으나 상한은 12.7반음 = 17.4 cm)
- 손목 yaw 한계가 운지법 35° / IK 25° 로 달랐다. 운지법이 내보낸 25~35° 구간은
  IK 가 잘라 버리므로 화면에 반영되지 않는 값이었다

이 테스트는 그 어긋남을 **C++ 소스를 직접 읽어** 다시 잡는다.
상수를 한쪽만 고치면 여기서 걸린다.

실행: python tests/test_hand_model.py
"""
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, FINGERING_DIR)

import hand_model  # noqa: E402
import shared_constants  # noqa: E402

IK_SOURCE = os.path.abspath(os.path.join(
    FINGERING_DIR, "..", "02_IK", "src", "Vulkan_IK_Tutorial.cpp"))

TOL = 0.005   # cm / 도 — 소스에 적힌 소수 둘째 자리까지 일치하면 통과
FINGERS = (1, 2, 3, 4, 5)


def read_ik_source():
    with open(IK_SOURCE, encoding="utf-8", errors="replace") as f:
        return f.read()


def parse_float_table(src, name, rows, cols):
    """`const float NAME[rows][cols] = { {..}, .. };` 를 읽는다."""
    m = re.search(rf"{name}\s*\[\s*{rows}\s*\]\s*\[\s*{cols}\s*\]\s*=\s*\{{(.*?)\}}\s*;",
                  src, re.S)
    if not m:
        return None
    nums = re.findall(r"-?\d+\.?\d*f?", m.group(1))
    vals = [float(n.rstrip("f")) for n in nums]
    if len(vals) != rows * cols:
        return None
    return [vals[r * cols:(r + 1) * cols] for r in range(rows)]


def parse_float_array(src, name, count):
    m = re.search(rf"{name}\s*\[\s*{count}\s*\]\s*=\s*\{{(.*?)\}}\s*;", src, re.S)
    if not m:
        return None
    nums = re.findall(r"-?\d+\.?\d*f?", m.group(1))
    vals = [float(n.rstrip("f")) for n in nums]
    return vals if len(vals) == count else None


def parse_scalar(src, name):
    # `const float a = 1.0f, b = 2.0f;` 처럼 한 줄에 여러 개를 선언하는 경우가 있어
    # 종결 문자는 `;` 와 `,` 를 모두 허용한다.
    m = re.search(rf"\b{name}\s*=\s*(-?\d+\.?\d*)f?\s*[;,]", src)
    return float(m.group(1)) if m else None


def parse_finger_abduction_limit(src):
    """일반 손가락 MCP 의 벌림 한계. deg2rad(flex, ext, abdMin, abdMax, ...) 의 4번째."""
    m = re.search(r"\[일반 손가락\].*?joints\[0\]\.limits\s*=\s*deg2rad\("
                  r"\s*-?[\d.]+f?,\s*-?[\d.]+f?,\s*(-?[\d.]+)f?,\s*(-?[\d.]+)f?",
                  src, re.S)
    return (float(m.group(1)), float(m.group(2))) if m else None


def parse_thumb_abduction_limit(src):
    m = re.search(r"\[엄지\].*?joints\[0\]\.limits\s*=\s*deg2rad\("
                  r"\s*-?[\d.]+f?,\s*-?[\d.]+f?,\s*(-?[\d.]+)f?,\s*(-?[\d.]+)f?",
                  src, re.S)
    return (float(m.group(1)), float(m.group(2))) if m else None


def check_against_ik():
    print("1. IK 소스와 수치 일치")
    print("-" * 78)
    failures = []
    if not os.path.exists(IK_SOURCE):
        print(f"  [건너뜀] IK 소스를 찾을 수 없음: {IK_SOURCE}")
        return failures
    src = read_ik_source()

    def cmp(label, ours, theirs):
        if theirs is None:
            print(f"  [건너뜀] {label}: IK 소스에서 읽지 못함 (형식 변경?)")
            return
        ok = abs(ours - theirs) <= TOL
        print(f"  {'OK  ' if ok else 'FAIL'} {label:<40}"
              f"운지법 {ours:>8.2f}  IK {theirs:>8.2f}")
        if not ok:
            failures.append(f"{label}: 운지법 {ours} vs IK {theirs}")

    seg = parse_float_table(src, "kSegmentCm", 5, 3)
    if seg:
        for i, f in enumerate(FINGERS):
            for j in range(3):
                cmp(f"마디 길이 f{f}[{j}]", hand_model.SEGMENT_CM[f][j], seg[i][j])
    else:
        print("  [건너뜀] kSegmentCm 을 읽지 못함")

    root = parse_float_table(src, "kRootCm", 5, 3)
    if root:
        for i, f in enumerate(FINGERS):
            for j in range(3):
                cmp(f"뿌리 위치 f{f}[{j}]", hand_model.ROOT_CM[f][j], root[i][j])
    else:
        print("  [건너뜀] kRootCm 을 읽지 못함")

    abd = parse_float_array(src, "kRefAbdDeg", 5)
    if abd:
        for i, f in enumerate(FINGERS):
            cmp(f"기준 자세 벌림 f{f}", hand_model.REF_ABD_DEG[f], abd[i])

    cmp("엄지 손허리뼈 yaw", hand_model.THUMB_META_YAW_DEG,
        parse_scalar(src, "kThumbMetaYawDeg"))
    cmp("손목 yaw 한계", hand_model.WRIST_YAW_LIMIT_DEG,
        parse_scalar(src, "kWristYawLimitDeg"))
    cmp("손목 roll 한계", hand_model.WRIST_ROLL_LIMIT_DEG,
        parse_scalar(src, "kWristRollLimitDeg"))

    fl = parse_finger_abduction_limit(src)
    if fl:
        cmp("일반 손가락 벌림 한계", hand_model.MCP_ABDUCTION_LIMIT_DEG[2], fl[1])
    tl = parse_thumb_abduction_limit(src)
    if tl:
        cmp("엄지 벌림 한계", hand_model.MCP_ABDUCTION_LIMIT_DEG[1], tl[1])
    return failures


def check_span_within_reach():
    """MAX_SPAN 이 실측 손의 기하 상한을 넘지 않는지."""
    print()
    print("2. MAX_SPAN 이 기하 상한 안에 있는가")
    print("-" * 78)
    print(f"  {'쌍':<8}{'MAX_SPAN':>10}{'기하 상한(반음)':>18}{'상한 cm':>10}")
    failures = []
    for pair in sorted(shared_constants.MAX_SPAN):
        limit = shared_constants.MAX_SPAN[pair]
        ceil_semis = hand_model.max_pair_spread_semitones(
            pair[0], pair[1], shared_constants.OCTAVE_WIDTH_MM)
        ceil_cm = hand_model.max_pair_spread_cm(*pair)
        ok = limit <= ceil_semis
        print(f"  {'OK  ' if ok else 'FAIL'} {str(pair):<8}{limit:>10}"
              f"{ceil_semis:>18.1f}{ceil_cm:>10.2f}")
        if not ok:
            failures.append(
                f"MAX_SPAN{pair} = {limit} > 기하 상한 {ceil_semis:.1f}")
    return failures


def check_offsets_ordered():
    """손목 오프셋이 엄지→소지 순으로 단조 증가하는가 (오른손 기준)."""
    print()
    print("3. 손목 오프셋 단조성")
    print("-" * 78)
    failures = []
    vals = [shared_constants.FINGER_WRIST_OFFSET_R[f] for f in FINGERS]
    print("  오른손: " + "  ".join(f"f{f} {v:+.2f}" for f, v in zip(FINGERS, vals)))
    if vals != sorted(vals):
        failures.append("오른손 손목 오프셋이 엄지→소지 순으로 증가하지 않는다")
    left = [shared_constants.FINGER_WRIST_OFFSET_L[f] for f in FINGERS]
    print("  왼손  : " + "  ".join(f"f{f} {v:+.2f}" for f, v in zip(FINGERS, left)))
    if left != sorted(left, reverse=True):
        failures.append("왼손 손목 오프셋이 엄지→소지 순으로 감소하지 않는다")
    if shared_constants.FINGER_WRIST_OFFSET_R[3] != 0:
        failures.append("중지(3) 오프셋이 0 이 아니다 — 기준 손가락이 아니다")
    print(f"  {'OK' if not failures else 'FAIL'}")
    return failures


def main():
    print("=" * 78)
    print(" 손 모델 일치 검증")
    print("=" * 78)
    failures = []
    failures += check_against_ik()
    failures += check_span_within_reach()
    failures += check_offsets_ordered()
    print()
    print("=" * 78)
    print(f"FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
