"""손가락 사용 균형 측정 — 약지·소지가 지나치게 자유로운가.

## 왜 필요한가

재생 화면에서 **약지·소지가 너무 자유로워 보여 어색하다**, 특히 "3·4번만으로
치는 것처럼 보인다" 는 보고가 있었다. 사람은 1·2·3 을 주로 쓰고 소지는
뻗어서 쓰는데, 지금 출력은 그 반대로 보인다는 지적이다.

손가락 사용률과 '약한 손가락만 쓰는 구간' 을 재서 근거를 만든다.

## 무엇을 재는가

| 지표 | 뜻 |
|---|---|
| 사용률 | 손별 손가락 사용 비율. 오른손 중지가 약지보다 적으면 뒤집힌 것이다 |
| 약지·소지 교대 | 단음 연속에서 `4545` / `5454` / `4343` 같은 2손가락 교대 창의 수 |
| 엄지·검지 없는 구간 | 4음 이상 단음 구간 중 1·2번을 한 번도 쓰지 않은 것 |
| 하드 위반 / 손실 | 균형을 고치면서 물리 제약이나 음표를 희생하지 않았는지 |

## 변형 실험

`--variants` 를 주면 `ROLE_AFFINITY` 표를 바꿔 끼워 가며 비교한다. 엔진의
전역 이름을 교체하는 방식이라 소스를 고치지 않고 재 볼 수 있다.

실행
  python tools/measure_finger_balance.py              # 현재 결과 JSON 측정
  python tools/measure_finger_balance.py --variants   # 표를 바꿔 끼워 비교 (느림)
  python tools/measure_finger_balance.py --variants --quick   # 대표 4곡만

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import contextlib
import copy
import glob
import io
import json
import os
import sys
import tempfile
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import shared_constants  # noqa: E402

RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
MIDI_DIR = os.path.join(FINGERING_DIR, "assets", "midi")
SKIP = {"test", "v2_test", "complex_test"}
QUICK = {"deb_clai", "Super Mario 64 - Medley", "Queen - Bohemian Rhapsody",
         "ref_08_scale"}

#: 단음 연속 구간으로 볼 최소 길이
MIN_RUN = 4

#: 변경 전 표 (2026-12-02 이전). 비교 기준이다.
LEGACY_AFFINITY = {
    1: {"MELODY": {4: -12, 5: -6, 1: +20},
        "BASS": {1: -10},
        "INNER": {2: -5, 3: -5}},
    0: {"MELODY": {1: -12, 2: -6, 5: +15},
        "BASS": {5: -12},
        "INNER": {2: -5, 3: -5}},
}


# ── 측정 ────────────────────────────────────────────────────────────

def mono_runs(notes, hand):
    """같은 손의 단음 연속 구간. 동시 타격(30 ms 창)이 끼면 끊는다."""
    hs = sorted((n for n in notes if n["hand"] == hand),
                key=lambda n: n["start_ms"])
    groups, cur = [], []
    for n in hs:
        if cur and n["start_ms"] - cur[0]["start_ms"] <= 30:
            cur.append(n)
        else:
            if cur:
                groups.append(cur)
            cur = [n]
    if cur:
        groups.append(cur)
    out, run = [], []
    for g in groups:
        if len(g) == 1:
            run.append(g[0])
        else:
            if len(run) >= MIN_RUN:
                out.append(run)
            run = []
    if len(run) >= MIN_RUN:
        out.append(run)
    return out


def hand_chords(notes, hand, min_size=3):
    """같은 손의 동시 타격 묶음 (30 ms 창). min_size 이상만."""
    hs = sorted((n for n in notes if n["hand"] == hand),
                key=lambda n: (n["start_ms"], n["pitch"]))
    out, cur = [], []
    for n in hs:
        if cur and n["start_ms"] - cur[0]["start_ms"] <= 30:
            cur.append(n)
        else:
            if cur:
                out.append(cur)
            cur = [n]
    if cur:
        out.append(cur)
    return [c for c in out if len(c) >= min_size]


def uneven(chord):
    """간격 배분이 어긋났는가 — 한 손가락 단계가 가장 좁은 단계의 3배 이상.

    '단계당 반음' = 인접한 두 음의 반음 차이 / 손가락 번호 차이. 붙어 있는
    손가락에 넓은 간격을 주고 떨어진 손가락에 좁은 간격을 주면 가운데
    손가락이 떠 있는 모양이 된다.
    """
    steps = []
    for a, b in zip(chord, chord[1:]):
        df = abs(b["finger"] - a["finger"])
        if df:
            steps.append((b["pitch"] - a["pitch"]) / df)
    if len(steps) < 2:
        return False
    return max(steps) >= 3 * max(min(steps), 0.5)


def measure(notes):
    """한 곡의 균형 지표."""
    st = {"notes": len(notes),
          "use": {0: Counter(), 1: Counter()},
          "runs": 0, "no_thumb_index": 0,
          "alt": Counter(), "weak_jump": 0,
          "violations": 0,
          "chords": 0, "uneven": 0, "chord_sets": Counter()}
    for n in notes:
        st["use"][1 if n["hand"] == "Right" else 0][n["finger"]] += 1

    for hand, hand_id in (("Left", 0), ("Right", 1)):
        for chord in hand_chords(notes, hand):
            chord = sorted(chord, key=lambda n: n["pitch"])
            st["chords"] += 1
            st["chord_sets"]["".join(str(n["finger"]) for n in chord)] += 1
            if uneven(chord):
                st["uneven"] += 1
        for run in mono_runs(notes, hand):
            st["runs"] += 1
            seq = [n["finger"] for n in run]
            if not (set(seq) & {1, 2}):
                st["no_thumb_index"] += 1
            for i in range(len(seq) - 3):
                w = seq[i:i + 4]
                if (len(set(w)) == 2 and w[0] == w[2] and w[1] == w[3]
                        and set(w) <= {3, 4, 5}):
                    st["alt"]["".join(str(x) for x in w)] += 1
            # 약한 손가락(4·5)으로 3반음 이상 도약
            for a, b in zip(run, run[1:]):
                if (a["finger"] == b["finger"] and a["finger"] in (4, 5)
                        and abs(b["pitch"] - a["pitch"]) >= 3):
                    st["weak_jump"] += 1

        # 하드 위반 (엄지 교차 한계 — 균형 조정이 이것을 깨지 않았는지)
        hs = sorted((n for n in notes if n["hand"] == hand),
                    key=lambda n: n["start_ms"])
        for i, a in enumerate(hs):
            a_end = a["start_ms"] + a["key_hold_ms"]
            for b in hs[i + 1:]:
                if b["start_ms"] >= a_end - 1e-6:
                    break
                if a["finger"] == b["finger"]:
                    continue
                items = [(a["pitch"], a["finger"]), (b["pitch"], b["finger"])]
                st["violations"] += engine.count_thumb_cross_violations(
                    items, hand_id)
    return st


def merge(acc, st):
    if acc is None:
        acc = {"notes": 0, "use": {0: Counter(), 1: Counter()}, "runs": 0,
               "no_thumb_index": 0, "alt": Counter(), "weak_jump": 0,
               "violations": 0, "chords": 0, "uneven": 0,
               "chord_sets": Counter()}
    acc["notes"] += st["notes"]
    for h in (0, 1):
        acc["use"][h] += st["use"][h]
    for k in ("runs", "no_thumb_index", "weak_jump", "violations",
              "chords", "uneven"):
        acc[k] += st[k]
    acc["alt"] += st["alt"]
    acc["chord_sets"] += st["chord_sets"]
    return acc


def report(label, acc):
    print(f"[{label}]  음표 {acc['notes']:,} · 단음 구간 {acc['runs']}")
    for h, name in ((1, "오른손"), (0, "왼손")):
        c = acc["use"][h]
        n = sum(c.values()) or 1
        line = "".join(f"{c[f] / n * 100:>7.1f}%" for f in range(1, 6))
        flip = ""
        if h == 1 and c[4] > c[3]:
            flip = f"   <<< 약지 > 중지 ({c[4] / n * 100:.1f} > {c[3] / n * 100:.1f})"
        print(f"  {name}  " + line + flip)
    alt = sum(acc["alt"].values())
    print(f"  약지·소지 교대 {alt}회 "
          f"({', '.join(f'{k} {v}' for k, v in acc['alt'].most_common(4)) or '없음'})")
    print(f"  엄지·검지 없는 단음 구간 {acc['no_thumb_index']}개 "
          f"({acc['no_thumb_index'] / max(acc['runs'], 1) * 100:.1f}%)")
    print(f"  약한 손가락 도약(3반음+, 같은 손가락) {acc['weak_jump']}회")
    print(f"  엄지 교차 한계 초과 {acc['violations']}쌍")
    ch = max(acc["chords"], 1)
    top = ", ".join(f"{k} {v}" for k, v in acc["chord_sets"].most_common(4))
    print(f"  3음+ 화음 {acc['chords']:,} 중 간격 배분 어긋남 {acc['uneven']:,} "
          f"({acc['uneven'] / ch * 100:.1f}%)")
    print(f"  화음 운지 상위: {top}")


# ── 변형 실험 ───────────────────────────────────────────────────────

def variants():
    """(이름, ROLE_AFFINITY, CHORD_ONLY, 설명)."""
    cur = copy.deepcopy(shared_constants.ROLE_AFFINITY)
    return [
        ("A 변경전", LEGACY_AFFINITY, False,
         "약지 −12 · 단음에도 적용 (2026-12-02 이전)"),
        ("B 단음제외", LEGACY_AFFINITY, True,
         "표는 그대로, 단음에만 적용 중단"),
        ("C 표수정", cur, False,
         "약지 −4 · 소지 −8 로 바꾸고 단음에도 적용"),
        ("D 둘다", cur, True,
         "표 수정 + 단음 제외 (현재 설정)"),
    ]


def run_engine(path, affinity, chord_only, shape=None):
    saved = (engine.ROLE_AFFINITY, engine.ROLE_AFFINITY_CHORD_ONLY,
             engine.HAND_SHAPE_PENALTY)
    engine.ROLE_AFFINITY = affinity
    engine.ROLE_AFFINITY_CHORD_ONLY = chord_only
    if shape is not None:
        engine.HAND_SHAPE_PENALTY = shape
    try:
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                engine.analyze_polyphonic(path, output_dir=tmp)
            out = glob.glob(os.path.join(tmp, "*_polyphonic_result.json"))
            if not out:
                return None
            with open(out[0], encoding="utf-8") as f:
                return json.load(f)
    finally:
        (engine.ROLE_AFFINITY, engine.ROLE_AFFINITY_CHORD_ONLY,
         engine.HAND_SHAPE_PENALTY) = saved


def midi_paths(quick):
    out = []
    for pat in ("*.mid", "*.midi"):
        out += glob.glob(os.path.join(MIDI_DIR, pat))
        out += glob.glob(os.path.join(MIDI_DIR, "reference", pat))
    keep = []
    for p in sorted(set(out)):
        nm = os.path.splitext(os.path.basename(p))[0]
        if nm in SKIP:
            continue
        if quick and nm not in QUICK:
            continue
        keep.append(p)
    return keep


def main():
    ap = argparse.ArgumentParser(description="손가락 사용 균형 측정")
    ap.add_argument("--variants", action="store_true",
                    help="ROLE_AFFINITY 표를 바꿔 끼워 비교")
    ap.add_argument("--quick", action="store_true",
                    help="--variants / --sweep 와 함께, 대표 4곡만")
    ap.add_argument("--sweep", action="store_true",
                    help="HAND_SHAPE_PENALTY 가중치를 쓸어 비교")
    args = ap.parse_args()

    print("=" * 78)
    print(" 손가락 사용 균형")
    print("=" * 78)

    if not (args.variants or args.sweep):
        acc = None
        for path in sorted(glob.glob(os.path.join(
                RESULTS_DIR, "*_polyphonic_result.json"))):
            nm = os.path.basename(path).replace("_polyphonic_result.json", "")
            if nm in SKIP:
                continue
            with open(path, encoding="utf-8") as f:
                acc = merge(acc, measure(json.load(f)))
        if acc is None:
            print("결과 파일이 없습니다. tools/run_batch.py --all 먼저 실행하세요.")
            return 1
        print(f"설정: ROLE_AFFINITY_CHORD_ONLY = "
              f"{shared_constants.ROLE_AFFINITY_CHORD_ONLY}")
        print()
        report("현재 결과 JSON", acc)
        return 0

    paths = midi_paths(args.quick)
    print(f"대상 {len(paths)}곡" + (" (quick)" if args.quick else ""))

    if args.sweep:
        cur = shared_constants.ROLE_AFFINITY
        for w in (0.0, 1.0, 2.0, 4.0, 8.0):
            acc = None
            for path in paths:
                notes = run_engine(path, cur,
                                   shared_constants.ROLE_AFFINITY_CHORD_ONLY, w)
                if notes:
                    acc = merge(acc, measure(notes))
            print()
            print("-" * 78)
            report(f"HAND_SHAPE_PENALTY = {w}", acc)
        return 0

    for label, affinity, chord_only, note in variants():
        acc = None
        for path in paths:
            notes = run_engine(path, affinity, chord_only)
            if notes:
                acc = merge(acc, measure(notes))
        print()
        print("-" * 78)
        print(f"  {note}")
        report(label, acc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
