"""연결 벌점 시간 감쇠 검증 (`connection_decay` · `CONNECTION_DECAY_MS`).

## 무엇이 문제였나

전환 비용의 '연결' 항들 — 멜로디 연속성(레가토 보상 −20 / 도약 벌점 +30),
아르페지오 롤링(같은 손가락 반복 +60 · 방향 불일치 +35 · 엄지 넘기기 +40/+20 ·
순차 보상 −20), 손가락 교차(+2000 하드) — 은 **앞 음과 이어 치는 상황**을
전제한다. 그런데 엔진은 이 항들을 **경과 시간과 무관하게** 같은 크기로 적용했다.
2초를 쉰 뒤의 전환과 16분음표 레가토 전환이 같은 가격이었다.

실측: 같은 6음 피겨를 쉼표만 265ms → 10초로 늘려도 운지가 한 글자도 바뀌지
않았다. 앞 피겨의 마지막 운지가 다음 피겨를 끌어당겨, 실곡 22곡에서 2회 이상
반복된 음형 128개 중 23개(798음)가 회차마다 다른 운지를 받았다.

설계: `01_Design/13_Cost_Function_Design.md` §8

## 이 테스트가 지키는 것

  1. 감쇠식이 정의대로다 — 겹침/레가토는 1.0, 임계값 이상은 0.0, 중간은 선형
  2. **`duration_ms`(발음 구간)로 간격을 잰다.** `required_hold_ms` 를 쓰면
     페달 구간에서 30ms 로 떨어져 레가토가 쉼표로 오판된다 (첫 구현의 실제 결함)
  3. `CONNECTION_DECAY_MS = 0` 이면 감쇠하지 않는다 — 변경 전 동작과 동일
  4. 감쇠 대상이 아닌 항(span·성부선호·난이도·손모양)은 쉼표에 영향받지 않는다
  5. **쉼표로 끊긴 같은 음형은 같은 운지를 받는다** (고치려던 증상)
  6. 쉼표가 짧으면 운지가 바뀌지 않는다 — 레가토 악구를 건드리지 않는다

실행: python tests/test_connection_decay.py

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

import mido  # noqa: E402
import piano_fingering_engine as engine  # noqa: E402
import shared_constants as sc  # noqa: E402
import metrics as M  # noqa: E402

T = sc.CONNECTION_DECAY_MS

#: 합성 MIDI 해상도 — 1 tick = 1 ms
TPB, TEMPO = 1000, 1000000


def ok(label, passed, detail=""):
    print(f"  {'PASS' if passed else 'FAIL'} {label}"
          + (f" — {detail}" if detail else ""))
    return [] if passed else [f"{label}: {detail or '실패'}"]


def ev(pitch, start, dur, required=None):
    """NoteEvent 하나. required 를 주면 required_hold_ms 를 따로 설정한다."""
    n = engine.NoteEvent(pitch, 80, float(start), float(dur), 1)
    if required is not None:
        n.required_hold_ms = float(required)
    return n


@contextlib.contextmanager
def decay(value):
    """CONNECTION_DECAY_MS 를 일시적으로 바꾼다."""
    old = engine.CONNECTION_DECAY_MS
    engine.CONNECTION_DECAY_MS = value
    try:
        yield
    finally:
        engine.CONNECTION_DECAY_MS = old


# ─────────────────────────────────────────────────────────────
# 1. 감쇠식
# ─────────────────────────────────────────────────────────────
def check_formula():
    print(f"\n[1] 감쇠식 (CONNECTION_DECAY_MS = {T:g}ms)")
    f = []
    f += ok("상수가 양수로 설정돼 있다", T and T > 0, f"{T}")

    with decay(200.0):
        # 앞 음 [0, 100), 다음 타건 시각을 옮겨 가며 본다
        prev = [ev(60, 0, 100)]
        cases = [
            (50, 1.0, "다음 음이 앞 음 발음 중 (겹침)"),
            (100, 1.0, "발음이 끝나는 순간 (gap 0)"),
            (150, 0.75, "gap 50 = T의 1/4"),
            (200, 0.5, "gap 100 = T의 1/2"),
            (300, 0.0, "gap 200 = T"),
            (5000, 0.0, "gap 4900 (T 훨씬 초과)"),
        ]
        bad = []
        for start, want, why in cases:
            got = engine.connection_decay(prev, [ev(64, start, 100)])
            if abs(got - want) > 1e-9:
                bad.append(f"{why}: {got} != {want}")
        f += ok("겹침 1.0 / 임계값 이상 0.0 / 중간 선형", not bad, "; ".join(bad))

        # 화음은 가장 늦게 끝나는 음과 가장 이른 온셋으로 잰다
        g1 = engine.connection_decay(
            [ev(60, 0, 100), ev(64, 0, 300)], [ev(67, 350, 100)])
        f += ok("화음은 가장 늦게 끝나는 음 기준",
                abs(g1 - 0.75) < 1e-9, f"{g1} (기대 0.75)")
        g2 = engine.connection_decay(
            [ev(60, 0, 100)], [ev(67, 300, 100), ev(71, 150, 100)])
        f += ok("다음 화음은 가장 이른 온셋 기준",
                abs(g2 - 0.75) < 1e-9, f"{g2} (기대 0.75)")
    return f


def check_uses_duration_not_required_hold():
    """간격은 발음 구간(duration_ms)으로 재야 한다.

    `required_hold_ms` 는 '손가락이 최소한 눌러야 하는 시간' 이라서 페달이 눌린
    구간에서는 MIN_STRIKE_HOLD_MS(30ms)까지 떨어진다. 그것으로 간격을 재면
    레가토로 이어지는 음 사이에 긴 쉼표가 있는 것처럼 계산된다 — 첫 구현의
    실제 결함이었고, 같은 손가락 반복(B9)이 35건 → 666건으로 늘었다.
    """
    print("\n[2] 간격을 발음 구간으로 재는가 (required_hold 가 아니라)")
    f = []
    with decay(200.0):
        # 페달 상황: 발음 1000ms, 필수 점유는 30ms 로 떨어짐
        prev = [ev(60, 0, 1000, required=sc.MIN_STRIKE_HOLD_MS)]
        got = engine.connection_decay(prev, [ev(64, 900, 100)])
        f += ok("페달 구간의 레가토는 감쇠하지 않는다 (1.0)",
                abs(got - 1.0) < 1e-9,
                f"{got} — required_hold 를 썼다면 0.0 이 나온다")
        # 발음이 진짜로 끝난 뒤에는 감쇠한다
        got2 = engine.connection_decay(
            [ev(60, 0, 100, required=sc.MIN_STRIKE_HOLD_MS)],
            [ev(64, 400, 100)])
        f += ok("발음이 끝난 뒤 진짜 쉼표는 감쇠한다 (0.0)",
                abs(got2 - 0.0) < 1e-9, f"{got2}")
    return f


def check_disabled_is_identity():
    print("\n[3] 감쇠 끄면 변경 전 동작")
    f = []
    for value in (0.0, 0, None):
        got = {engine.connection_decay([ev(60, 0, 10)], [ev(64, 9999, 10)])
               for _ in [0]}
        with decay(value):
            got = engine.connection_decay([ev(60, 0, 10)], [ev(64, 9999, 10)])
        f += ok(f"CONNECTION_DECAY_MS = {value!r} → 항상 1.0",
                got == 1.0, f"{got}")
    return f


# ─────────────────────────────────────────────────────────────
# 4~6. 엔진 전체 경로
# ─────────────────────────────────────────────────────────────
def synth(path, gap_ms, positions=(60, 67, 72, 65, 60, 67),
          steps=(0, 2, 4, 5, 4, 2), step_ms=125, dur_ms=110):
    """같은 6음 피겨를 쉼표로 끊어 반복하는 MIDI. ref_06 과 같은 구성."""
    mid = mido.MidiFile(type=1, ticks_per_beat=TPB)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("set_tempo", tempo=TEMPO, time=0))
    mid.tracks.append(meta)
    events, t = [], 0
    for base in positions:
        for k, step in enumerate(steps):
            on = t + k * step_ms
            events.append((on, 1, mido.Message(
                "note_on", note=base + step, velocity=80)))
            events.append((on + dur_ms, 0, mido.Message(
                "note_off", note=base + step, velocity=0)))
        t += (len(steps) - 1) * step_ms + dur_ms + gap_ms
    events.sort(key=lambda e: (e[0], e[1]))
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name="Piano right", time=0))
    prev = 0
    for tick, _o, msg in events:
        msg.time = tick - prev
        prev = tick
        track.append(msg)
    mid.tracks.append(track)
    mid.save(path)
    return path


def run(path, work):
    with contextlib.redirect_stdout(io.StringIO()):
        out = engine.analyze_polyphonic(path, output_dir=work)
    notes = M.load_notes(out)
    return notes, M.group_chords(notes)


def figure_fingerings(chords, gap_ms=M.FIGURE_BOUNDARY_GAP_MS):
    """{음높이 열: {운지 열, ...}} — 같은 음형이 받은 운지 가짓수를 보기 위함."""
    out = {}
    for hand, groups in chords.items():
        if hand not in ("Left", "Right"):
            continue
        for fig in M._segment_figures(groups, gap_ms):
            key = tuple(n.pitch for g in fig for n in g)
            val = "-".join(str(n.finger) for g in fig for n in g)
            out.setdefault(key, set()).add(val)
    return out


def check_rest_breaks_the_drag():
    """쉼표로 끊긴 같은 음형은 같은 운지를 받아야 한다 (고치려던 증상)."""
    print("\n[4] 쉼표로 끊긴 같은 음형이 같은 운지를 받는가")
    f = []
    work = tempfile.mkdtemp(prefix="decay_fig_")
    try:
        for gap in (300, 1000, 3000):
            path = synth(os.path.join(work, f"g{gap}.mid"), gap)
            _notes, chords = run(path, work)
            figs = figure_fingerings(chords)
            split = {k: v for k, v in figs.items() if len(v) > 1}
            f += ok(f"쉼표 {gap}ms — 갈린 음형 없음", not split,
                    f"{len(split)}개 갈림 " + str(
                        [sorted(v) for v in list(split.values())[:1]]))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


def check_legato_untouched():
    """쉼표가 없으면(레가토) 감쇠가 걸리지 않아 운지가 그대로여야 한다."""
    print("\n[5] 레가토 악구는 건드리지 않는가")
    f = []
    work = tempfile.mkdtemp(prefix="decay_leg_")
    try:
        # 쉼표 0 — 음표가 끊김 없이 이어진다 (dur == step)
        path = synth(os.path.join(work, "legato.mid"), 0,
                     step_ms=125, dur_ms=125)
        with decay(0.0):
            _n, before = run(path, os.path.join(work, "off"))
        _n, after = run(path, os.path.join(work, "on"))
        b = [n.finger for g in before.get("Right", []) for n in g]
        a = [n.finger for g in after.get("Right", []) for n in g]
        f += ok("감쇠 켬/끔 결과가 동일", b == a,
                f"{len(b)}음 중 {sum(1 for x, y in zip(b, a) if x != y)}개 다름")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


def check_non_link_terms_unaffected():
    """감쇠 대상이 아닌 항은 쉼표에 영향받지 않아야 한다.

    span(+5000 하드)·성부선호·난이도·손모양은 **현재 화음만** 보는 항이다.
    쉼표가 길어도 연주 불가 화음이 통과되면 안 된다.
    """
    print("\n[6] 감쇠 대상이 아닌 항 — 긴 쉼표에서도 하드 제약 유지")
    f = []
    work = tempfile.mkdtemp(prefix="decay_hard_")
    try:
        # 5초 쉼표를 두고 손 범위를 넘는 간격의 화음을 배치
        mid = mido.MidiFile(type=1, ticks_per_beat=TPB)
        meta = mido.MidiTrack()
        meta.append(mido.MetaMessage("set_tempo", tempo=TEMPO, time=0))
        mid.tracks.append(meta)
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name="Piano right", time=0))
        seq = [(0, 60), (0, 64), (5000, 60), (5000, 71)]
        events = []
        for start, pitch in seq:
            events.append((start, 1, mido.Message(
                "note_on", note=pitch, velocity=80)))
            events.append((start + 400, 0, mido.Message(
                "note_off", note=pitch, velocity=0)))
        events.sort(key=lambda e: (e[0], e[1]))
        prev = 0
        for tick, _o, msg in events:
            msg.time = tick - prev
            prev = tick
            tr.append(msg)
        mid.tracks.append(tr)
        path = os.path.join(work, "hard.mid")
        mid.save(path)

        notes, chords = run(path, work)
        s1, _t, _e = M.check_max_span(chords, adjacent_only=True)
        s2, _t, _e = M.check_max_span(chords, adjacent_only=False)
        mono, _t, _e = M.check_monotonicity(chords)
        un, _e = M.check_unassigned(notes)
        i_a, i_b, i_c, i_d, _n, _e = M.check_instant_constraints(notes)
        total = s1 + s2 + mono + un + i_a + i_b + i_c + i_d
        f += ok("5초 쉼표 뒤에도 하드 제약 위반 0",
                total == 0, f"{total}건")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f


def check_corpus_outputs_clean():
    """최종 출력(전곡 결과 JSON)에 하드 위반이 없고 비일관이 줄었는가."""
    print("\n[7] 전곡 결과 JSON")
    f = []
    import glob
    paths = [p for p in sorted(glob.glob(os.path.join(
        FINGERING_DIR, "results", "*_polyphonic_result.json")))
        if os.path.basename(p).split("_poly")[0]
        not in {"test", "v2_test", "complex_test"}]
    # 코퍼스가 비었거나 배치를 안 돌린 상태를 잡는 감시선이다. 품질 지표가 아니다.
    # 2026-12-06 에 활성 코퍼스를 실제 피아노 레퍼토리 4곡 + 기준 코퍼스 12곡 =
    # 16개로 좁혔다(이전 25개). 밴드/게임 멀티트랙 편곡은 드럼·베이스 트랙을 손에
    # 배정할 수 없어 30~70% 를 버리는데, 그것은 엔진 정확도가 아니라 요구사항 2.3
    # (피아노 트랙 자동 선별) 미구현 때문이고 지표에 섞여 효과를 가렸다.
    # 옮긴 곡과 복원 방법: assets/midi/legacy/README.md
    f += ok("결과 JSON 존재", len(paths) >= 16, f"{len(paths)}개")
    hard = rep = split = 0
    for path in paths:
        notes = M.load_notes(path)
        if not notes:
            continue
        ch = M.group_chords(notes)
        a, b, c, d, _n, _e = M.check_instant_constraints(notes)
        s1, _t, _e = M.check_max_span(ch, True)
        s2, _t, _e = M.check_max_span(ch, False)
        un, _e = M.check_unassigned(notes)
        hard += a + b + c + d + s1 + s2 + un
        rf = M.repeated_figures(ch)
        rep += rf["repeated"]
        split += rf["inconsistent"]
    f += ok("하드 제약 위반 0", hard == 0, f"{hard}건")
    # 변경 전 23/128. 회귀 감시용 상한
    f += ok("B14 갈린 음형 12개 이하", split <= 12,
            f"{split}/{rep}개 (변경 전 23/128)")
    return f


def main():
    print("=" * 74)
    print(" 연결 벌점 시간 감쇠 검증")
    print("=" * 74)
    failures = []
    failures += check_formula()
    failures += check_uses_duration_not_required_hold()
    failures += check_disabled_is_identity()
    failures += check_rest_breaks_the_drag()
    failures += check_legato_untouched()
    failures += check_non_link_terms_unaffected()
    failures += check_corpus_outputs_clean()
    print()
    print("=" * 74)
    print(f"FAIL {len(failures)}건")
    for item in failures:
        print(f"  - {item}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
