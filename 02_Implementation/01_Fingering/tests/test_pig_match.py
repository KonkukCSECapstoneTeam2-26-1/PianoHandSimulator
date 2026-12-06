"""운지 일치율 지표 검증 (`tools/pig_match.py`).

## 무엇을 재는 지표인가

`tools/metrics.py` 의 지표는 전부 자기 일관성 검사다 — "엔진이 스스로 정한
제약을 지켰는가". "사람이 실제로 치는 운지와 같은가" 는 정답 운지가 있어야
재므로 지금까지 측정할 수 없었다.

Nakamura, Saito, Yoshii (Information Sciences 517, 2020) 의 PIG 데이터셋은
한 곡에 여러 피아니스트의 운지를 담고 있어 정답이 여럿이다. 그래서 일치율도
Mgen(정답들과의 평균) / Mhigh(가장 가까운 정답) / Msoft(어느 하나라도 일치)
셋으로 나뉜다. 논문이 보고한 사람끼리의 상호 일치율은 71.6 / 77.5 / 90.8 이다.

## 이 테스트가 지키는 것

  1. PIG 형식 파서 — 음높이 표기, 손가락 부호, 교체 표기, 주석/구분자, 오류 처리
  2. **합성 MIDI 경로가 실제 MIDI 와 같은 운지를 낸다** (측정의 타당성 근거).
     주석에서 MIDI 를 합성해 엔진에 넣으므로, 이 경로가 실제 입력과 다른 운지를
     내면 일치율이 측정 오차를 재게 된다.
  3. Mgen/Mhigh/Msoft 가 정의대로 계산된다 (손으로 검산 가능한 사례)
  4. 주석자 상호 일치율(사람 상한)이 leave-one-out 으로 계산된다
  5. 저장소 기준 운지가 기준 코퍼스 MIDI 와 **같은 음표 구성**이다
     (두 생성기가 따로 수정되어 어긋나는 것을 막는다)
  6. 전체 측정이 회귀 하한을 지킨다

실행: python tests/test_pig_match.py

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, os.path.join(FINGERING_DIR, "tools"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402
import pig_match as pm  # noqa: E402
import make_fingering_ref as mkref  # noqa: E402
import make_reference_corpus as mkcorpus  # noqa: E402

REF_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_ref")
CORPUS_DIR = os.path.join(FINGERING_DIR, "assets", "midi", "reference")

#: 저장소 기준 운지(교재 표준, 5곡 290음)에 대한 회귀 하한.
#: 2026-12-02 실측 micro Mgen = 66.9%. 엔진이 개선되면 이 값을 올릴 것.
#: 이 하한은 "교재 운지에서 더 멀어지지 않았는가" 만 본다. 피아니스트 데이터가
#: 아니므로 이 수치 자체를 엔진 품질로 인용하면 안 된다.
MIN_REF_MGEN = 0.60

#: 손 배정은 트랙 이름 힌트가 있으므로 전부 맞아야 한다.
MIN_HAND_AGREEMENT = 1.0


def ok(label, passed, detail=""):
    mark = "PASS" if passed else "FAIL"
    print(f"  {mark} {label}" + (f" — {detail}" if detail else ""))
    return [] if passed else [f"{label}: {detail or '실패'}"]


# ─────────────────────────────────────────────────────────────
# 1. PIG 형식 파서
# ─────────────────────────────────────────────────────────────
def check_parser():
    print("\n[1] PIG 형식 파서")
    f = []

    # 음높이 표기 — C4 = 60 (중앙 다)
    cases = [("C4", 60), ("A0", 21), ("C8", 108), ("F#3", 54),
             ("Gb3", 54), ("Bbb2", 45), ("B#3", 60), ("c4", 60)]
    bad = [(t, pm.spelled_to_midi(t), e) for t, e in cases
           if pm.spelled_to_midi(t) != e]
    f += ok("음높이 표기 환산", not bad, str(bad))

    for junk in ("H4", "C", "4C", "", "C#"):
        try:
            pm.spelled_to_midi(junk)
            f += ok(f"잘못된 음높이 거부 {junk!r}", False, "예외가 안 났음")
        except ValueError:
            pass
    f += ok("잘못된 음높이 표기는 ValueError", True)

    # 손가락 열 — 부호와 교체 표기
    f += ok("단일 손가락", pm.parse_finger("3") == (3, [3]))
    f += ok("왼손 음수 표기", pm.parse_finger("-5") == (-5, [-5]))
    f += ok("교체 표기는 첫 손가락이 타건 손가락",
            pm.parse_finger("3_1") == (3, [3, 1]))
    f += ok("왼손 교체 표기", pm.parse_finger("-5_-1") == (-5, [-5, -1]))
    for junk in ("0", "6", "-7", "x", ""):
        try:
            pm.parse_finger(junk)
            f += ok(f"잘못된 손가락 거부 {junk!r}", False, "예외가 안 났음")
        except ValueError:
            pass
    f += ok("범위 밖 손가락은 ValueError", True)

    # 파일 단위 — 주석줄, 탭 구분, 열 부족
    work = tempfile.mkdtemp(prefix="pig_parse_")
    try:
        path = os.path.join(work, "demo-1_fingering.txt")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("//Version: PianoFingering_v170101\n")
            fh.write("\n")
            fh.write("0 0.000000 0.150000 A5 64 64 0 5\n")
            fh.write("1\t0.000000\t1.200000\tA3\t64\t64\t1\t-5\n")
            fh.write("2 0.500000 0.500000 C4 64 64 0 1_2\n")
        ann = pm.parse_pig(path)
        f += ok("주석줄·빈줄 무시", len(ann) == 3, f"{len(ann)}음")
        f += ok("탭 구분자 처리",
                (0, 1200, 57, 0, -5) in ann.notes, str(ann.notes))
        f += ok("파일명에서 곡·주석자 추출",
                (ann.piece, ann.annotator) == ("demo", 1),
                f"{ann.piece} / {ann.annotator}")
        f += ok("교체 표기 집계", ann.substitutions == 1,
                f"{ann.substitutions}건")
        # offset == onset 인 음표는 최소 지속으로 보정
        zero = [n for n in ann.notes if n[2] == 60][0]
        f += ok("길이 0 음표 보정", zero[1] > zero[0], str(zero))

        short = os.path.join(work, "short-1_fingering.txt")
        with open(short, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("0 0.0 0.1 C4 64 64 0\n")
        try:
            pm.parse_pig(short)
            f += ok("열 부족 거부", False, "예외가 안 났음")
        except ValueError:
            f += ok("열 부족은 ValueError", True)

        # channel 과 손가락 부호가 어긋난 경우: channel 을 따르고 집계
        odd = os.path.join(work, "odd-1_fingering.txt")
        with open(odd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("0 0.0 0.1 C4 64 64 0 -3\n")   # channel=오른손, 부호=왼손
        ann2 = pm.parse_pig(odd)
        f += ok("channel/부호 불일치는 channel 을 따르고 집계",
                ann2.notes[0][3] == 1 and ann2.notes[0][4] == 3
                and ann2.hand_mismatch == 1, str(ann2.notes[0]))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


# ─────────────────────────────────────────────────────────────
# 2. 합성 MIDI 경로의 타당성
# ─────────────────────────────────────────────────────────────
def _engine_fingers_from_midi(midi_path, work_dir):
    """실제 MIDI 로 엔진을 돌려 (hand, pitch) 별 운지열을 반환.

    실제 기준 MIDI 는 TPB 480 / 120BPM 이라 온셋이 정수 ms 로 떨어지지 않는다.
    따라서 온셋으로 직접 맞추지 않고, 같은 (손, 건반) 에 온 운지의 **순서열**을
    비교한다. 운지가 같으면 두 열이 같다.
    """
    with contextlib.redirect_stdout(io.StringIO()):
        out = engine.analyze_polyphonic(midi_path, output_dir=work_dir)
    with open(out, "r", encoding="utf-8") as fh:
        rows = json.load(fh)
    seq = {}
    for row in sorted(rows, key=lambda r: r["start_ms"]):
        seq.setdefault((row["hand"], row["pitch"]), []).append(row["finger"])
    return seq, len(rows)


def check_synthesis_matches_real_midi():
    """합성 MIDI 로 돌린 운지가 실제 기준 MIDI 로 돌린 운지와 같아야 한다.

    이것이 측정의 타당성 근거다. 주석에서 MIDI 를 합성해 엔진에 넣기 때문에,
    합성 경로가 실제 입력과 다른 운지를 내면 일치율은 엔진 품질이 아니라
    합성 오차를 재게 된다.
    """
    print("\n[2] 합성 MIDI 경로가 실제 MIDI 와 같은 운지를 내는가")
    f = []
    work = tempfile.mkdtemp(prefix="pig_synth_")
    try:
        total_notes = total_diff = 0
        for path in sorted(_ref_files()):
            ann = pm.parse_pig(path)
            midi = os.path.join(CORPUS_DIR, ann.piece + ".mid")
            if not os.path.isfile(midi):
                f += ok(f"{ann.piece} 기준 MIDI 존재", False, midi)
                continue
            real, n = _engine_fingers_from_midi(midi, os.path.join(work, "real"))
            est, _stats = pm.run_engine(ann, work)
            synth = {}
            for onset, _off, pitch, hand, _finger in ann.notes:
                signed = est.get((onset, pitch))
                synth.setdefault(
                    ("Right" if hand == 1 else "Left", pitch), []
                ).append(abs(signed) if signed else 0)
            diff = sum(1 for k in set(real) | set(synth)
                       if real.get(k) != synth.get(k))
            total_notes += n
            total_diff += diff
            f += ok(f"{ann.piece}", diff == 0,
                    f"{n}음 중 (손,건반)별 운지열 불일치 {diff}건")
        f += ok("합계", total_diff == 0,
                f"{total_notes}음 · 불일치 {total_diff}건")

        # 합성 MIDI 가 온셋을 정수 ms 로 보존하는가
        ann = pm.parse_pig(os.path.join(
            REF_DIR, "ref_08_scale-1_fingering.txt"))
        est, _ = pm.run_engine(ann, work)
        missing = [(o, p) for o, _off, p, _h, _fi in ann.notes
                   if (o, p) not in est]
        f += ok("온셋이 정수 ms 로 보존됨 (모든 주석 음표가 대응)",
                not missing, f"대응 실패 {len(missing)}건 {missing[:3]}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


# ─────────────────────────────────────────────────────────────
# 3. 일치율 계산
# ─────────────────────────────────────────────────────────────
def check_match_rates():
    print("\n[3] Mgen / Mhigh / Msoft 계산")
    f = []

    # 정답 2개. 추정은 첫 정답과 완전 일치, 두 번째와는 2/3 일치.
    #   per_truth = [1.0, 2/3]  →  Mgen = 5/6, Mhigh = 1.0
    #   Msoft: 세 음 모두 어느 한 정답과는 일치하므로 1.0
    r = pm.match_rates([1, 2, 3], [[1, 2, 3], [1, 2, 4]])
    f += ok("Mgen = 정답별 일치율의 평균",
            abs(r["Mgen"] - 5 / 6) < 1e-9, f"{r['Mgen']:.4f}")
    f += ok("Mhigh = 가장 가까운 정답",
            abs(r["Mhigh"] - 1.0) < 1e-9, f"{r['Mhigh']:.4f}")
    f += ok("Msoft = 어느 정답 하나라도 일치",
            abs(r["Msoft"] - 1.0) < 1e-9, f"{r['Msoft']:.4f}")
    f += ok("Mgen <= Mhigh <= Msoft",
            r["Mgen"] <= r["Mhigh"] + 1e-12 <= r["Msoft"] + 1e-12)

    # 정답이 하나면 세 지표가 같다
    r1 = pm.match_rates([1, 2, 5], [[1, 2, 3]])
    f += ok("정답 1개면 Mgen=Mhigh=Msoft",
            r1["Mgen"] == r1["Mhigh"] == r1["Msoft"] == 2 / 3,
            f"{r1['Mgen']:.4f}")

    # 미배정(None)은 불일치. 분모는 줄지 않는다.
    r2 = pm.match_rates([1, None, 3], [[1, 2, 3]])
    f += ok("미배정은 불일치로 세고 분모는 유지",
            abs(r2["Mgen"] - 2 / 3) < 1e-9 and r2["n"] == 3,
            f"{r2['Mgen']:.4f} / n={r2['n']}")

    # 손만 다르면 불일치 (부호 비교)
    r3 = pm.match_rates([3], [[-3]])
    f += ok("손이 다르면 손가락이 같아도 불일치", r3["Mgen"] == 0.0)

    # 손 배정 / 손가락만 분리한 보조 수치
    f += ok("손 배정 일치율은 부호만 본다",
            pm.hand_agreement([3, -2], [[1, -5]]) == 1.0)
    rate, total = pm.finger_only_rate([3, -2, 1], [[3, -5, -1]])
    f += ok("손가락 일치율은 손이 맞은 음표만 분모에 넣는다",
            (rate, total) == (0.5, 2), f"{rate} / {total}쌍")

    # 경계
    f += ok("빈 입력 방어", pm.match_rates([], [])["n"] == 0)
    f += ok("정답 없음 방어", pm.match_rates([1], [])["Mgen"] == 0.0)
    return f


# ─────────────────────────────────────────────────────────────
# 4. 사람 상한 (주석자 상호 일치율)
# ─────────────────────────────────────────────────────────────
def check_human_ceiling():
    print("\n[4] 주석자 상호 일치율 (leave-one-out)")
    f = []
    f += ok("주석자 1명이면 계산되지 않음",
            pm.human_ceiling([[1, 2, 3]]) is None)

    # 주석자 2명. 서로 1/3 만 다르다 → 양방향 모두 2/3.
    c = pm.human_ceiling([[1, 2, 3], [1, 2, 4]])
    f += ok("2명이면 양방향 평균",
            abs(c["Mgen"] - 2 / 3) < 1e-9, f"{c['Mgen']:.4f}")
    f += ok("2명이면 Mgen = Mhigh = Msoft (정답이 하나씩)",
            abs(c["Mgen"] - c["Mhigh"]) < 1e-9
            and abs(c["Mgen"] - c["Msoft"]) < 1e-9)

    # 완전히 같은 주석자들이면 상한 100%
    same = pm.human_ceiling([[1, 2, 3]] * 3)
    f += ok("동일 주석이면 상한 100%", abs(same["Mgen"] - 1.0) < 1e-9)

    # 어떤 음에서 추정이 정답 일부와만 일치해야 Msoft > Mgen 이 된다.
    # [1,1,1] 을 추정으로 보면 셋째 음이 정답 {1, 2} 중 1 과는 맞는다.
    # (정답 셋이 모두 서로 다르면 Mgen = Msoft 가 되어 구분되지 않는다)
    c3 = pm.human_ceiling([[1, 1, 1], [1, 1, 1], [1, 1, 2]])
    f += ok("3명이면 Mgen < Msoft", c3["Mgen"] < c3["Msoft"],
            f"Mgen {c3['Mgen']:.3f} / Msoft {c3['Msoft']:.3f}")
    return f


# ─────────────────────────────────────────────────────────────
# 5. 기준 운지와 기준 코퍼스의 음표 구성 일치
# ─────────────────────────────────────────────────────────────
def _ref_files():
    import glob
    return glob.glob(os.path.join(REF_DIR, "*_fingering.txt"))


def _corpus_notes():
    """기준 코퍼스 생성기에서 (곡 -> {(hand, pitch, onset_ms): 개수}) 를 뽑는다."""
    out = {}
    for factory in (mkcorpus.piece_five_finger, mkcorpus.piece_block_chords,
                    mkcorpus.piece_alberti, mkcorpus.piece_position_shift,
                    mkcorpus.piece_scale):
        p = factory()
        from collections import Counter
        bag = Counter()
        # 코퍼스는 tick 단위(TPB 480 / 500000us per beat) → ms = tick * 500/480
        for hand, notes in ((1, p.right), (0, p.left)):
            for start, _dur, pitch, _vel in notes:
                bag[(hand, pitch,
                     int(round(start * mkcorpus.TEMPO / 1000
                               / mkcorpus.TPB)))] += 1
        out[p.name] = bag
    return out


def check_ref_matches_corpus():
    """기준 운지 주석의 음표 구성이 기준 코퍼스 MIDI 와 같아야 한다.

    두 생성기(`make_reference_corpus.py` / `make_fingering_ref.py`)가 따로
    수정되어 어긋나면, 주석이 존재하지 않는 음표를 가리키거나 일부 음표에
    정답이 없는 상태로 지표가 계산된다.
    """
    print("\n[5] 기준 운지 ↔ 기준 코퍼스 음표 구성")
    f = []
    corpus = _corpus_notes()
    files = {os.path.basename(p): p for p in _ref_files()}
    # 주석 파일이 조용히 사라지는 것을 막는 가드다 — 품질 지표가 아니다.
    # 5 -> 7: 2026-12-06 에 ref_13_double_thirds(좁은 화음의 건너뛴 쌍
    # 정답)·ref_14_arpeggio_octave(넓은 음형에서 소지가 바깥)를 추가했다.
    # 좁은 화음 결함을 기준 코퍼스에서 측정할 칸이 없어 스윕이 개선을
    # 보상하지 못했다 (지표 과제 16·23).
    f += ok("주석 파일 7개 존재", len(files) == 7, f"{len(files)}개")

    from collections import Counter
    for name, bag in sorted(corpus.items()):
        path = os.path.join(REF_DIR, f"{name}-1_fingering.txt")
        if not os.path.isfile(path):
            f += ok(f"{name} 주석 존재", False, path)
            continue
        ann = pm.parse_pig(path)
        ann_bag = Counter((h, p, o) for o, _off, p, h, _fi in ann.notes)
        missing = bag - ann_bag
        extra = ann_bag - bag
        f += ok(f"{name}", not missing and not extra,
                f"코퍼스에만 {sum(missing.values())}개 / "
                f"주석에만 {sum(extra.values())}개"
                + (f" 예: {list(missing)[:2] or list(extra)[:2]}"
                   if (missing or extra) else ""))

    # 운지 번호는 모두 1~5 범위이고, 같은 순간 한 손에 같은 손가락이 없어야 한다
    for path in sorted(_ref_files()):
        ann = pm.parse_pig(path)
        rng = all(1 <= abs(n[4]) <= 5 for n in ann.notes)
        held = {}
        clash = []
        for onset, _off, _p, hand, finger in ann.notes:
            key = (onset, hand, abs(finger))
            if key in held:
                clash.append(key)
            held[key] = True
        f += ok(f"{ann.piece} 주석 자체 정합성", rng and not clash,
                f"범위 {rng} / 동시 중복 {clash[:2]}")
    return f


# ─────────────────────────────────────────────────────────────
# 6. 전체 측정 회귀
# ─────────────────────────────────────────────────────────────
def check_overall():
    print("\n[6] 전체 측정 회귀")
    f = []
    groups, errors = pm.group_by_piece(_ref_files())
    f += ok("형식 오류 없음", not errors, str(errors))

    work = tempfile.mkdtemp(prefix="pig_all_")
    try:
        results = []
        for piece in sorted(groups):
            r = pm.evaluate_piece(piece, groups[piece], work, quiet=True)
            if r:
                results.append(r)
        f += ok("모든 곡 측정 성공", len(results) == len(groups),
                f"{len(results)}/{len(groups)}곡")
        if not results:
            return f

        total = sum(r["n"] for r in results)
        micro = sum(r["rates"]["Mgen"] * r["n"] for r in results) / total
        hand = sum(r["hand"] * r["n"] for r in results) / total
        missing = sum(r["missing"] for r in results)

        f += ok(f"micro Mgen >= {MIN_REF_MGEN:.0%}", micro >= MIN_REF_MGEN,
                f"{micro:.1%} ({total}음)")
        f += ok("손 배정 전부 일치 (트랙 이름 힌트가 있음)",
                hand >= MIN_HAND_AGREEMENT - 1e-9, f"{hand:.1%}")
        f += ok("기준 코퍼스에서 음표 유실 없음", missing == 0,
                f"{missing}건")
        for r in results:
            print(f"       {r['piece']:<26} Mgen {r['rates']['Mgen']:>6.1%}"
                  f"  ({r['n']}음)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


def main():
    print("=" * 74)
    print(" 운지 일치율 지표 검증")
    print("=" * 74)
    failures = []
    failures += check_parser()
    failures += check_match_rates()
    failures += check_human_ceiling()
    failures += check_ref_matches_corpus()
    failures += check_synthesis_matches_real_midi()
    failures += check_overall()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for item in failures:
        print(f"  - {item}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
