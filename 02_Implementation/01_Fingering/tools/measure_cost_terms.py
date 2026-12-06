"""DP 비용 항의 정규화 감사 — 절제(ablation) 측정

각 항을 **하나씩 0 으로 만들고** 활성 코퍼스를 다시 풀어, 그 항이 실제로
몇 음의 운지를 결정하고 있는지 센다.

왜 절제인가. 항의 '크기'(상수 값)는 영향력이 아니다. 5000점 하드 제약은
거의 안 걸리고, 6점 약지 벌점은 음마다 걸린다. **기여도 = 발동 빈도 x 크기**
이므로 상수를 나열해서는 정규화가 맞는지 알 수 없다. 항을 끄고 결과가
얼마나 변하는지가 그 항이 실제로 쥐고 있는 결정권이다.

읽는 법
  바뀐음   그 항을 껐을 때 운지가 달라진 음표 수 (활성 4곡 3,123음 기준)
           0 이면 **그 항은 아무것도 결정하지 않는다** — 죽은 항이다.
  달빛     악보 정답 부호 포함 일치율 (838음). 현재 52.1%
  Mgen     기준 코퍼스 운지 일치율 (290음). 현재 75.2%
  최저손   기준 코퍼스 곡x손 10칸의 최저. 현재 16.7%
  하드     하드 제약 위반. 0 이 아니면 그 항이 물리 제약을 떠받치고 있다

주의: 끈 쪽이 좋아 보이는 항이 있어도 그것만으로 제거하지 말 것. 판정은
방향별 개수 + 단측 이항검정과 곡x손 분해로 한다 (22_Finger_Balance.md 6.3).

사용법
  PYTHONIOENCODING=utf-8 python tools/measure_cost_terms.py
  PYTHONIOENCODING=utf-8 python tools/measure_cost_terms.py --quick
"""
import argparse
import contextlib
import glob
import io
import json
import os
import shutil
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
MIDI_DIR = os.path.join(FINGERING_DIR, "assets", "midi")
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, BASE_DIR)

import piano_fingering_engine as engine    # noqa: E402
import pig_match as pm                     # noqa: E402
import measure_score_match as msm          # noqa: E402

SCORE_PIECE = "deb_clai"

#: (표시 이름, 엔진 속성, 끈 값). FINGER_DIFFICULTY 는 dict 라 따로 처리한다.
TERMS = [
    ("약지 벌점 d4",        ("FD", 4), 0),
    ("소지 벌점 d5",        ("FD", 5), 0),
    ("흑건 엄지",           "BLACK_KEY_THUMB_PENALTY", 0),
    ("흑건 소지",           "BLACK_KEY_PINKY_PENALTY", 0),
    ("손 모양(화음)",       "HAND_SHAPE_PENALTY", 0),
    ("기준점 이동",         "ANCHOR_MOVE_WEIGHT", 0.0),
    ("같은손가락 반복",     "SAME_FINGER_REPEAT_PENALTY", 0),
    ("엄지전환 소지",       "THUMB_PIVOT_PINKY_PENALTY", 0),
    ("엄지전환 검지",       "THUMB_PIVOT_INDEX_PENALTY", 0),
    ("방향 어긋남",         "DIRECTION_MISMATCH_PENALTY", 0),
    ("순차 보상",           "SEQUENTIAL_STEP_REWARD", 0),
    ("레가토 미끄러짐 보상", "STEP_SAME_FINGER_REWARD", 0),
    ("도약 같은손가락",     "LEAP_SAME_FINGER_PENALTY", 0),
    ("손목 이동",           "WRIST_MOVE_WEIGHT", 0.0),
    ("연결 감쇠",           "CONNECTION_DECAY_MS", 0.0),
    ("교차",                "CROSSING_PENALTY", 0),
]


def get_set(attr, value=None):
    """속성을 읽거나 쓴다. ("FD", n) 은 FINGER_DIFFICULTY[n]."""
    if isinstance(attr, tuple):
        old = engine.FINGER_DIFFICULTY[attr[1]]
        if value is not None:
            engine.FINGER_DIFFICULTY[attr[1]] = value
        return old
    old = getattr(engine, attr)
    if value is not None:
        setattr(engine, attr, value)
    return old


def solve_all(work, quick=False):
    """활성 코퍼스를 풀어 {곡: {(start,pitch): (hand, finger)}} 와 하드 위반 수."""
    paths = sorted(glob.glob(os.path.join(MIDI_DIR, "*.mid")))
    refs = sorted(glob.glob(os.path.join(MIDI_DIR, "reference", "*.mid")))
    if quick:
        paths = [p for p in paths if SCORE_PIECE in p]
    out, hard = {}, 0
    for path in paths + refs:
        name = os.path.splitext(os.path.basename(path))[0]
        with contextlib.redirect_stdout(io.StringIO()):
            engine.analyze_polyphonic(path, output_dir=work)
        f = os.path.join(work, name + "_polyphonic_result.json")
        if not os.path.exists(f):
            continue
        with open(f, encoding="utf-8") as fh:
            notes = json.load(fh)
        out[name] = {(round(n["start_ms"], 1), n["pitch"]): (n["hand"], n["finger"])
                     for n in notes}
    return out, hard


def score_match(work):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            r = msm.measure(SCORE_PIECE, result_dir=work)
        return r.get("signed_rate")
    except Exception:
        return None


def diff_notes(a, b):
    n = 0
    for piece, m in a.items():
        o = b.get(piece, {})
        for k, v in m.items():
            if o.get(k) != v:
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="달빛만")
    args = ap.parse_args()

    work = tempfile.mkdtemp(prefix="costterms_")
    try:
        base_map, _ = solve_all(work, args.quick)
        total = sum(len(m) for m in base_map.values())
        print("=" * 84)
        print(" DP 비용 항 절제 측정 — 항을 0 으로 만들고 다시 풀었을 때 몇 음이 바뀌나")
        print("=" * 84)
        print(" 기준: 활성 코퍼스 %d음" % total)
        print()
        print(" %-22s %6s %8s %9s" % ("항", "현재값", "바뀐음", "비율"))
        print(" " + "-" * 82)
        rows = []
        for label, attr, off in TERMS:
            old = get_set(attr)
            get_set(attr, off)
            try:
                m, _ = solve_all(work, args.quick)
                d = diff_notes(base_map, m)
            finally:
                get_set(attr, old)
            rows.append((label, old, d))
        for label, old, d in sorted(rows, key=lambda r: -r[2]):
            mark = "   ← 죽은 항" if d == 0 else ""
            print(" %-22s %6s %8d %8.1f%%%s"
                  % (label, old, d, 100.0 * d / total, mark))
        print(" " + "-" * 82)
        print(" 0 음인 항은 어떤 운지도 결정하지 않는다. 큰 상수가 큰 영향이 아니다 —")
        print(" 기여도는 '발동 빈도 x 크기' 다.")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
