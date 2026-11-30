"""손목 자세 역산 검증 (`solve_wrist_pose`).

손목 가로 위치와 yaw 를, 어느 손가락이 어느 건반을 맡는지에서 최소제곱으로
역산한다. 예전에는 손목을 **건반 X 의 단순 평균**으로 냈고 손가락 배치를
전혀 보지 않았다. 그래서 같은 건반을 1-2-3 으로 치든 3-4-5 로 치든 손목이
같은 자리에 갔고, 차이는 손가락이 억지로 벌어져 메울 수밖에 없었다.

설계: `01_Design/18_Wrist_Pose_Solver.md`
측정 도구: `tools/measure_wrist_fit.py`

이 테스트가 지키는 것.

  1. 단음은 그 손가락이 건반 중심에 정확히 놓인다 (잔차 0)
  2. 같은 건반이라도 **맡는 손가락이 다르면 손목이 다른 곳에 간다**
     — 예전 방식이 못 하던 것이고, 이번 변경의 핵심이다
  3. 왼손과 오른손이 거울 대칭이다
  4. yaw 가 한계에 고착되지 않는다 (비틀림 벌점이 실제로 동작하는지)
  5. yaw·손목 위치가 가동 범위 안에 있다

실행: python tests/test_wrist_pose.py
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import piano_keyboard  # noqa: E402
import hand_model  # noqa: E402
import shared_constants  # noqa: E402

RIGHT, LEFT = 1, 0
WHITE_KEY = shared_constants.WHITE_KEY_WIDTH_MM
YAW_MAX = shared_constants.WRIST_YAW_MAX_DEG


def chord(*pairs):
    """(pitch, finger) 쌍으로 음표 목록을 만든다."""
    out = []
    for pitch, finger in pairs:
        n = engine.NoteEvent(pitch, 80, 0.0, 300.0, RIGHT)
        n.finger = finger
        out.append(n)
    return out


def tip_x(wrist_x, yaw, finger, hand_id):
    side = 1.0 if hand_id == RIGHT else -1.0
    lat, _fwd = hand_model.fingertip_offset_mm(finger, yaw)
    return wrist_x + side * lat


def residual(notes, hand_id):
    wx, yaw = engine.solve_wrist_pose(notes, hand_id)
    return max(abs(tip_x(wx, yaw, n.finger, hand_id)
                   - piano_keyboard.key_center_x_mm(n.pitch)) for n in notes)


def check_single_note():
    print("1. 단음 — 그 손가락이 건반 중심에 정확히 놓이는가")
    print("-" * 74)
    failures = []
    for finger in (1, 2, 3, 4, 5):
        for pitch in (36, 60, 84):
            r = residual(chord((pitch, finger)), RIGHT)
            ok = r < 0.05
            if not ok:
                failures.append(f"단음 f{finger} pitch{pitch}: 잔차 {r:.2f}mm")
    print(f"  {'OK' if not failures else 'FAIL'}  5손가락 × 3음역 = 15건, 잔차 < 0.05mm")
    for f in failures[:3]:
        print(f"    {f}")
    return failures


def check_finger_matters():
    """같은 건반이라도 손가락이 다르면 손목이 달라져야 한다."""
    print()
    print("2. 손가락이 바뀌면 손목도 움직이는가 (핵심)")
    print("-" * 74)
    failures = []
    pitch = 60
    print(f"  pitch {pitch} 단음을 손가락만 바꿔 칠 때")
    print(f"    {'손가락':<8}{'손목 X (mm)':>14}{'1번 대비':>12}")
    base = None
    positions = {}
    for finger in (1, 2, 3, 4, 5):
        wx, _yaw = engine.solve_wrist_pose(chord((pitch, finger)), RIGHT)
        positions[finger] = wx
        if base is None:
            base = wx
        print(f"    {finger:<8}{wx:>14.1f}{wx - base:>12.1f}")
    # 엄지로 칠 때가 소지로 칠 때보다 손목이 오른쪽(고음 쪽)에 있어야 한다.
    # 엄지는 손목 왼쪽에 붙어 있으므로, 같은 건반을 누르려면 손목이 더 오른쪽이다.
    if not positions[1] > positions[5]:
        failures.append("오른손: 엄지로 칠 때 손목이 소지로 칠 때보다 고음 쪽이어야 한다")
    spread = positions[1] - positions[5]
    ok_spread = spread > WHITE_KEY   # 최소한 백건 한 칸은 차이가 나야 의미가 있다
    if not ok_spread:
        failures.append(f"엄지/소지 손목 위치 차이가 {spread:.1f}mm 뿐 — 손가락을 반영 못 함")
    print(f"  엄지 ↔ 소지 손목 차이 {spread:.1f} mm "
          f"(백건 {WHITE_KEY:.1f} mm) — {'OK' if ok_spread else 'FAIL'}")
    return failures


def check_mirror():
    print()
    print("3. 왼손 ↔ 오른손 거울 대칭")
    print("-" * 74)
    failures = []
    for pitch, finger in ((60, 1), (48, 3), (72, 5)):
        notes_r = chord((pitch, finger))
        notes_l = chord((pitch, finger))
        for n in notes_l:
            n.hand = LEFT
        wr, yr = engine.solve_wrist_pose(notes_r, RIGHT)
        wl, yl = engine.solve_wrist_pose(notes_l, LEFT)
        want = piano_keyboard.key_center_x_mm(pitch)
        # 손목은 건반을 기준으로 반대쪽에 놓여야 한다
        ok = abs((wr - want) + (wl - want)) < 0.05 and abs(yr + yl) < 0.05
        print(f"  {'OK  ' if ok else 'FAIL'} pitch {pitch} f{finger}: "
              f"오른손 {wr - want:+.1f}mm / 왼손 {wl - want:+.1f}mm "
              f"(yaw {yr:+.1f} / {yl:+.1f})")
        if not ok:
            failures.append(f"pitch{pitch} f{finger} 좌우 대칭 아님")
    return failures


def check_no_saturation():
    """비틀림 벌점이 없으면 단음에서 yaw 가 한계에 고착된다."""
    print()
    print("4. yaw 가 한계에 고착되지 않는가")
    print("-" * 74)
    failures = []
    yaws = []
    for finger in (1, 2, 3, 4, 5):
        for pitch in range(36, 85, 6):
            _wx, yaw = engine.solve_wrist_pose(chord((pitch, finger)), RIGHT)
            yaws.append(abs(yaw))
    stuck = sum(1 for y in yaws if y >= YAW_MAX - 0.01)
    ok = stuck == 0
    print(f"  {'OK  ' if ok else 'FAIL'} 단음 {len(yaws)}건 중 한계(±{YAW_MAX:g}°) 고착 {stuck}건"
          f" · |yaw| 평균 {sum(yaws) / len(yaws):.1f}°")
    if not ok:
        failures.append(f"단음에서 yaw 고착 {stuck}건 — 비틀림 벌점을 확인할 것")
    return failures


def check_within_rom():
    print()
    print("5. 가동 범위")
    print("-" * 74)
    failures = []
    # 전부 MAX_SPAN 안에 들고 손가락이 pitch 순으로 올라가는, 엔진이 실제로
    # 낼 수 있는 화음이다. 여기서 보는 것은 **가동 범위**이고 잔차는 참고값이다.
    cases = [
        ("3화음 (도미솔)", chord((60, 1), (64, 3), (67, 5))),
        ("옥타브", chord((48, 1), (60, 5))),
        ("흑건 섞인 3화음", chord((61, 1), (66, 2), (70, 4))),
        ("4화음", chord((48, 1), (52, 2), (55, 3), (60, 5))),
    ]
    for label, notes in cases:
        wx, yaw = engine.solve_wrist_pose(notes, RIGHT)
        r = residual(notes, RIGHT)
        ok = abs(yaw) <= YAW_MAX + 1e-6 and 0 <= wx <= 1300
        print(f"  {'OK  ' if ok else 'FAIL'} {label:<18} 손목 {wx:>7.1f}mm · yaw {yaw:+6.1f}° "
              f"· 최대 잔차 {r:>6.1f}mm")
        if not ok:
            failures.append(f"{label} 가동 범위 벗어남 (wx={wx}, yaw={yaw})")
    return failures


def main():
    print("=" * 74)
    print(" 손목 자세 역산 검증")
    print("=" * 74)
    failures = []
    failures += check_single_note()
    failures += check_finger_matters()
    failures += check_mirror()
    failures += check_no_saturation()
    failures += check_within_rom()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
