"""연결 벌점 시간 감쇠(`CONNECTION_DECAY_MS`) 임계값 측정.

## 무엇을 고치려는 것인가

전환 비용의 '연결' 항들 — 멜로디 연속성(레가토 보상 −20 / 도약 벌점 +30),
아르페지오 롤링(같은 손가락 반복 +60 · 방향 불일치 +35 · 엄지 넘기기 +40/+20 ·
순차 보상 −20), 손가락 교차(+2000 하드) — 은 **앞 음과 이어 치는 상황**을
전제한다. 그런데 엔진은 이 항들을 경과 시간과 무관하게 같은 크기로 적용했다.

실측: 같은 6음 피겨를 쉼표만 265ms → 10초로 늘려도 운지가 한 글자도 바뀌지
않았다. 그 결과 앞 피겨의 마지막 운지가 다음 피겨를 끌어당겨, 실곡 22곡에서
2회 이상 반복된 음형 128개 중 23개(18.0%, 798음)가 회차마다 다른 운지를 받았다.
근거: 01_Design/13_Cost_Function_Design.md §8

## 무엇을 재는가

임계값 T 를 바꿔 전곡을 재생성하고, 네 가지를 함께 본다. 하나만 보면
"B14 는 좋아졌는데 하드 위반이 생겼다" 같은 교환을 놓친다.

  B14  자기 비일관성 — 고치려는 대상. 낮을수록 좋다
  A    하드 제약 위반 합계 — **0 을 유지해야 한다** (타협 불가)
  유실 음표 수 — 늘어나면 안 된다
  Mgen 기준 운지(교재) 일치율 — 떨어지면 안 된다

T 를 너무 크게 잡으면 **이어 쳐야 하는 악구에서도 연결 항이 죽는다.** 그러면
레가토 보상과 교차 금지가 함께 풀려 운지가 거칠어진다. Mgen 과 하드 위반이
그 신호를 잡는다.

## 실행

    python tools/measure_connection_decay.py              # 기본 스윕
    python tools/measure_connection_decay.py --quick      # 3곡만 (빠른 확인)
    python tools/measure_connection_decay.py --values 0,150,300

전곡 1회 통과가 약 25초이므로 기본 스윕(7점)은 3분 안팎 걸린다.
`results/` 를 덮어쓰지 않고 임시 폴더에 쓴다.

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import contextlib
import glob
import io
import os
import shutil
import sys
import tempfile
import unicodedata

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
MIDI_DIR = os.path.join(FINGERING_DIR, "assets", "midi")
REF_FINGERING_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_ref")
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, BASE_DIR)

import piano_fingering_engine as engine  # noqa: E402
import metrics as M  # noqa: E402
import pig_match as pm  # noqa: E402

#: 기본 스윕 값 (ms). 0 = 감쇠 없음(변경 전 동작)
DEFAULT_VALUES = (0.0, 50.0, 100.0, 150.0, 200.0, 300.0, 500.0, 1000.0)

#: --quick 에서 쓸 곡 (비일관이 관측된 곡 + 기준 코퍼스 두 곡)
QUICK = ("deb_clai", "prelude-mi-mineur", "ref_06_position_shift")


def _w(t):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in str(t))


def _pad(t, n):
    return str(t) + " " * max(0, n - _w(t))


def midi_files(quick=False):
    paths = sorted(glob.glob(os.path.join(MIDI_DIR, "*.mid")))
    paths += sorted(glob.glob(os.path.join(MIDI_DIR, "reference", "*.mid")))
    out = []
    for p in paths:
        name = os.path.splitext(os.path.basename(p))[0]
        if name in M.__dict__.get("SKIP", ()) or name in {
                "test", "v2_test", "complex_test"}:
            continue
        if quick and name not in QUICK:
            continue
        out.append((name, p))
    return out


def run_corpus(value, files, work_dir):
    """임계값 `value` 로 전곡을 재생성하고 지표를 집계한다."""
    engine.CONNECTION_DECAY_MS = value
    out_dir = os.path.join(work_dir, f"d{value:g}")
    os.makedirs(out_dir, exist_ok=True)

    agg = {"notes": 0, "hard": 0, "repeated": 0, "split": 0,
           "split_notes": 0, "songs": 0, "failed": []}
    for name, path in files:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                result = engine.analyze_polyphonic(path, output_dir=out_dir)
        except Exception as exc:
            agg["failed"].append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        notes = M.load_notes(result)
        if not notes:
            continue
        chords = M.group_chords(notes)
        agg["songs"] += 1
        agg["notes"] += len(notes)

        # 하드 제약 (metrics.py [A] 와 같은 항목)
        s1, _t, _e = M.check_max_span(chords, adjacent_only=True)
        s2, _t, _e = M.check_max_span(chords, adjacent_only=False)
        mono, _t, _e = M.check_monotonicity(chords)
        conf, _edge, _mx, _e = M.check_simultaneous_conflict(notes)
        dup, _c, _e = M.check_duplicate_in_chord(chords)
        un, _e = M.check_unassigned(notes)
        yaw, roll, _a, _b, _e = M.check_rom(notes)
        i_span, i_dup, i_key, i_mono, _n, _e = M.check_instant_constraints(notes)
        agg["hard"] += (s1 + s2 + mono + conf + dup + un + yaw + roll
                        + i_span + i_dup + i_key + i_mono)

        rf = M.repeated_figures(chords)
        agg["repeated"] += rf["repeated"]
        agg["split"] += rf["inconsistent"]
        agg["split_notes"] += rf["notes"]
    return agg


def run_match(value, work_dir):
    """기준 운지(교재) 일치율. 주석자 1명이므로 Mgen=Mhigh=Msoft."""
    engine.CONNECTION_DECAY_MS = value
    paths = sorted(glob.glob(os.path.join(REF_FINGERING_DIR,
                                          "*_fingering.txt")))
    if not paths:
        return None, 0
    groups, _err = pm.group_by_piece(paths)
    sub = os.path.join(work_dir, f"m{value:g}")
    os.makedirs(sub, exist_ok=True)
    num = den = 0
    for piece in sorted(groups):
        with contextlib.redirect_stdout(io.StringIO()):
            r = pm.evaluate_piece(piece, groups[piece], sub, quiet=True)
        if r:
            num += r["rates"]["Mgen"] * r["n"]
            den += r["n"]
    return (num / den if den else None), den


def main(argv):
    parser = argparse.ArgumentParser(
        description="연결 벌점 시간 감쇠 임계값 스윕")
    parser.add_argument("--values",
                        help="쉼표로 구분한 임계값 목록 (ms). 기본 "
                             + ",".join(f"{v:g}" for v in DEFAULT_VALUES))
    parser.add_argument("--quick", action="store_true",
                        help=f"{len(QUICK)}곡만 돌린다 ({', '.join(QUICK)})")
    args = parser.parse_args(argv)

    values = ([float(v) for v in args.values.split(",")] if args.values
              else list(DEFAULT_VALUES))
    files = midi_files(quick=args.quick)
    if not files:
        print(f"MIDI 를 찾지 못함: {MIDI_DIR}")
        return 2

    baseline = engine.CONNECTION_DECAY_MS
    work = tempfile.mkdtemp(prefix="decay_sweep_")
    print("=" * 96)
    print(f" 연결 벌점 시간 감쇠 스윕 — {len(files)}곡"
          + (" (quick)" if args.quick else ""))
    print("=" * 96)
    print(_pad("임계값", 10) + _pad("음표", 9) + _pad("하드위반", 11)
          + _pad("반복음형", 10) + _pad("갈림", 8) + _pad("비율", 9)
          + _pad("영향음표", 11) + _pad("Mgen", 9) + "판정")
    print("-" * 96)
    rows = []
    try:
        base = None
        for value in values:
            agg = run_corpus(value, files, work)
            mgen, mden = run_match(value, work)
            if base is None:
                base = (agg["notes"], mgen)
            ratio = (agg["split"] / agg["repeated"] * 100
                     if agg["repeated"] else 0.0)
            flags = []
            if agg["hard"]:
                flags.append("하드위반")
            if agg["notes"] < base[0]:
                flags.append(f"유실+{base[0] - agg['notes']}")
            if mgen is not None and base[1] is not None \
                    and mgen < base[1] - 1e-9:
                flags.append(f"Mgen-{(base[1] - mgen) * 100:.1f}pp")
            print(_pad(f"{value:g}ms", 10) + _pad(agg["notes"], 9)
                  + _pad(agg["hard"], 11) + _pad(agg["repeated"], 10)
                  + _pad(agg["split"], 8) + _pad(f"{ratio:.1f}%", 9)
                  + _pad(agg["split_notes"], 11)
                  + _pad(f"{mgen * 100:.1f}%" if mgen is not None else "—", 9)
                  + (" · ".join(flags) if flags else "OK"))
            for f in agg["failed"]:
                print(f"    [실패] {f}")
            rows.append((value, agg, mgen))
    finally:
        engine.CONNECTION_DECAY_MS = baseline
        shutil.rmtree(work, ignore_errors=True)

    print("-" * 96)
    print(" 하드위반 0 · 유실 증가 없음 · Mgen 하락 없음 을 모두 지키면서")
    print(" '갈림' 이 가장 낮은 값을 고른다. 하나만 보고 고르면 교환을 놓친다.")
    print(f" 기준(0ms, 변경 전): 갈림 {rows[0][1]['split']}개 · "
          f"영향 {rows[0][1]['split_notes']}음" if rows else "")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
