"""자기 비일관성 측정 — 같은 음형이 반복될 때 같은 운지가 나오는가.

## 무엇을 재는가

침묵으로 양쪽이 끊긴 피겨는 앞뒤와 운지를 이어야 할 제약이 없다. 그런 피겨가
**똑같은 음높이로 다시 나왔다면 똑같은 운지가 나와야 한다.** 어느 운지가 정답인지
와 무관하게, 같은 입력에 다른 출력이 나오는 것 자체가 결함이다.

이 지표의 값은 **정답 운지가 없어도 결함을 단정할 수 있다**는 데 있다. 다른 B군
지표는 전부 "좋음/나쁨의 절대 기준이 없다"는 한계를 공유하고, 일치율(C군)은 정답
주석을 입수해야 한다. B14 는 둘 다 필요하지 않다.

계기: 기준 코퍼스 `ref_06_position_shift` 에서 쉼표로 완전히 분리된 같은 6음 피겨가
회차마다 다른 운지를 받는 것이 관측되었다. 그 결함이 **실곡에서 얼마나 큰지**를
재는 것이 이 도구의 목적이다.
상세는 01_Design/23_Fingering_Match_Rate.md §6.3.1.

## 임계값 의존성

피겨 경계를 가르는 침묵 길이 `gap_ms` 선택에 의존한다.

  · 너무 작으면 — 실제로는 이어 쳐야 하는 악구를 끊어 가짜 비일관을 만든다
  · 너무 크면 — 반복 피겨 자체가 거의 잡히지 않아 지표가 비어 버린다

따라서 **단일 임계값의 수치만 보고하면 안 된다.** `--sweep` 으로 민감도를 함께
본다. 임계값을 바꿔도 결론이 같으면 그 결론은 임계값 선택의 산물이 아니다.

## 실행

    python tools/measure_consistency.py              # 전곡 요약 (기본 임계값)
    python tools/measure_consistency.py --sweep      # 임계값 민감도
    python tools/measure_consistency.py --examples   # 갈린 음형 예시
    python tools/measure_consistency.py --min-events 2   # 피겨 최소 타건 수

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import glob
import os
import sys
import unicodedata

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
sys.path.insert(0, BASE_DIR)

import metrics as M  # noqa: E402

#: 민감도 스윕에서 볼 임계값 (ms)
SWEEP_GAPS = (50.0, 100.0, 150.0, 200.0, 300.0, 500.0)

#: 합성 소품은 통계에 의미가 없다 (test_thumb_cross.py 와 동일 기준)
SKIP = {"test", "v2_test", "complex_test"}


def _w(text):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in str(text))


def _pad(text, width):
    return str(text) + " " * max(0, width - _w(text))


def result_files():
    out = []
    for path in sorted(glob.glob(os.path.join(
            RESULTS_DIR, "*_polyphonic_result.json"))):
        name = os.path.basename(path).replace("_polyphonic_result.json", "")
        if name in SKIP:
            continue
        out.append((name, path))
    return out


def measure(path, gap_ms, min_events):
    notes = M.load_notes(path)
    if not notes:
        return None
    chords = M.group_chords(notes)
    rf = M.repeated_figures(chords, gap_ms=gap_ms, min_events=min_events)
    rf["total_notes"] = len(notes)
    return rf


def report(rows, gap_ms, min_events):
    """곡별 표 + 합계."""
    print("=" * 94)
    print(f" 자기 비일관성 — 같은 음형의 운지가 갈리는가 "
          f"(경계 침묵 {gap_ms:g}ms · 최소 {min_events}타)")
    print("=" * 94)
    print(_pad("곡", 38) + _pad("피겨", 8) + _pad("반복음형", 10)
          + _pad("갈림", 8) + _pad("비율", 9) + _pad("음표", 14) + "최대")
    print("-" * 94)
    tf = tr = ti = tn = tall = 0
    worst = []
    for name, rf in rows:
        ratio = (f"{rf['inconsistent'] / rf['repeated'] * 100:.1f}%"
                 if rf["repeated"] else "—")
        print(_pad(name[:37], 38) + _pad(rf["figures"], 8)
              + _pad(rf["repeated"], 10) + _pad(rf["inconsistent"], 8)
              + _pad(ratio, 9)
              + _pad(f"{rf['notes']}/{rf['total_notes']}", 14)
              + str(rf["max_variants"] or "—"))
        tf += rf["figures"]; tr += rf["repeated"]
        ti += rf["inconsistent"]; tn += rf["notes"]
        tall += rf["total_notes"]
        if rf["repeated"]:
            worst.append((rf["inconsistent"] / rf["repeated"], name, rf))
    print("-" * 94)
    print(_pad("합계", 38) + _pad(tf, 8) + _pad(tr, 10) + _pad(ti, 8)
          + _pad(f"{ti / tr * 100:.1f}%" if tr else "—", 9)
          + _pad(f"{tn}/{tall}", 14))
    print("-" * 94)
    print(f" 반복 음형 {tr}개 중 {ti}개({ti / tr * 100:.1f}%)에서 운지가 갈림"
          if tr else " 반복 음형이 잡히지 않음")
    print(f" 영향 음표 {tn}개 / 전체 {tall}개 ({tn / tall * 100:.2f}%)"
          if tall else "")
    print()
    if worst:
        worst.sort(reverse=True)
        print(" 비율이 높은 곡")
        for ratio, name, rf in worst[:5]:
            if not rf["inconsistent"]:
                break
            print(f"   {ratio * 100:5.1f}%  {name}  "
                  f"({rf['inconsistent']}/{rf['repeated']} 음형, "
                  f"{rf['notes']}음)")
        print()
    return {"figures": tf, "repeated": tr, "inconsistent": ti,
            "notes": tn, "total": tall}


def sweep(files, min_events):
    """임계값 민감도. 결론이 임계값 선택의 산물인지 확인한다."""
    print("=" * 94)
    print(f" 임계값 민감도 (최소 {min_events}타)")
    print("=" * 94)
    print(_pad("경계 침묵", 12) + _pad("피겨", 9) + _pad("반복음형", 10)
          + _pad("갈림", 8) + _pad("비율", 9) + _pad("영향음표", 11) + "해석")
    print("-" * 94)
    for gap in SWEEP_GAPS:
        tf = tr = ti = tn = 0
        for _name, path in files:
            rf = measure(path, gap, min_events)
            if not rf:
                continue
            tf += rf["figures"]; tr += rf["repeated"]
            ti += rf["inconsistent"]; tn += rf["notes"]
        ratio = ti / tr * 100 if tr else 0.0
        note = ""
        if tr < 20:
            note = "반복 음형이 적어 신뢰 낮음"
        print(_pad(f"{gap:g}ms", 12) + _pad(tf, 9) + _pad(tr, 10)
              + _pad(ti, 8) + _pad(f"{ratio:.1f}%", 9) + _pad(tn, 11) + note)
    print("-" * 94)
    print(" 임계값을 바꿔도 비율이 비슷하면, 그 결론은 임계값 선택의 산물이 아니다.")
    print()


def show_examples(files, gap_ms, min_events, limit=12):
    print("=" * 94)
    print(f" 운지가 갈린 반복 음형 예시 (경계 침묵 {gap_ms:g}ms)")
    print("=" * 94)
    shown = 0
    for name, path in files:
        rf = measure(path, gap_ms, min_events)
        if not rf or not rf["examples"]:
            continue
        print(f" [{name}]")
        for ex in rf["examples"]:
            print(f"   · {ex}")
            shown += 1
        print()
        if shown >= limit:
            break
    if not shown:
        print(" 갈린 음형이 없음")
        print()


def main(argv):
    parser = argparse.ArgumentParser(
        description="자기 비일관성 측정 (B14)")
    parser.add_argument("--gap", type=float, default=M.FIGURE_BOUNDARY_GAP_MS,
                        help=f"피겨 경계 침묵 (ms, 기본 "
                             f"{M.FIGURE_BOUNDARY_GAP_MS:g})")
    parser.add_argument("--min-events", type=int, default=M.MIN_FIGURE_EVENTS,
                        help=f"피겨 최소 타건 수 (기본 {M.MIN_FIGURE_EVENTS})")
    parser.add_argument("--sweep", action="store_true", help="임계값 민감도")
    parser.add_argument("--examples", action="store_true", help="갈린 음형 예시")
    args = parser.parse_args(argv)

    files = result_files()
    if not files:
        print(f"결과 JSON 이 없음: {RESULTS_DIR}/*_polyphonic_result.json")
        return 2

    rows = []
    for name, path in files:
        try:
            rf = measure(path, args.gap, args.min_events)
        except Exception as exc:
            print(f"  {name}: 측정 실패 {type(exc).__name__}: {exc}")
            continue
        if rf:
            rows.append((name, rf))
    if not rows:
        print("측정에 성공한 곡이 없음")
        return 2

    report(rows, args.gap, args.min_events)
    if args.sweep:
        sweep(files, args.min_events)
    if args.examples:
        show_examples(files, args.gap, args.min_events)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
