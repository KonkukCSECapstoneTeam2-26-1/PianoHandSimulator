"""손목 자세 품질 측정 — 손끝이 건반에서 얼마나 벗어나는가.

## 무엇을 재는가

손을 **기준 자세 그대로의 강체**로 보고, 결과 JSON 의 손목 값(`wrist_x_mm`,
`wrist_yaw_deg`)대로 손을 놓았을 때 각 손끝이 자기 건반의 타건 지점에서
얼마나 떨어지는지 잰다.

손가락 자세를 고정했으므로, 이 거리는 곧 **손가락이 기준 자세에서 억지로
벗어나야 하는 양**이다. 실제로는 그만큼 손가락이 벌어지거나 굽어서 메우고,
그 보정이 클수록 손 모양이 부자연스러워 보인다.

백건 폭이 23.4 mm 이므로, 잔차가 그보다 크면 **손끝이 옆 건반 위에 가 있다**는 뜻이다.

## 함께 재는 것

손목이 화음에서 화음으로 얼마나 튀는지도 본다. 잔차만 줄이고 손목이 들썩이면
움직임이 더 어색해지므로, 둘을 같이 봐야 판단할 수 있다.

  · 손목 이동 — 이웃 화음 사이 `wrist_x_mm` 변화량 (mm)
  · yaw 변화 — 이웃 화음 사이 `wrist_yaw_deg` 변화량 (도)

## 예전 방식과 비교

`--legacy` 를 주면 2026-11-30 이전 방식(손목 = 건반 X 의 단순 평균,
yaw = 반음 편차 합 × 2.5)으로 다시 계산해 나란히 보여 준다.
예전 방식은 **어느 손가락이 어느 건반을 맡는지 보지 않았다.**

실행
  python tools/measure_wrist_fit.py                 # 기준 코퍼스 + 대표 실곡
  python tools/measure_wrist_fit.py --all           # 결과 폴더 전체
  python tools/measure_wrist_fit.py --legacy        # 예전 방식과 비교

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import glob
import json
import math
import os
import statistics
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import hand_model  # noqa: E402
import piano_keyboard  # noqa: E402
import shared_constants  # noqa: E402

RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
WHITE_KEY = shared_constants.WHITE_KEY_WIDTH_MM

DEFAULT_SONGS = [
    "deb_clai", "prelude-bwv-846", "prelude-mi-mineur", "sonate-k331-theme",
    "ref_01_five_finger", "ref_02_block_chords", "ref_03_alberti",
    "ref_04_pedal_arpeggio", "ref_05_sustained_bass", "ref_06_position_shift",
    "ref_07_inner_voice", "ref_08_scale",
]


def load_chords(path):
    """결과 JSON 을 (손, 타건 시각) 별 화음으로 묶는다."""
    with open(path, encoding="utf-8") as f:
        notes = json.load(f)
    chords = {}
    for n in notes:
        if not n.get("finger"):
            continue
        chords.setdefault((n["hand"], n["start_ms"]), []).append(n)
    return [chords[k] for k in sorted(chords, key=lambda k: (k[0], k[1]))]


def legacy_pose(chord, hand_id):
    """2026-11-30 이전 방식 재현 — 손가락 배치를 보지 않는다."""
    xs = [piano_keyboard.key_center_x_mm(n["pitch"]) for n in chord]
    wrist_x = sum(xs) / len(xs)
    avg_pitch = sum(n["pitch"] for n in chord) / len(chord)
    offsets = (shared_constants.FINGER_WRIST_OFFSET_R if hand_id == 1
               else shared_constants.FINGER_WRIST_OFFSET_L)
    score = sum((n["pitch"] - avg_pitch) - offsets.get(n["finger"], 0)
                for n in chord)
    yaw = score * 2.5 * (-1 if hand_id == 0 else 1)
    limit = shared_constants.WRIST_YAW_MAX_DEG
    return wrist_x, max(min(yaw, limit), -limit)


def residuals(chord, hand_id, wrist_x, yaw):
    """각 손끝과 자기 건반 타건 지점 사이 거리 (좌우, 깊이) mm."""
    side = 1.0 if hand_id == 1 else -1.0
    out = []
    for n in chord:
        lat, fwd = hand_model.fingertip_offset_mm(n["finger"], yaw)
        tip_x = wrist_x + side * lat
        want_x = piano_keyboard.key_center_x_mm(n["pitch"])
        want_y = piano_keyboard.key_touch_y_mm(n["pitch"])
        # 깊이는 손목 깊이를 모르므로 화음 내부의 상대 오차로 본다
        out.append((abs(tip_x - want_x), fwd, want_y))
    return out


def measure(path, legacy=False):
    chords = load_chords(path)
    lat_err, depth_err, jump_x, jump_yaw = [], [], [], []
    prev = {}
    for chord in chords:
        hand = chord[0]["hand"]
        hand_id = 1 if hand == "Right" else 0
        if legacy:
            wx, yaw = legacy_pose(chord, hand_id)
        else:
            wx, yaw = chord[0]["wrist_x_mm"], chord[0]["wrist_yaw_deg"]
        res = residuals(chord, hand_id, wx, yaw)
        lat_err.extend(r[0] for r in res)
        # 깊이: 손목 깊이를 화음 평균으로 맞췄을 때의 잔차
        if res:
            bias = statistics.mean(r[2] - r[1] for r in res)
            depth_err.extend(abs(bias + r[1] - r[2]) for r in res)
        if hand in prev:
            jump_x.append(abs(wx - prev[hand][0]))
            jump_yaw.append(abs(yaw - prev[hand][1]))
        prev[hand] = (wx, yaw)
    return lat_err, depth_err, jump_x, jump_yaw


def summarize(label, lat, depth, jx, jy):
    s = sorted(lat)
    return (f"{label:<26}{statistics.mean(lat):>8.1f}{s[int(len(s) * 0.9)]:>8.1f}"
            f"{max(lat):>8.1f}{statistics.mean(depth):>9.1f}"
            f"{(statistics.mean(jx) if jx else 0):>10.1f}"
            f"{(statistics.mean(jy) if jy else 0):>9.1f}"
            f"{(max(jy) if jy else 0):>9.1f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="결과 폴더 전체")
    ap.add_argument("--legacy", action="store_true", help="예전 방식과 비교")
    args = ap.parse_args()

    if args.all:
        paths = sorted(glob.glob(os.path.join(RESULTS_DIR, "*_polyphonic_result.json")))
    else:
        paths = [os.path.join(RESULTS_DIR, f"{n}_polyphonic_result.json")
                 for n in DEFAULT_SONGS]
    paths = [p for p in paths if os.path.exists(p)]

    print("=" * 86)
    print(" 손목 자세 품질 — 손끝이 자기 건반에서 벗어난 거리 (강체 손 가정)")
    print("=" * 86)
    print(f" 백건 폭 {WHITE_KEY:.1f} mm · 비틀림 벌점 λ={shared_constants.WRIST_TWIST_PENALTY:g}")
    print()
    print(f"{'곡':<26}{'좌우평균':>8}{'90%':>8}{'최대':>8}{'깊이평균':>9}"
          f"{'손목이동':>10}{'yaw변화':>9}{'yaw최대':>9}")
    print("-" * 86)

    tot = ([], [], [], [])
    leg = ([], [], [], [])
    for p in paths:
        name = os.path.basename(p).replace("_polyphonic_result.json", "")
        cur = measure(p, legacy=False)
        if not cur[0]:
            continue
        for acc, val in zip(tot, cur):
            acc.extend(val)
        print(summarize(name[:25], *cur))
        if args.legacy:
            old = measure(p, legacy=True)
            for acc, val in zip(leg, old):
                acc.extend(val)
    print("-" * 86)
    print(summarize("전체 (현재)", *tot))
    if args.legacy and leg[0]:
        print(summarize("전체 (예전 방식)", *leg))

    print()
    over_half = sum(1 for v in tot[0] if v > WHITE_KEY / 2) / len(tot[0]) * 100
    over_one = sum(1 for v in tot[0] if v > WHITE_KEY) / len(tot[0]) * 100
    print(f"반 건반({WHITE_KEY / 2:.1f}mm) 초과 {over_half:.1f}%"
          f" · 한 건반({WHITE_KEY:.1f}mm) 초과 {over_one:.1f}%")
    if args.legacy and leg[0]:
        oh = sum(1 for v in leg[0] if v > WHITE_KEY / 2) / len(leg[0]) * 100
        oo = sum(1 for v in leg[0] if v > WHITE_KEY) / len(leg[0]) * 100
        print(f"  예전 방식:            {oh:.1f}%"
              f" ·                 {oo:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
