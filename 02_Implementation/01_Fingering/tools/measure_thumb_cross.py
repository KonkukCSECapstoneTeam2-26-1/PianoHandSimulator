"""손가락 교차 측정 — 엄지가 다른 손가락을 얼마나 지나치고 있는가.

## 왜 필요한가

순간 단위 순서 제약(C3)에서 엄지를 판정에서 통째로 빼고 있었다. 엄지
넘기기(thumb-under)가 정상 주법이라는 이유였는데, 그 면제에 **양의 한계가
없어서** 엄지가 소지보다 12반음 위 건반을 1.1초간 누르는 자세가 통과했다.

이 도구는 그 결함을 드러낸 측정을 재현한다. 결과 JSON 을 **점유 구간이
겹치는 모든 쌍**에 대해 훑는다. 화음 단위가 아니라 시간 구간 겹침 기준이어야
한다 — 서로 다른 화음에 속한 두 음이 동시에 눌려 있는 경우가 결함이 숨어
있던 자리다.

판정 기준은 두 가지를 나눠서 본다.

| 구분 | 뜻 |
|---|---|
| **교차** | pitch 순 ↔ 손가락 순이 역전된 쌍 |
| **한계 초과** | 그중 `MAX_THUMB_CROSS` (실측 손 기하 상한)를 넘은 쌍 |

한계 이내의 교차는 정상 엄지 넘기기이므로 결함이 아니다. 두 값을 같이 내는
이유는, 제약을 넣은 뒤 "교차가 사라졌다" 가 아니라 "불가능한 교차만
사라졌다" 를 확인해야 하기 때문이다.

설계: `01_Design/20_Thumb_Cross_Constraint.md`

실행
  python tools/measure_thumb_cross.py                 # 전곡 요약
  python tools/measure_thumb_cross.py --detail        # 뒤집힘×겹침 교차표
  python tools/measure_thumb_cross.py --examples deb_clai   # 한 곡의 실례

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import glob
import json
import os
import sys
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import shared_constants  # noqa: E402

RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
LIMIT = shared_constants.MAX_THUMB_CROSS

#: 합성 소품은 통계에 의미가 없다
SKIP = {"test", "v2_test", "complex_test"}

#: 뒤집힘 크기 구간 (반음)
INV_BINS = [(1, 2), (2, 4), (4, 7), (7, 13), (13, 10 ** 9)]
#: 겹침 지속 구간 (ms)
OV_BINS = [(0, 50), (50, 100), (100, 200), (200, 500), (500, 10 ** 9)]


def crossing_pairs(notes):
    """점유가 겹치고 손가락 순서가 역전된 쌍을 모두 돌려준다.

    각 항목: (hand, a, b, 뒤집힘 반음, 겹침 ms, 상대 손가락, 한계 초과 여부).
    `a` 가 먼저 눌린 음이다.
    """
    out = []
    for hand, hand_id in (("Left", 0), ("Right", 1)):
        hs = sorted((n for n in notes if n["hand"] == hand),
                    key=lambda n: n["start_ms"])
        for i, a in enumerate(hs):
            a_end = a["start_ms"] + a["key_hold_ms"]
            for b in hs[i + 1:]:
                if b["start_ms"] >= a_end - 1e-6:
                    break   # start_ms 정렬이므로 이후도 겹치지 않는다
                if a["finger"] == b["finger"]:
                    continue
                lo, hi = (a, b) if a["finger"] < b["finger"] else (b, a)
                inv = (lo["pitch"] - hi["pitch"] if hand_id == 1
                       else hi["pitch"] - lo["pitch"])
                if inv <= 0:
                    continue
                overlap = (min(a_end, b["start_ms"] + b["key_hold_ms"])
                           - b["start_ms"])
                other = hi["finger"] if lo["finger"] == 1 else lo["finger"]
                items = [(a["pitch"], a["finger"]), (b["pitch"], b["finger"])]
                over = engine.count_thumb_cross_violations(items, hand_id) > 0
                out.append((hand, a, b, inv, overlap, other, over))
    return out


def load(name_filter=None):
    """결과 JSON 을 곡별로 읽는다."""
    songs = []
    for path in sorted(glob.glob(os.path.join(RESULTS_DIR,
                                              "*_polyphonic_result.json"))):
        name = os.path.basename(path).replace("_polyphonic_result.json", "")
        if name in SKIP:
            continue
        if name_filter and name_filter.lower() not in name.lower():
            continue
        with open(path, encoding="utf-8") as f:
            songs.append((name, json.load(f)))
    return songs


def summary(songs):
    print(f"MAX_THUMB_CROSS = {LIMIT}  (반음)")
    print()
    print(f"{'곡':<40}{'음표':>7}{'교차':>7}{'한계내':>8}{'한계초과':>9}")
    print("-" * 71)
    t_notes = t_cross = t_ok = t_bad = 0
    thumbless = 0
    for name, notes in songs:
        pairs = crossing_pairs(notes)
        bad = sum(1 for p in pairs if p[6])
        thumbless += sum(1 for p in pairs
                         if 1 not in (p[1]["finger"], p[2]["finger"]))
        t_notes += len(notes)
        t_cross += len(pairs)
        t_bad += bad
        t_ok += len(pairs) - bad
        mark = "" if bad == 0 else "  <<<"
        print(f"{name:<40}{len(notes):>7}{len(pairs):>7}"
              f"{len(pairs) - bad:>8}{bad:>9}{mark}")
    print("-" * 71)
    print(f"{'합계':<40}{t_notes:>7}{t_cross:>7}{t_ok:>8}{t_bad:>9}")
    print()
    print(f"교차쌍 중 엄지를 끼지 않은 쌍: {thumbless}개")
    if t_cross and thumbless == 0:
        print("  → 교차는 전부 엄지가 관여한다. 2~5번의 상호 순서는 지켜지고 있다.")
    return t_bad


def detail(songs):
    pairs = [p for _n, notes in songs for p in crossing_pairs(notes)]
    if not pairs:
        print("교차쌍이 없습니다.")
        return
    print()
    print("뒤집힘 크기(반음) × 겹침 지속(ms)")
    print("-" * 78)
    head = "  뒤집힘 \\ 겹침 "
    for lo, hi in OV_BINS:
        head += f"{str(lo) + '~' + (str(hi) if hi < 10 ** 9 else ''):>11}"
    print(head + f"{'계':>7}")
    for ilo, ihi in INV_BINS:
        label = f"{ilo}~{ihi - 1}" if ihi < 10 ** 9 else f"{ilo}~"
        line = f"  {label:>12} 반음"
        total = 0
        for tlo, thi in OV_BINS:
            c = sum(1 for p in pairs if ilo <= p[3] < ihi and tlo <= p[4] < thi)
            total += c
            line += f"{c:>11}"
        print(line + f"{total:>7}")
    line = f"  {'계':>12}     "
    for tlo, thi in OV_BINS:
        line += f"{sum(1 for p in pairs if tlo <= p[4] < thi):>11}"
    print(line + f"{len(pairs):>7}")
    print()
    print("엄지와 교차한 상대 손가락 (한계 / 초과쌍)")
    print("-" * 78)
    counts = Counter(p[5] for p in pairs)
    bad = Counter(p[5] for p in pairs if p[6])
    for f in sorted(counts):
        print(f"  {f}번 (한계 {LIMIT.get(f, '-')}반음): 교차 {counts[f]:>4} · "
              f"초과 {bad.get(f, 0):>4}")


def examples(songs, limit=20):
    for name, notes in songs:
        pairs = [p for p in crossing_pairs(notes) if p[6]]
        print()
        print(f"[{name}] 한계 초과 {len(pairs)}쌍" +
              ("" if len(pairs) <= limit else f" (앞 {limit}개)"))
        print("-" * 78)
        if not pairs:
            print("  없음")
            continue
        for hand, a, b, inv, ov, other, _bad in pairs[:limit]:
            print(f"  {a['start_ms'] / 1000:8.2f}s {hand:<5} "
                  f"f{a['finger']}(p{a['pitch']}, {a['key_hold_ms']:6.0f}ms) + "
                  f"f{b['finger']}(p{b['pitch']}, {b['key_hold_ms']:6.0f}ms)  "
                  f"뒤집힘 {inv:>2}반음 (1-{other} 한계 {LIMIT.get(other, '-')}) · "
                  f"겹침 {ov:5.0f}ms")


def main():
    ap = argparse.ArgumentParser(description="손가락 교차·엄지 교차 한계 측정")
    ap.add_argument("--detail", action="store_true",
                    help="뒤집힘 크기 × 겹침 지속 교차표")
    ap.add_argument("--examples", metavar="곡이름",
                    help="한 곡(부분 일치)의 한계 초과 실례")
    args = ap.parse_args()

    print("=" * 71)
    print(" 손가락 교차 측정 (엄지 교차 한계)")
    print("=" * 71)
    songs = load(args.examples)
    if not songs:
        print("결과 파일이 없습니다. 먼저 tools/run_batch.py --all 를 실행하세요.")
        return 1
    bad = summary(songs)
    if args.detail:
        detail(songs)
    if args.examples:
        examples(songs)
    print()
    print("=" * 71)
    print(f"한계 초과 교차 {bad}쌍")
    return 0


if __name__ == "__main__":
    sys.exit(main())
