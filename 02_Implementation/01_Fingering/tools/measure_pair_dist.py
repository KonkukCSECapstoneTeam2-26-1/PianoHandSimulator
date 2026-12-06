# -*- coding: utf-8 -*-
"""손가락 쌍 분포 어긋남 — '자연스러운 손 모양' 을 수로 만드는 지표.

왜 필요한가
-----------
`Mgen`·`최저층` 은 "어느 음에 어느 손가락" 의 일치율이다. 그런데 사용자가
눈으로 보는 어색함은 개별 음이 아니라 **동시에 눌린 손가락 조합**에서
온다 — 4반음 떨어진 두 음을 2-3 으로 잡으면 검지와 중지가 자연 간격
1.81반음보다 2.19반음 더 벌어진다. 일치율이 같아도 이게 다를 수 있다.

이 도구는 악보(사람)와 엔진의 **쌍 분포 전체**를 비교한다. 10개 쌍의
비율 차이를 절대값으로 더한 것(L1)이 하나의 수이고, 낮을수록 사람의
손 모양에 가깝다.

2-3 한 쌍만 보면 안 된다
------------------------
2026-12-06 에 "2-3 과용" 으로 시작했다가, 10쌍 전부를 재고 나서야 가장
큰 구멍이 2-4(-7.3pp)이고 2-3(+5.8pp)은 셋째임을 알았다. 한 쌍을 누르는
수정은 다른 쌍으로 쏠린다 — `hs` 인상이 그랬다(인접쌍 40.1->24.4% 로
악보 28.4% 를 지나치고, 2-4 는 거꾸로 7.7->5.1% 로 더 줄었다).

맥락을 쪼개야 한다
------------------
화음(동시)과 선율(연속)의 어긋남이 다르다. 2026-12-06 기준으로
화음 L1 41.2pp · 선율 L1 18.1pp 였다. 선율은 `SEQ_SHAPE_WEIGHT` 적용으로
거의 맞췄고 남은 것은 화음이다. 둘을 합치면 이 사실이 사라진다.

사용
----
  python tools/measure_pair_dist.py                 # 달빛 악보 대조
  python tools/measure_pair_dist.py --finger        # 손가락별 사용량까지
  python tools/measure_pair_dist.py --song X        # 결과 파일만 (대조 없음)
"""
import argparse
import collections
import json
import os
import statistics as st
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, BASE_DIR)

import measure_score_match as msm              # noqa: E402
import measure_finger_balance as mfb           # noqa: E402
from piano_fingering_engine import NATURAL_GAP  # noqa: E402

#: 정답(운지 악보)이 있는 곡. 대조는 이 곡으로만 할 수 있다.
SCORE_PIECE = "deb_clai"

PAIRS = [(1, 2), (1, 3), (1, 4), (1, 5), (2, 3),
         (2, 4), (2, 5), (3, 4), (3, 5), (4, 5)]
ADJACENT = [(1, 2), (2, 3), (3, 4), (4, 5)]

#: 같은 화음으로 볼 시간 창. metrics.group_chords 와 같은 값을 쓴다.
CHORD_WINDOW_MS = 30


def load_pair(name):
    """악보 정답과 엔진 결과를 **같은 음 집합**으로 묶어 돌려준다.

    섞으면 안 된다 — 악보 주석은 채점 가능한 838음뿐이고 엔진 결과는
    1,491음 전체다. 2026-12-06 에 이 둘을 나란히 놓아 화음 쌍 수가
    313 대 645 로 나왔다(비율만 비교 가능하고 음 집합이 달랐다).
    """
    nmap = msm.load_notemap(name)
    path = os.path.join(FINGERING_DIR, "results",
                        "%s_polyphonic_result.json" % name)
    with open(path, encoding="utf-8") as fh:
        res = json.load(fh)
    midi = msm.midi_order(os.path.join(
        FINGERING_DIR, "assets", "midi", nmap.get("midi") or name + ".mid"))
    imap = msm.map_to_result(midi, res)
    rows = []
    for key, g in nmap["notes"].items():
        mi = int(key)
        if mi not in imap:
            continue
        r = res[imap[mi]]
        rows.append({"start_ms": r["start_ms"], "pitch": r["pitch"],
                     "key_hold_ms": r.get("key_hold_ms", 0),
                     "duration_ms": r.get("duration_ms", 0),
                     "h_hand": g["hand"], "h_f": int(g["finger"][0]),
                     "e_hand": r["hand"], "e_f": r["finger"]})
    return rows


