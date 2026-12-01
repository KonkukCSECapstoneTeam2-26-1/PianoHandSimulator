"""엄지 교차 제약 검증 (`count_order_violations` · `MAX_THUMB_CROSS`).

## 무엇이 문제였나

순간 단위 순서 제약(C3)에서 **엄지를 판정에서 통째로 빼고 있었다.**

```python
others = [f for f in fingers if f != 1]   # 엄지 제외
```

엄지 넘기기(thumb-under) 중에 엄지가 다른 손가락보다 새끼 쪽 건반에 놓이는
것은 정상 주법이므로 면제가 필요했다. 그런데 그 면제가 **잡고 있는 자세**에까지
적용됐다. 1.1초 동안 소지보다 높은 건반을 누르고 있는 엄지는 지나가는 동작이
아니라 손을 뒤집은 정지 자세다.

실측(2026-12-01, 25곡 19,880음): 교차쌍 531개가 **전부** 엄지를 끼고 있었고
(엄지 무관 쌍 0개), 그중 440개가 실측 손의 기하 한계를 넘었다. 기준 코퍼스
`ref_12_wide_sustain` 162개 · `ref_04_pedal_arpeggio` 1개가 포함되므로
입력의 연주 가능성 문제가 아니라 엔진 정확도 문제였다.

설계: `01_Design/20_Thumb_Cross_Constraint.md`

## 이 테스트가 지키는 것

  1. 한계값이 실측 손(`hand_model`)에서 유도된다 — 손 치수를 바꾸면 따라 바뀐다
  2. 한계 **이내**의 엄지 교차는 통과한다 (정상 엄지 넘기기를 막지 않는다)
  3. 한계 **초과**는 걸린다 — 특히 소지는 어떤 양이든 걸린다
  4. 2~5번의 상호 순서 판정은 예전과 같다 (엄지 변경이 거기까지 번지지 않음)
  5. 왼손이 거울 대칭이다
  6. 최종 출력에 한계 초과 교차가 남아 있지 않다 (전곡 결과 JSON 검사)

실행: python tests/test_thumb_cross.py

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import glob
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import hand_model  # noqa: E402
import shared_constants  # noqa: E402

RIGHT, LEFT = 1, 0
RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
LIMIT = shared_constants.MAX_THUMB_CROSS

#: 합성 소품은 통계에 의미가 없다
SKIP_RESULTS = {"test", "v2_test", "complex_test"}


def v(items, hand_id=RIGHT):
    return engine.count_order_violations(items, hand_id)


def check_limits_are_derived():
    """1. 한계값이 실측 손에서 유도되는가."""
    print("1. 한계값의 출처 (실측 손 + IK 벌림 한계)")
    print("-" * 74)
    failures = []
    for f in (2, 3, 4, 5):
        cm = hand_model.max_thumb_cross_cm(f)
        semis = hand_model.max_thumb_cross_semitones(
            f, shared_constants.OCTAVE_WIDTH_MM)
        expect = max(0, int(semis))
        got = LIMIT[f]
        ok = got == expect
        print(f"  {'OK  ' if ok else 'FAIL'} 1-{f}: {cm:6.2f} cm = "
              f"{semis:5.2f} 반음 -> 한계 {got} 반음")
        if not ok:
            failures.append(f"1-{f} 한계 {got} != 기하 유도값 {expect}")
    # 뿌리 위치와 손가락 길이 때문에 엄지에서 멀어질수록 교차 여지가 줄어든다.
    order = [LIMIT[f] for f in (2, 3, 4, 5)]
    if order != sorted(order, reverse=True):
        failures.append(f"한계가 2->5 로 단조 감소하지 않음: {order}")
    else:
        print(f"  OK   2번에서 5번으로 단조 감소 {order}")
    if LIMIT[5] != 0:
        failures.append(f"소지 한계가 0 이 아님 ({LIMIT[5]}) — 엄지는 소지를 "
                        f"지나칠 수 없다")
    return failures


def check_within_limit_passes():
    """2. 한계 이내의 엄지 교차는 통과한다."""
    print()
    print("2. 한계 이내의 엄지 교차 — 정상 엄지 넘기기")
    print("-" * 74)
    failures = []
    cases = []
    for f in (2, 3, 4):
        lim = LIMIT[f]
        if lim <= 0:
            continue
        # 엄지가 그 손가락보다 정확히 한계만큼 높은 건반 (오른손)
        cases.append((f"엄지가 {f}번을 {lim}반음 지나침 (한계값)",
                      [(60, f), (60 + lim, 1)], 0))
        if lim > 1:
            cases.append((f"엄지가 {f}번을 1반음 지나침", [(60, f), (61, 1)], 0))
    # 정상 배치 (교차 없음)
    cases.append(("정상 1-2-3", [(60, 1), (62, 2), (64, 3)], 0))
    cases.append(("엄지가 가장 낮음 1-5", [(60, 1), (72, 5)], 0))
    # 음계의 엄지 넘기기: 3번이 E 를 잡은 채 엄지가 F 를 누르는 순간
    cases.append(("음계 thumb-under (3번 E 유지, 엄지 F)", [(64, 3), (65, 1)], 0))
    for label, items, expect in cases:
        got = v(items)
        ok = got == expect
        print(f"  {'OK  ' if ok else 'FAIL'} {label:<44} 위반 {got}")
        if not ok:
            failures.append(f"{label}: 기대 {expect} vs 실제 {got}")
    return failures


def check_over_limit_caught():
    """3. 한계 초과는 걸린다."""
    print()
    print("3. 한계 초과 — 손을 뒤집어야 하는 자세")
    print("-" * 74)
    failures = []
    cases = []
    for f in (2, 3, 4, 5):
        over = LIMIT[f] + 1
        cases.append((f"엄지가 {f}번을 {over}반음 지나침 (한계 {LIMIT[f]})",
                      [(60, f), (60 + over, 1)]))
    # 곽경민 보고 사례 (deb_clai @125.3s): 엄지 90 을 1.1초 잡은 채 소지 85
    cases.append(("실사례: 엄지 p90 + 소지 p85 (오른손)", [(85, 5), (90, 1)]))
    cases.append(("실사례: 엄지 p90 + 약지 p78 (오른손)", [(78, 4), (90, 1)]))
    for label, items in cases:
        got = v(items)
        ok = got > 0
        print(f"  {'OK  ' if ok else 'FAIL'} {label:<52} 위반 {got}")
        if not ok:
            failures.append(f"{label}: 걸리지 않았다")
    return failures


def check_other_fingers_unchanged():
    """4. 2~5번의 상호 순서 판정은 예전과 같다."""
    print()
    print("4. 2~5번 상호 순서 — 엄지 변경이 번지지 않았는지")
    print("-" * 74)
    failures = []
    cases = [
        ("오른손 2-3-4 정상", [(60, 2), (62, 3), (64, 4)], RIGHT, 0),
        ("오른손 3-2 역전", [(60, 3), (62, 2)], RIGHT, 1),
        ("오른손 5-4-3 역전", [(60, 5), (62, 4), (64, 3)], RIGHT, 2),
        ("왼손 4-3-2 정상", [(60, 4), (62, 3), (64, 2)], LEFT, 0),
        ("왼손 2-3 역전", [(60, 2), (62, 3)], LEFT, 1),
    ]
    for label, items, hand, expect in cases:
        got = v(items, hand)
        ok = got == expect
        print(f"  {'OK  ' if ok else 'FAIL'} {label:<44} 위반 {got} (기대 {expect})")
        if not ok:
            failures.append(f"{label}: 기대 {expect} vs 실제 {got}")
    return failures


def check_mirror():
    """5. 왼손이 거울 대칭인가."""
    print()
    print("5. 왼손 거울 대칭")
    print("-" * 74)
    failures = []
    for f in (2, 3, 4, 5):
        over = LIMIT[f] + 1
        ok_amount = LIMIT[f]
        # 왼손은 엄지가 **낮은** 쪽으로 지나친다
        r_over = v([(60, f), (60 + over, 1)], RIGHT)
        l_over = v([(60 - over, 1), (60, f)], LEFT)
        r_ok = v([(60, f), (60 + ok_amount, 1)], RIGHT)
        l_ok = v([(60 - ok_amount, 1), (60, f)], LEFT)
        same = (r_over == l_over) and (r_ok == l_ok)
        print(f"  {'OK  ' if same else 'FAIL'} 1-{f}: 초과 R{r_over}/L{l_over} · "
              f"한계내 R{r_ok}/L{l_ok}")
        if not same:
            failures.append(f"1-{f} 좌우 비대칭")
    return failures


def check_outputs_clean():
    """6. 최종 출력에 한계 초과 교차가 남아 있지 않은가.

    결과 JSON 을 **점유 구간이 겹치는 모든 쌍**에 대해 직접 검사한다.
    화음 단위가 아니라 시간 구간 겹침 기준이어야 한다 — 서로 다른 화음에
    속한 두 음이 동시에 눌려 있는 경우가 바로 이 결함이 숨어 있던 곳이다.
    """
    print()
    print("6. 전곡 결과 JSON — 점유가 겹치는 모든 쌍")
    print("-" * 74)
    failures = []
    paths = sorted(glob.glob(os.path.join(RESULTS_DIR,
                                          "*_polyphonic_result.json")))
    if not paths:
        print("  [건너뜀] 결과 파일이 없음. 먼저 tools/run_batch.py --all 실행")
        return []
    total_bad = total_ok = 0
    for path in paths:
        name = os.path.basename(path).replace("_polyphonic_result.json", "")
        if name in SKIP_RESULTS:
            continue
        with open(path, encoding="utf-8") as f:
            notes = json.load(f)
        bad = ok = 0
        example = None
        for hand, hand_id in (("Left", LEFT), ("Right", RIGHT)):
            hs = sorted((n for n in notes if n["hand"] == hand),
                        key=lambda n: n["start_ms"])
            for i, a in enumerate(hs):
                a_end = a["start_ms"] + a["key_hold_ms"]
                for b in hs[i + 1:]:
                    if b["start_ms"] >= a_end - 1e-6:
                        break   # start_ms 정렬이므로 이후도 겹치지 않는다
                    if a["finger"] == b["finger"]:
                        continue
                    items = [(a["pitch"], a["finger"]), (b["pitch"], b["finger"])]
                    if engine.count_thumb_cross_violations(items, hand_id):
                        bad += 1
                        if example is None:
                            example = (f"{hand} @{a['start_ms'] / 1000:.2f}s "
                                       f"f{a['finger']}(p{a['pitch']}) + "
                                       f"f{b['finger']}(p{b['pitch']})")
                    elif 1 in (a["finger"], b["finger"]):
                        cross = ((a["pitch"] - b["pitch"]) if a["finger"] == 1
                                 else (b["pitch"] - a["pitch"]))
                        if hand_id == LEFT:
                            cross = -cross
                        if cross > 0:
                            ok += 1
        total_bad += bad
        total_ok += ok
        mark = "OK  " if bad == 0 else "FAIL"
        print(f"  {mark} {name:<40} 초과 {bad:>4} · 한계내 {ok:>4}")
        if bad:
            failures.append(f"{name}: 한계 초과 교차 {bad}쌍 (예: {example})")
    print(f"       {'합계':<40} 초과 {total_bad:>4} · 한계내 {total_ok:>4}")
    return failures


def main():
    print("=" * 74)
    print(" 엄지 교차 제약 검증")
    print("=" * 74)
    print(f"MAX_THUMB_CROSS = {LIMIT}  (반음)")
    print()
    failures = []
    failures += check_limits_are_derived()
    failures += check_within_limit_passes()
    failures += check_over_limit_caught()
    failures += check_other_fingers_unchanged()
    failures += check_mirror()
    failures += check_outputs_clean()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
