"""악보에서 추출한 정답 운지 검증 (`assets/fingering_score/`).

## 무엇을 지키는가

운지가 적힌 악보 PDF 에서 좌표로 읽어 낸 정답 운지는 **조용히 틀릴 수 있다.**
숫자가 엉뚱한 음에 붙어도 형식은 멀쩡하고, 그 상태로 엔진을 '고치면' 쓰레기에
맞춰 고치는 일이 된다. 그래서 추출물 자체를 검사한다.

  1. 파일이 있고 형식이 맞다 — PIG 8열 txt 가 `pig_match.py` 파서로 읽힌다
  2. **동시 같은손가락 충돌 0** — 한 손가락이 같은 순간에 서로 다른 건반을
     누르는 일이 없다. 같은 손가락 집합을 무작위로 섞으면 수십 건이 나오므로,
     0 은 배정이 뒤섞이지 않았다는 독립 증거다
  3. **화음 안에서 음높이와 손가락 번호의 방향이 맞다** — 오른손은 높은 음일수록
     큰 번호, 왼손은 높은 음일수록 작은 번호(엄지가 안쪽). 세로 순서로 짝지은
     배정이 옳다면 거의 예외가 없어야 한다
  4. notemap 과 PIG txt 가 같은 내용이다 — 두 출력이 갈라지지 않았는가
  5. 엔진 결과와의 일치율이 기록된 범위 안이다 — 엔진 회귀 감시

설계·측정 결과: `01_Design/24_Score_Fingering_Ground_Truth.md`

실행: python tests/test_score_fingering.py

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import collections
import json
import os
import random
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
SCORE_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_score")
sys.path.insert(0, os.path.join(FINGERING_DIR, "tools"))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))

import pig_match as pm                      # noqa: E402
import measure_score_match as msm           # noqa: E402

PIECE = "deb_clai"
#: 추출 당시 수치. 벗어나면 추출이나 엔진 중 하나가 바뀐 것이다
EXPECT_NOTES = 838
#: 실곡 일치율 바닥. 측정값 52.1% (838음 중 437음).
#: 손 기준점 이동 비용(shared_constants.ANCHOR_MOVE_WEIGHT)으로 43.6% 에서
#: 올라왔다 — 바뀐 음 297개 중 137 개선 · 65 악화, p = 2.2e-07.
#:
#: **이 값의 작은 변화를 개선/악화로 읽지 말 것.** 같은 날 가중치를 바꿔
#: 44.5% 를 만든 적이 있는데, 총합 +0.9pp 가 층별 교환(정답 4번 -14.7pp ·
#: 정답 5번 +21.5pp)을 가린 것이어서 되돌렸다. 층별 정확도는 이 테스트가
#: 아니라 tools/measure_score_match.py 의 혼동 행렬 '정확도' 열에서 본다.
MIN_SIGNED = 0.48
MIN_HAND = 0.90            # 측정값 96.4%
MAX_CHORD_VIOLATION = 0.05  # 화음 방향 예외 허용 비율 (측정값 1/186)
MIN_SHUFFLE_COLLISIONS = 5


def ok(label, passed, detail=""):
    print(f"  {'PASS' if passed else 'FAIL'} {label}"
          + (f" — {detail}" if detail else ""))
    return [] if passed else [f"{label}: {detail or '실패'}"]


def load():
    return msm.load_notemap(PIECE)


# ── [1] 형식 ────────────────────────────────────────────────────────────
def check_files():
    print("\n[1] 파일과 형식")
    f = []
    pig = os.path.join(SCORE_DIR, f"{PIECE}-1_fingering.txt")
    nmp = os.path.join(SCORE_DIR, f"{PIECE}_notemap.json")
    f += ok("PIG txt 존재", os.path.exists(pig), pig)
    f += ok("notemap 존재", os.path.exists(nmp), nmp)
    if f:
        return f
    ann = pm.parse_pig(pig)
    f += ok("pig_match 파서로 읽힘", len(ann.notes) == EXPECT_NOTES,
            f"{len(ann.notes)}음 (기대 {EXPECT_NOTES})")
    f += ok("channel 과 손가락 부호가 어긋난 음 없음",
            ann.hand_mismatch == 0, f"{ann.hand_mismatch}건")
    bad = [n for n in ann.notes if not 1 <= abs(n[4]) <= 5]
    f += ok("손가락 번호가 1~5", not bad, f"{len(bad)}건")
    neg = [n for n in ann.notes if n[1] < n[0]]
    f += ok("offset >= onset", not neg, f"{len(neg)}건")
    return f


# ── [2] 동시 같은손가락 충돌 ────────────────────────────────────────────
def check_collisions():
    print("\n[2] 동시 같은손가락 충돌 — 추출이 뒤섞이지 않았는가")
    f = []
    nmap = load()
    rows = [dict(on=v["tick"], pitch=v["pitch"], hand=v["hand"],
                 finger=int(v["finger"][0]))
            for v in nmap["notes"].values()]
    real = msm.collisions(rows)
    f += ok("정답 운지의 충돌 0", real == 0, f"{real}건")
    rnd = random.Random(0)
    trials = []
    for _ in range(5):
        fs = [r["finger"] for r in rows]
        rnd.shuffle(fs)
        trials.append(msm.collisions(
            [dict(r, finger=x) for r, x in zip(rows, fs)]))
    f += ok(f"대조군(셔플)은 {MIN_SHUFFLE_COLLISIONS}건 초과",
            min(trials) > MIN_SHUFFLE_COLLISIONS, f"{trials}")
    return f


# ── [3] 화음 안 손가락 방향 ─────────────────────────────────────────────
def check_chord_direction():
    print("\n[3] 화음 안에서 음높이와 손가락 번호의 방향")
    f = []
    nmap = load()
    groups = collections.defaultdict(list)
    for v in nmap["notes"].values():
        groups[(v["tick"], v["hand"])].append((v["pitch"], int(v["finger"][0])))
    good = bad = 0
    examples = []
    for (tick, hand), items in groups.items():
        if len(items) < 2:
            continue
        items.sort()                       # 낮은 음 -> 높은 음
        fs = [x[1] for x in items]
        if len(set(fs)) != len(fs):        # 같은 번호가 섞이면 방향 판정 불가
            continue
        rising = all(a < b for a, b in zip(fs, fs[1:]))
        falling = all(a > b for a, b in zip(fs, fs[1:]))
        want = rising if hand == "Right" else falling
        if want:
            good += 1
        else:
            bad += 1
            if len(examples) < 4:
                examples.append((tick, hand, items))
    tot = good + bad
    ratio = bad / tot if tot else 0.0
    f += ok(f"방향 예외가 {MAX_CHORD_VIOLATION:.0%} 이하",
            ratio <= MAX_CHORD_VIOLATION,
            f"{bad}/{tot} = {ratio:.1%}  예시 {examples}")
    f += ok("판정 가능한 화음이 50개 이상", tot >= 50, f"{tot}개")
    return f


# ── [4] 두 출력의 일치 ──────────────────────────────────────────────────
def check_outputs_agree():
    print("\n[4] notemap 과 PIG txt 가 같은 내용인가")
    f = []
    nmap = load()
    ann = pm.parse_pig(os.path.join(SCORE_DIR, f"{PIECE}-1_fingering.txt"))
    f += ok("음표 수 동일", len(ann.notes) == len(nmap["notes"]),
            f"PIG {len(ann.notes)} vs notemap {len(nmap['notes'])}")
    # 부호 있는 손가락의 다중집합이 같아야 한다
    a = collections.Counter(n[4] for n in ann.notes)
    b = collections.Counter(
        int(v["finger"][0]) * (1 if v["hand"] == "Right" else -1)
        for v in nmap["notes"].values())
    f += ok("부호 있는 손가락 분포 동일", a == b,
            f"PIG {dict(sorted(a.items()))} / notemap {dict(sorted(b.items()))}")
    pa = collections.Counter(n[2] for n in ann.notes)
    pb = collections.Counter(v["pitch"] for v in nmap["notes"].values())
    f += ok("음높이 분포 동일", pa == pb, "다름")
    return f


# ── [5] 엔진 일치율 ────────────────────────────────────────────────────
def check_engine_match():
    print("\n[5] 엔진 결과와의 일치율 (회귀 감시)")
    f = []
    nmap = load()
    try:
        result = msm.load_result(PIECE)
    except SystemExit as exc:
        return ok("엔진 결과 존재", False, str(exc))
    midi = os.path.join(FINGERING_DIR, "assets", "midi", nmap["midi"])
    notes = msm.midi_order(midi)
    idx = msm.map_to_result(notes, result)
    tot = signed = hand = 0
    for key, g in nmap["notes"].items():
        mi = int(key)
        if mi not in idx:
            continue
        e = result[idx[mi]]
        gf, gh = int(g["finger"][0]), g["hand"]
        tot += 1
        if gh == e["hand"]:
            hand += 1
        if gf * (1 if gh == "Right" else -1) == \
                e["finger"] * (1 if e["hand"] == "Right" else -1):
            signed += 1
    f += ok("채점 음표 수 유지", tot == EXPECT_NOTES,
            f"{tot} (기대 {EXPECT_NOTES})")
    f += ok(f"부호 포함 일치 {MIN_SIGNED:.0%} 이상", signed / tot >= MIN_SIGNED,
            f"{signed}/{tot} = {signed / tot:.1%}")
    f += ok(f"손 일치 {MIN_HAND:.0%} 이상", hand / tot >= MIN_HAND,
            f"{hand}/{tot} = {hand / tot:.1%}")
    return f


def main():
    print("=" * 74)
    print(" 악보 정답 운지 검증")
    print("=" * 74)
    failures = []
    failures += check_files()
    if failures:
        print("\n파일이 없어 이후 검사를 건너뜀")
        print(f"\nFAIL {len(failures)}건")
        return 1
    failures += check_collisions()
    failures += check_chord_direction()
    failures += check_outputs_agree()
    failures += check_engine_match()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for item in failures:
        print(f"  - {item}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