def pair_counts(notes, hand_key, finger_key):
    """(동시 쌍, 연속 쌍, 동시 편차, 연속 편차).

    편차는 |실제 음 간격 - 자연 간격| 이다. hand_shape_cost 가 재는 것과
    같은 양이므로, 비용 항이 실제로 손 모양을 옮겼는지 확인할 수 있다.
    """
    sim = collections.Counter()
    seq = collections.Counter()
    dev_sim, dev_seq = [], []
    for hand in ("Left", "Right"):
        same = sorted([n for n in notes if n[hand_key] == hand],
                      key=lambda x: x["start_ms"])
        for i, a in enumerate(same):
            for b in same[i + 1:]:
                if b["start_ms"] - a["start_ms"] > CHORD_WINDOW_MS:
                    break
                if a[finger_key] == b[finger_key]:
                    continue
                k = _key(a[finger_key], b[finger_key])
                sim[k] += 1
                dev_sim.append(abs(abs(b["pitch"] - a["pitch"])
                                   - NATURAL_GAP[k]))
        # mono_runs 는 hand/finger 키를 기대하므로 맞춰 넘긴다.
        view = [dict(n, hand=n[hand_key], finger=n[finger_key])
                for n in notes]
        for run in mfb.mono_runs(view, hand):
            for a, b in zip(run, run[1:]):
                if a["finger"] == b["finger"]:
                    continue
                k = _key(a["finger"], b["finger"])
                seq[k] += 1
                dev_seq.append(abs(abs(b["pitch"] - a["pitch"])
                                   - NATURAL_GAP[k]))
    return sim, seq, dev_sim, dev_seq


def _key(fa, fb):
    return (fa, fb) if fa < fb else (fb, fa)


def ratios(counter):
    total = sum(counter.values()) or 1
    return {p: 100.0 * counter[p] / total for p in PAIRS}


def l1(human, engine):
    """쌍 분포 어긋남 총량 (pp). 0 이면 분포가 같다."""
    return sum(abs(engine[p] - human[p]) for p in PAIRS)


def in_chord(notes, hand_key):
    """음별로 '화음 구성음인가' — 같은 손에서 창 안에 동시음이 있는지."""
    flag = {}
    for hand in ("Left", "Right"):
        same = sorted([n for n in notes if n[hand_key] == hand],
                      key=lambda x: x["start_ms"])
        for i, a in enumerate(same):
            near = False
            for b in same[i + 1:]:
                if b["start_ms"] - a["start_ms"] > CHORD_WINDOW_MS:
                    break
                near = True
                break
            if not near:
                for b in reversed(same[:i]):
                    if a["start_ms"] - b["start_ms"] > CHORD_WINDOW_MS:
                        break
                    near = True
                    break
            flag[id(a)] = near
    return flag


def report(name, show_finger=False):
    rows = load_pair(name)
    H = pair_counts(rows, "h_hand", "h_f")
    E = pair_counts(rows, "e_hand", "e_f")
    print("=" * 72)
    print(" 손가락 쌍 분포 — %s · 채점 가능한 %d음" % (name, len(rows)))
    print("=" * 72)
    for idx, lab, dk in ((0, "동시(화음)", 2), (1, "연속(선율)", 3)):
        hr, er = ratios(H[idx]), ratios(E[idx])
        print()
        print(" [%s]  악보 %d쌍 / 엔진 %d쌍"
              % (lab, sum(H[idx].values()), sum(E[idx].values())))
        print("  %-7s %8s %8s %10s  %s" % ("쌍", "악보", "엔진", "차이", "자연간격"))
        for p in sorted(PAIRS, key=lambda q: -abs(er[q] - hr[q])):
            print("  %d-%-5d %7.1f%% %7.1f%% %+9.1fpp  %4.2f"
                  % (p[0], p[1], hr[p], er[p], er[p] - hr[p], NATURAL_GAP[p]))
        print("  " + "-" * 50)
        print("  어긋남 총량(L1)  %.1fpp" % l1(hr, er))
        print("  인접쌍 합        악보 %.1f%% · 엔진 %.1f%%"
              % (sum(hr[p] for p in ADJACENT), sum(er[p] for p in ADJACENT)))
        print("  자연 간격 편차   악보 %.2f반음 · 엔진 %.2f반음"
              % (st.fmean(H[dk]), st.fmean(E[dk])))

    if not show_finger:
        return
    print()
    print("=" * 72)
    print(" 손가락 사용량 — 화음/선율로 쪼갠 것")
    print("=" * 72)
    print(" 쌍이 어긋나는 원인이 '어느 손가락을 안 쓰는가' 인지 보려면 필요하다.")
    print(" 2026-12-06: 2-4 가 -7.3pp 인데 약지 총량은 맞았다(17.0 대 17.8%).")
    print(" 원인은 약지 회피가 아니라 중지 대체였다(15.2 대 20.1%).")
    for lab, hk, fk in (("악보", "h_hand", "h_f"), ("엔진", "e_hand", "e_f")):
        flag = in_chord(rows, hk)
        for ctx, want in (("화음", True), ("선율", False)):
            g = [n for n in rows if flag.get(id(n)) == want]
            cnt = collections.Counter(n[fk] for n in g)
            print("  %-5s %-5s %4d음  " % (lab, ctx, len(g)), end="")
            for f in (1, 2, 3, 4, 5):
                print("f%d %5.1f%%  " % (f, 100.0 * cnt[f] / len(g)), end="")
            print()


def main(argv):
    ap = argparse.ArgumentParser(description="손가락 쌍 분포 어긋남")
    ap.add_argument("--song", default=SCORE_PIECE)
    ap.add_argument("--finger", action="store_true",
                    help="손가락별 사용량을 화음/선율로 쪼개 함께 출력")
    args = ap.parse_args(argv)
    if args.song != SCORE_PIECE:
        print("정답 운지 악보가 있는 곡은 %s 뿐이다. 대조할 수 없다."
              % SCORE_PIECE)
        return 1
    report(args.song, show_finger=args.finger)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
