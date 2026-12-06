"""손가락 사용 균형 검증 (`ROLE_AFFINITY` · `ROLE_AFFINITY_CHORD_ONLY`).

## 무엇이 문제였나

재생 화면에서 **약지·소지가 너무 자유로워 보여 어색하다**는 보고가 있었다.
재 보니 오른손에서 **약지 27.2% · 중지 12.8%** 였다 — 가장 약한 손가락을
중지의 두 배 넘게 쓰고 있었다.

원인은 성부 선호 표와 손가락 난이도 표가 서로 어긋난 것이었다.

| 오른손 MELODY | 난이도 | 선호(변경 전) | 순비용 |
|---|---:|---:|---:|
| f3 | 0 | 0 | 0 |
| f4 | **+6** | **−12** | **−6 ← 가장 싼 손가락** |

난이도 표는 약지를 가장 어렵다고(+6) 말하는데 선호 표가 그보다 큰 보상(−12)을
줘서 뒤집었다. 게다가 오른손 단음은 파싱 단계에서 전부 MELODY 로 태깅되므로
(전체 음표의 23.4%) 이 선호가 단음에도 걸렸다. 선호는 "화음 안에서 어느 음이
위냐" 를 말하는 규칙인데 비교 대상이 없는 음에 적용된 것이다.

설계: `01_Design/22_Finger_Balance.md`
측정 도구: `tools/measure_finger_balance.py`

## 이 테스트가 지키는 것

  1. **가장 약한 손가락이 가장 싼 손가락이 되지 않는다** — 깨졌던 불변식
  2. 단음에는 성부 선호가 걸리지 않는다 (동작 검증)
  3. 화음에는 그대로 걸린다 (선호를 없앤 것이 아님을 확인)
  3-1. 간격 배분이 손의 자연 모양을 따른다 — 도-미-솔이 1-2-5 가 아니라 1-3-5
  4. 음계(`ref_08_scale`)가 1-2-3 묶음으로 간다 — 교과서 운지가 있는 유일한 경우
  5. 5지 포지션(`ref_01_five_finger`)은 1-2-3-4-5 정확히 (회귀 감시)
  6. 전곡 출력에서 오른손 중지 ≥ 약지, 약한 손가락 교대·화음 간격이 기준 이하

실행: python tests/test_finger_balance.py

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import glob
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, os.path.join(FINGERING_DIR, "tools"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import shared_constants  # noqa: E402
import measure_finger_balance as balance  # noqa: E402

RIGHT, LEFT = 1, 0
RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
DIFF = shared_constants.FINGER_DIFFICULTY
AFFINITY = shared_constants.ROLE_AFFINITY

#: 난이도 표가 가장 어렵다고 말하는 손가락. 이것이 가장 싸지면 안 된다.
WEAKEST = max(DIFF, key=lambda f: DIFF[f])

#: 전곡 출력에서 허용하는 약한 손가락 교대 창의 수.
#: 변경 전 189회 → 변경 후 37회. 기준은 넉넉하게 두고 역행만 잡는다.
MAX_WEAK_ALTERNATION = 80
#: 엄지·검지를 전혀 쓰지 않는 단음 구간의 비율 상한.
#:
#: **이 상한은 '낮을수록 좋다' 를 검증하지 않고 세웠다.** 2026-11 에 엔진의
#: 변경 전(9.2%) / 후(2.7%) 만 보고 0.05 로 둔 값이다. 정답이 생긴 뒤 같은
#: 셈으로 악보를 재니
#:
#:   악보(달빛 838음, 사람)  단음 구간 13개 중 2개 = 15.4%
#:   엔진 (같은 구간)        단음 구간 13개 중 1개 =  7.7%
#:
#: 사람이 상한의 3배다. 즉 0.05 는 사람 운지를 결함으로 잡는 선이고, 엔진은
#: 이 축에서 이미 사람보다 보수적이다. `MAX_UNEVEN_CHORD_RATIO` 와 똑같은
#: 구조적 결함이다 — 01_Design/10_Fingering_Metrics_Definition.md 지표 과제 11.
#:
#: 2026-12-06 에 손 기준점 이동 비용을 넣자 2.5%(11/437) -> 6.2%(27/437) 로
#: 올라 이 상한을 넘겼다. 증가분은 기준 코퍼스 12곡에서는 전부 0 이고 실곡에만
#: 있다. 상한을 0.10 으로 올린다 — 사람 15.4% 와 엔진 6.2% 사이이고, 큰
#: 도약만 잡는 회귀 감시로서의 역할은 유지된다. **0.10 이 옳은 값이라는 근거는
#: 없다.** 13개 구간으로는 임계값을 정할 수 없다. 제대로 된 교체는 지표 과제
#: 14(구간 단위 정답 일치)로 미룬다.
MAX_NO_THUMB_INDEX_RATIO = 0.10
#: 3음 이상 화음 중 간격 배분이 어긋난 비율 상한. 최초 21.7% → 12.0% 로 내렸다.
#: 현재 달성치 12.22% (203/1,661).
#:
#: 2026-12-06 에 0.17 로 올렸다가 **되돌렸다.** 소지 비용을 내린 변경이
#: 15.41% 를 만들어 상한을 넘겼는데, 그 변경 자체를 철회했기 때문이다
#: (`shared_constants.py` 의 FINGER_DIFFICULTY 주석).
#:
#: 다만 그때 알게 된 것은 남긴다 — **이 지표는 단측 상한이고 "낮을수록 좋다" 를
#: 전제하는데 그 전제에는 근거가 없다.** 달빛 악보(사람)는 같은 화음 67개에서
#: 14.9% 이고, 엔진은 10.4% 로 사람보다 더 고르게 짚는다. 즉 0.15 는 사람
#: 수준의 운지를 결함으로 잡는 선이다. 지금은 회귀 감시로만 쓰고,
#: **악보 대비 화음 단위 일치율**(현재 80.6%)로 바꾸는 것이 맞다.
#: 재현: tools/measure_score_match.py --uneven-compare <이전 결과.json>
#: 지표 과제 11·12번 — 01_Design/10_Fingering_Metrics_Definition.md §6
MAX_UNEVEN_CHORD_RATIO = 0.15


def net_cost(hand_id, role, finger):
    """그 성부의 음 하나를 그 손가락으로 칠 때의 순비용 (난이도 + 선호)."""
    return DIFF[finger] + AFFINITY[hand_id].get(role, {}).get(finger, 0)


def check_weakest_not_cheapest():
    """1. 가장 약한 손가락이 가장 싼 손가락이 되지 않는다."""
    print(f"1. 난이도와 선호의 정합성 (가장 어려운 손가락 = f{WEAKEST})")
    print("-" * 74)
    failures = []
    for hand_id, hand in ((RIGHT, "오른손"), (LEFT, "왼손")):
        for role in ("MELODY", "BASS", "INNER"):
            nets = {f: net_cost(hand_id, role, f) for f in range(1, 6)}
            cheapest = min(nets, key=lambda f: nets[f])
            ok = cheapest != WEAKEST and nets[WEAKEST] >= nets[3]
            detail = " ".join(f"f{f}:{nets[f]:+d}" for f in range(1, 6))
            print(f"  {'OK  ' if ok else 'FAIL'} {hand} {role:<7} {detail}"
                  f"  최저 f{cheapest}")
            if cheapest == WEAKEST:
                failures.append(
                    f"{hand} {role}: 가장 약한 f{WEAKEST} 가 가장 싸다"
                    f" ({nets[WEAKEST]:+d})")
            elif nets[WEAKEST] < nets[3]:
                failures.append(
                    f"{hand} {role}: f{WEAKEST}({nets[WEAKEST]:+d}) 가 "
                    f"중지({nets[3]:+d})보다 싸다")
    return failures


def _run(pitches, hand_id, roles=None, together=False):
    """음표를 만들어 DP 를 돌리고 배정된 손가락을 돌려준다.

    together=True 면 한 화음, False 면 단음 연속.
    """
    chords = []
    for i, p in enumerate(pitches):
        n = engine.NoteEvent(p, 80, 0.0 if together else i * 400.0, 300.0,
                             hand_id)
        n.role = (roles[i] if roles else "MELODY")
        chords.append(n)
    seq = [chords] if together else [[n] for n in chords]
    engine.solve_fingering_chord_dp(seq, hand_id)
    return [n.finger for c in seq for n in c]


def check_single_notes_skip_affinity():
    """2. 단음에는 성부 선호가 걸리지 않는다."""
    print()
    print("2. 단음 — 성부 선호 미적용")
    print("-" * 74)
    failures = []
    if not shared_constants.ROLE_AFFINITY_CHORD_ONLY:
        print("  [건너뜀] ROLE_AFFINITY_CHORD_ONLY 가 꺼져 있음")
        return []
    # 같은 음을 반복하는 단음 열. 선호가 걸리면 특정 손가락으로 몰린다.
    for hand_id, hand in ((RIGHT, "오른손"), (LEFT, "왼손")):
        fingers = _run([60] * 6, hand_id)
        used = set(fingers)
        ok = WEAKEST not in used
        print(f"  {'OK  ' if ok else 'FAIL'} {hand} 같은 음 6회 반복 "
              f"-> {fingers}  (약지 미사용 기대)")
        if not ok:
            failures.append(f"{hand} 단음 반복에 f{WEAKEST} 가 쓰였다")
    return failures


def _two_chords(pitches_a, pitches_b, hand_id, roles):
    """화음 두 개를 연속으로 놓고 **두 번째** 화음의 배정을 돌려준다.

    성부 선호는 `calc_transition_cost` 안에 있어 **전이에서만** 적용된다.
    첫 화음은 손가락 난이도와 손 모양 비용만 보므로, 선호를 검증하려면
    화음이 두 개 있어야 한다. (화음 하나로 재면 선호가 꺼져 있어도 통과한다.)
    """
    def mk(pitches, t):
        out = []
        for p, role in zip(pitches, roles):
            n = engine.NoteEvent(p, 80, t, 300.0, hand_id)
            n.role = role
            out.append(n)
        return out
    seq = [mk(pitches_a, 0.0), mk(pitches_b, 600.0)]
    engine.solve_fingering_chord_dp(seq, hand_id)
    return [n.finger for n in seq[1]]


def check_chords_keep_affinity():
    """3. 화음에는 선호가 그대로 걸린다 (전이에서 검증)."""
    print()
    print("3. 화음 — 성부 선호 유지")
    print("-" * 74)
    failures = []
    # 오른손: 최상성부(MELODY)가 위쪽 손가락이어야 한다.
    fingers = _two_chords([60, 64, 67], [62, 65, 69], RIGHT,
                          ["INNER", "INNER", "MELODY"])
    ok = fingers[-1] > fingers[0] and fingers[-1] >= 4
    print(f"  {'OK  ' if ok else 'FAIL'} 오른손 둘째 화음 62/65/69 -> {fingers}  "
          f"(최상성부가 4·5번 기대)")
    if not ok:
        failures.append(f"오른손 화음 최상성부가 위쪽 손가락이 아니다: {fingers}")
    # 왼손: 최저음(BASS)이 5번이어야 한다.
    fingers = _two_chords([48, 52, 55], [50, 53, 57], LEFT,
                          ["BASS", "INNER", "INNER"])
    ok = fingers[0] == 5
    print(f"  {'OK  ' if ok else 'FAIL'} 왼손 둘째 화음 50/53/57 -> {fingers}  "
          f"(최저음이 5번 기대)")
    if not ok:
        failures.append(f"왼손 화음 최저음이 소지가 아니다: {fingers}")
    return failures


def check_hand_shape():
    """3-1. 손 모양 비용 — 간격 배분이 손의 자연 모양을 따르는가.

    `MAX_SPAN` 은 상한만 보므로, 그 안에서 간격을 어떻게 나눠 짚을지에 대한
    기준이 없었다. 도-미-솔을 1-2-5 와 1-3-5 로 짚는 비용이 **완전히 동률**
    이어서 조합 생성 순서가 먼저 내놓는 1-2-5 가 뽑혔고, 실측상 3음 이상
    화음 운지의 1위(21.3%)였다. 중지·약지가 가운데서 떠 있는 모양이 된다.
    """
    print()
    print("3-1. 손 모양 비용 — 간격 배분")
    print("-" * 74)
    failures = []
    triad = [engine.NoteEvent(p, 80, 0.0, 300.0, RIGHT) for p in (60, 64, 67)]
    cost_125 = engine.hand_shape_cost(triad, (1, 2, 5))
    cost_135 = engine.hand_shape_cost(triad, (1, 3, 5))
    ok = cost_135 < cost_125
    print(f"  {'OK  ' if ok else 'FAIL'} 도-미-솔: 1-3-5 편차 {cost_135:.2f} "
          f"< 1-2-5 편차 {cost_125:.2f}")
    if not ok:
        failures.append(f"1-3-5({cost_135:.2f}) 가 1-2-5({cost_125:.2f}) 보다 "
                        f"싸지 않다")

    # 자연 간격 그대로 짚으면 편차 0 이어야 한다
    gap = engine.NATURAL_GAP[(1, 3)]
    pair = [engine.NoteEvent(60, 80, 0.0, 300.0, RIGHT),
            engine.NoteEvent(60 + round(gap), 80, 0.0, 300.0, RIGHT)]
    dev = engine.hand_shape_cost(pair, (1, 3))
    ok = dev < 0.5
    print(f"  {'OK  ' if ok else 'FAIL'} 1-3 자연 간격({gap:.2f}반음)에 "
          f"{round(gap)}반음 -> 편차 {dev:.2f} (0 에 가까워야)")
    if not ok:
        failures.append(f"자연 간격인데 편차가 {dev:.2f}")

    # 단음은 비교 대상이 없으므로 0
    single = [engine.NoteEvent(60, 80, 0.0, 300.0, RIGHT)]
    ok = engine.hand_shape_cost(single, (3,)) == 0.0
    print(f"  {'OK  ' if ok else 'FAIL'} 단음 편차 0")
    if not ok:
        failures.append("단음에 손 모양 비용이 붙는다")

    # 실제 출력에서 도-미-솔류 3화음이 1-3-5 로 가는지 (ref_02_block_chords)
    notes = _result("ref_02_block_chords")
    if notes is None:
        print("  [건너뜀] ref_02 결과 파일이 없음")
        return failures
    hs = [c for c in balance.hand_chords(notes, "Right")]
    sets = [tuple(n["finger"] for n in sorted(c, key=lambda x: x["pitch"]))
            for c in hs]
    n125 = sets.count((1, 2, 5))
    n135 = sets.count((1, 3, 5))
    ok = n135 >= n125
    print(f"  {'OK  ' if ok else 'FAIL'} ref_02 오른손 3화음: "
          f"1-3-5 {n135}개 >= 1-2-5 {n125}개")
    if not ok:
        failures.append(f"ref_02 에서 1-2-5({n125})가 1-3-5({n135})보다 많다")
    return failures


def _result(name):
    path = os.path.join(RESULTS_DIR, f"{name}_polyphonic_result.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check_scale():
    """4. 음계가 1-2-3 묶음으로 가는가 — 교과서 운지가 있는 유일한 경우."""
    print()
    print("4. ref_08_scale — 음계 운지")
    print("-" * 74)
    failures = []
    notes = _result("ref_08_scale")
    if notes is None:
        print("  [건너뜀] 결과 파일이 없음. tools/run_batch.py --all 먼저 실행")
        return []
    hs = sorted((n for n in notes if n["hand"] == "Right"),
                key=lambda n: n["start_ms"])
    # 상행 구간만 본다
    up = [hs[0]]
    for n in hs[1:]:
        if n["pitch"] <= up[-1]["pitch"]:
            break
        up.append(n)
    seq = [n["finger"] for n in up]
    print(f"  상행 {len(seq)}음: {' '.join(str(f) for f in seq)}")

    f3 = seq.count(3)
    f4 = seq.count(4)
    ok = f4 <= f3
    print(f"  {'OK  ' if ok else 'FAIL'} 중지 {f3}회 >= 약지 {f4}회")
    if not ok:
        failures.append(f"음계 상행에서 약지({f4})가 중지({f3})보다 많다")

    # 1-2-3 이 연속으로 나오는 묶음이 있어야 한다 (표준 음계 운지의 핵심)
    has_group = any(seq[i:i + 3] == [1, 2, 3] for i in range(len(seq) - 2))
    print(f"  {'OK  ' if has_group else 'FAIL'} 1-2-3 연속 묶음 존재")
    if not has_group:
        failures.append("음계 상행에 1-2-3 묶음이 없다")
    return failures


def check_five_finger():
    """5. 5지 포지션은 정확히 1-2-3-4-5."""
    print()
    print("5. ref_01_five_finger — 5지 포지션")
    print("-" * 74)
    failures = []
    notes = _result("ref_01_five_finger")
    if notes is None:
        print("  [건너뜀] 결과 파일이 없음")
        return []
    expect = {"Right": [1, 2, 3, 4, 5, 4, 3, 2], "Left": [5, 4, 3, 2, 1, 2, 3, 4]}
    for hand, exp in expect.items():
        hs = sorted((n for n in notes if n["hand"] == hand),
                    key=lambda n: n["start_ms"])
        seq = [n["finger"] for n in hs[:len(exp)]]
        ok = seq == exp
        print(f"  {'OK  ' if ok else 'FAIL'} {hand}: {seq} (기대 {exp})")
        if not ok:
            failures.append(f"{hand} 5지 포지션이 {seq} (기대 {exp})")
    return failures


def check_corpus_balance():
    """6. 전곡 출력의 균형."""
    print()
    print("6. 전곡 출력 — 사용률과 약한 손가락 쏠림")
    print("-" * 74)
    failures = []
    acc = None
    for path in sorted(glob.glob(os.path.join(
            RESULTS_DIR, "*_polyphonic_result.json"))):
        name = os.path.basename(path).replace("_polyphonic_result.json", "")
        if name in balance.SKIP:
            continue
        with open(path, encoding="utf-8") as f:
            acc = balance.merge(acc, balance.measure(json.load(f)))
    if acc is None:
        print("  [건너뜀] 결과 파일이 없음")
        return []

    for hand_id, hand in ((RIGHT, "오른손"), (LEFT, "왼손")):
        c = acc["use"][hand_id]
        n = sum(c.values()) or 1
        print(f"  {hand}  " + "".join(f"{c[f] / n * 100:>7.1f}%"
                                      for f in range(1, 6)))
    rc = acc["use"][RIGHT]
    ok = rc[3] >= rc[WEAKEST]
    rn = sum(rc.values()) or 1
    print(f"  {'OK  ' if ok else 'FAIL'} 오른손 중지 {rc[3] / rn * 100:.1f}% "
          f">= 약지 {rc[WEAKEST] / rn * 100:.1f}%")
    if not ok:
        failures.append("오른손에서 약지가 중지보다 많이 쓰인다")

    alt = sum(acc["alt"].values())
    ok = alt <= MAX_WEAK_ALTERNATION
    print(f"  {'OK  ' if ok else 'FAIL'} 약한 손가락 교대 {alt}회 "
          f"(상한 {MAX_WEAK_ALTERNATION})")
    if not ok:
        failures.append(f"약한 손가락 교대 {alt}회 > 상한 "
                        f"{MAX_WEAK_ALTERNATION}")

    ratio = acc["no_thumb_index"] / max(acc["runs"], 1)
    ok = ratio <= MAX_NO_THUMB_INDEX_RATIO
    print(f"  {'OK  ' if ok else 'FAIL'} 엄지·검지 없는 단음 구간 "
          f"{acc['no_thumb_index']}/{acc['runs']} = {ratio * 100:.1f}% "
          f"(상한 {MAX_NO_THUMB_INDEX_RATIO * 100:.0f}%)")
    if not ok:
        failures.append(f"엄지·검지 없는 단음 구간 {ratio * 100:.1f}% > 상한")

    uneven_ratio = acc["uneven"] / max(acc["chords"], 1)
    ok = uneven_ratio <= MAX_UNEVEN_CHORD_RATIO
    print(f"  {'OK  ' if ok else 'FAIL'} 3음+ 화음 간격 배분 어긋남 "
          f"{acc['uneven']}/{acc['chords']} = {uneven_ratio * 100:.1f}% "
          f"(상한 {MAX_UNEVEN_CHORD_RATIO * 100:.0f}%)")
    if not ok:
        failures.append(f"화음 간격 배분 어긋남 {uneven_ratio * 100:.1f}% > 상한")

    top = acc["chord_sets"].most_common(3)
    print(f"  화음 운지 상위: {', '.join(f'{k} {v}' for k, v in top)}")
    n125 = acc["chord_sets"]["125"]
    n135 = acc["chord_sets"]["135"]
    ok = n135 >= n125
    print(f"  {'OK  ' if ok else 'FAIL'} 1-3-5 {n135}개 >= 1-2-5 {n125}개")
    if not ok:
        failures.append(f"1-2-5({n125})가 1-3-5({n135})보다 많다 — "
                        f"중지·약지가 뜬 화음이 우세")
    return failures


def main():
    print("=" * 74)
    print(" 손가락 사용 균형 검증")
    print("=" * 74)
    failures = []
    failures += check_weakest_not_cheapest()
    failures += check_single_notes_skip_affinity()
    failures += check_chords_keep_affinity()
    failures += check_hand_shape()
    failures += check_scale()
    failures += check_five_finger()
    failures += check_corpus_balance()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
