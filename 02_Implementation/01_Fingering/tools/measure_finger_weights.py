"""손가락 가중치 스윕 — `FINGER_DIFFICULTY` 와 흑건 벌점.

## 무엇을 고치려는 것인가

운지가 적힌 '달빛' 악보로 실곡 838음을 재 보니(`01_Design/24_...md`), 엔진의
손가락 선택이 **손 가운데로 수축**한다.

    3번  악보 17.6% -> 엔진 29.8%  (+12.3pp)
    5번  악보 19.3% -> 엔진 11.5%  (-7.8pp)

혼동 행렬에서 정답 5번의 51%가 3·4번으로 흘렀다. 엄지와 약지의 **총량**은 맞다
(-1.9pp, -0.7pp). 그런데 엄지는 **배치**가 틀렸다 — 흑건 엄지가 -7.3pp 적고
백건 엄지가 +11.8pp 많다. 흑건 벌점이 엄지를 백건으로 밀어내고 있다.

관련 상수 네 개를 함께 본다. 하나만 돌리면 다른 항이 받아 버린다.

    FINGER_DIFFICULTY[3]        현재 0   (1·2·3 이 모두 0 이라 3번이 기본값이 된다)
    FINGER_DIFFICULTY[5]        현재 3
    BLACK_KEY_THUMB_PENALTY     현재 25
    BLACK_KEY_PINKY_PENALTY     현재 10

## 무엇을 재는가

여섯 가지를 **동시에** 본다. 일치율만 보고 고르면 하드 제약을 깨거나 다른 곡을
망가뜨린 것을 놓친다.

    하드      하드 제약 위반 합계 — **0 을 유지해야 한다** (타협 불가)
    음표      유실 음표 — 늘어나면 안 된다
    B14       자기 비일관성(반복 음형의 운지 갈림) — 나빠지면 안 된다
    Mgen      기준 코퍼스(합성 5곡 290음) 교재 운지 일치율 — 떨어지면 안 된다
    실곡      달빛 838음 부호 포함 일치율
    편차      손가락 사용 분포가 악보와 어긋난 최대 폭(pp) — 낮을수록 좋다
    간격      3음 이상 화음의 간격 배분 어긋남 비율 — 올라가면 악화

## 주 지표는 '최저층' 이다 — '실곡'(총합) 으로 고르지 말 것

2026-12-06 에 이 도구로 `d5=0 bp=0` 을 고르고 적용했다가 **되돌렸다.**
총합 열이 가린 것이 두 개 있었다.

**(1) 총합의 변화는 잡음이었다.** 같은 838음을 음 단위로 비교하면

    운지가 바뀐 음   171 (채점 음표의 20.4%)
      틀림 -> 맞음    60
      맞음 -> 틀림    52
      순증감          +8     단측 이항검정 p = 0.25

이 격자에서 실곡 열의 전 범위(43.6~44.5%)가 그 폭 안에 들어간다.

**(2) 그런데 '잡음' 도 아니었다 — 층별 교환이 상쇄된 것이었다.** 정답
손가락별로 가르면

    정답 1번(217음)  53.9% -> 55.3%
    정답 2번(202음)  36.6% -> 33.7%
    정답 3번(145음)  56.6% -> 52.4%
    정답 4번(116음)  30.2% -> 15.5%   (-14.7pp)  4번을 5번으로: 24 -> 51음
    정답 5번(158음)  36.1% -> 57.6%   (+21.5pp)

소지 +34음과 약지 -17음이 거의 상쇄돼 총합이 +8 로 보였다. 3개 층이
나빠지고 1개 층만 좋아진 변경이다. 그래서 **'최저층'**(다섯 층 중 가장 낮은
정확도)을 주 지표로 쓴다. 되돌린 값에서 30.2%, 적용했던 값에서 15.5% 였다.

**d5 x bp 격자 16개 어디에서도 4번과 5번이 동시에 오르지 않는다.** 프론티어가
직선이다 — 스칼라 벌점은 "포지션의 가장 바깥 음(5번)과 그 다음(4번)" 을
구분할 정보를 갖고 있지 않다. 이 축은 고갈됐다.

'간격' 열도 마찬가지다. 그것도 총량이고, 사람이 14.9% 이므로 낮을수록 좋은
지표가 아니다. 화음 단위로 재면 악보와의 일치가 80.6% -> 79.1% 로 제자리다
(일치하게 된 화음 4 · 어긋나게 된 화음 5, p = 0.75).

**결국 이 격자에서 설정을 가른 지표는 없었다.** 움직인 것은 분포 한 축이고
(소지 -7.8pp -> +1.4pp, 838음 중 96음 -> 173음), 대신 약지가 -0.7pp -> -6.4pp
로 새로 어긋났다. 상세는 `01_Design/22_Finger_Balance.md` §6.3.1~6.3.3.

방향별 비교는 이쪽으로 할 것.

    python tools/measure_score_match.py --compare <이전 결과.json>
    python tools/measure_score_match.py --uneven-compare <이전 결과.json>

## 과적합 경고

**정답 운지가 있는 곡이 달빛 하나뿐이고, 그것도 Db장조(흑건 73.6%)다.**
흑건 벌점을 내리면 이 곡은 반드시 좋아진다. 그것이 다른 조성에서도 옳은지는
이 도구로 알 수 없다. 기준 코퍼스 Mgen 이 방패 역할을 하지만, 그 코퍼스는
흑건이 거의 없어서 흑건 벌점 변화에 둔감하다.

따라서 이 스윕의 결론은 **"달빛에서 더 맞는 값"** 이고, 일반화하려면 다른
조성의 운지 악보가 하나 더 필요하다. 보고할 때 이 한계를 함께 적을 것.

## 실행

    python tools/measure_finger_weights.py                 # 기본 묶음
    python tools/measure_finger_weights.py --stage 1d      # 1차원 스윕
    python tools/measure_finger_weights.py --quick         # 3곡만

`results/` 를 덮어쓰지 않고 임시 폴더에 쓴다.
Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import collections
import contextlib
import glob
import io
import itertools
import json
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

import piano_fingering_engine as engine    # noqa: E402
import metrics as M                        # noqa: E402
import pig_match as pm                     # noqa: E402
import measure_score_match as msm          # noqa: E402
import measure_finger_balance as mfb        # noqa: E402

SKIP = {"test", "v2_test", "complex_test"}
#: 실곡 정답이 있는 곡
SCORE_PIECE = "deb_clai"
QUICK = ("deb_clai", "cac_kbo_bar", "ref_06_position_shift")

#: 기준값 = 현재 shared_constants.py 의 값. 2026-12-06 에 d5 3->0 ·
#: bp 10->0 을 적용했다가 **되돌렸다** — 총합 일치율만 올랐고 정답
#: 약지 층이 30.2% -> 15.5% 로 무너졌다. 아래 "최저층" 절 참고.
BASE = dict(d3=0, d4=6, d5=3, bt=25, bp=10)

#: 약지 축. d5 를 0 으로 내린 뒤 약지가 -6.4pp 로 비어서 뒤늦게 추가했다.
#: 처음 스윕에서 d4=6 을 고정해 둔 것이 빠진 구멍이었다.
STAGE_D4 = (
    ("기준", BASE),
    ("d4=4", dict(BASE, d4=4)),
    ("d4=3", dict(BASE, d4=3)),
    ("d4=2", dict(BASE, d4=2)),
    ("d4=1", dict(BASE, d4=1)),
    ("d4=0", dict(BASE, d4=0)),
    ("d4=3,d5=1", dict(BASE, d4=3, d5=1)),
    ("d4=2,d5=1", dict(BASE, d4=2, d5=1)),
)

#: 1차원 스윕 — 한 번에 하나만 움직인다
STAGE_1D = (
    ("기준", BASE),
    ("d5=2", dict(BASE, d5=2)),
    ("d5=1", dict(BASE, d5=1)),
    ("d5=0", dict(BASE, d5=0)),
    ("d3=1", dict(BASE, d3=1)),
    ("d3=2", dict(BASE, d3=2)),
    ("d3=3", dict(BASE, d3=3)),
    ("bt=15", dict(BASE, bt=15)),
    ("bt=8", dict(BASE, bt=8)),
    ("bt=0", dict(BASE, bt=0)),
    ("bp=5", dict(BASE, bp=5)),
    ("bp=0", dict(BASE, bp=0)),
)


def _w(t):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in str(t))


def _pad(t, n):
    return str(t) + " " * max(0, n - _w(t))


def apply_cfg(cfg):
    engine.FINGER_DIFFICULTY[3] = cfg["d3"]
    engine.FINGER_DIFFICULTY[4] = cfg.get("d4", 6)
    engine.FINGER_DIFFICULTY[5] = cfg["d5"]
    engine.BLACK_KEY_THUMB_PENALTY = cfg["bt"]
    engine.BLACK_KEY_PINKY_PENALTY = cfg["bp"]


def midi_files(quick=False):
    paths = (sorted(glob.glob(os.path.join(MIDI_DIR, "*.mid")))
             + sorted(glob.glob(os.path.join(MIDI_DIR, "reference", "*.mid"))))
    out = []
    for p in paths:
        name = os.path.splitext(os.path.basename(p))[0]
        if name in SKIP or (quick and name not in QUICK):
            continue
        out.append((name, p))
    return out


def hard_total(notes, chords):
    s1, _t, _e = M.check_max_span(chords, adjacent_only=True)
    s2, _t, _e = M.check_max_span(chords, adjacent_only=False)
    mono, _t, _e = M.check_monotonicity(chords)
    conf, _d, _m, _e = M.check_simultaneous_conflict(notes)
    dup, _c, _e = M.check_duplicate_in_chord(chords)
    un, _e = M.check_unassigned(notes)
    yaw, roll, _a, _b, _e = M.check_rom(notes)
    i1, i2, i3, i4, _n, _e = M.check_instant_constraints(notes)
    return s1 + s2 + mono + conf + dup + un + yaw + roll + i1 + i2 + i3 + i4


def run_corpus(cfg, files, work):
    apply_cfg(cfg)
    out_dir = os.path.join(work, "corpus")
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    agg = dict(notes=0, hard=0, repeated=0, split=0,
               chords=0, uneven=0, failed=[])
    score_path = None
    for name, path in files:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                res = engine.analyze_polyphonic(path, output_dir=out_dir)
        except Exception as exc:
            agg["failed"].append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        if name == SCORE_PIECE:
            score_path = res
        notes = M.load_notes(res)
        if not notes:
            continue
        chords = M.group_chords(notes)
        agg["notes"] += len(notes)
        agg["hard"] += hard_total(notes, chords)
        rf = M.repeated_figures(chords)
        agg["repeated"] += rf["repeated"]
        agg["split"] += rf["inconsistent"]
        # 화음 간격 배분 어긋남 (test_finger_balance.py 와 같은 셈).
        # mfb 는 dict 를 받으므로 M.load_notes(Note 객체) 를 쓰지 않는다.
        with open(res, encoding="utf-8") as fh:
            raw = json.load(fh)
        for hand in ("Left", "Right"):
            for ch in mfb.hand_chords(raw, hand):
                agg["chords"] += 1
                agg["uneven"] += 1 if mfb.uneven(
                    sorted(ch, key=lambda n: n["pitch"])) else 0
    agg["score_path"] = score_path
    return agg


def run_ref_mgen(cfg, work):
    apply_cfg(cfg)
    paths = sorted(glob.glob(os.path.join(REF_FINGERING_DIR,
                                          "*_fingering.txt")))
    if not paths:
        return None
    groups, _err = pm.group_by_piece(paths)
    sub = os.path.join(work, "ref")
    shutil.rmtree(sub, ignore_errors=True)
    os.makedirs(sub, exist_ok=True)
    num = den = 0
    for piece in sorted(groups):
        with contextlib.redirect_stdout(io.StringIO()):
            r = pm.evaluate_piece(piece, groups[piece], sub, quiet=True)
        if r:
            num += r["rates"]["Mgen"] * r["n"]
            den += r["n"]
    return num / den if den else None


def score_match(result_path, nmap, notes_midi):
    """실곡 일치율 · 분포 어긋남 · **정답 손가락별(층별) 정확도**.

    총합만 보면 안 된다. 2026-12-06 에 총합 43.6% -> 44.5% 를 개선으로 읽고
    적용했다가 되돌렸다 — 층별로는 정답 4번이 30.2% -> 15.5% 로 무너지고
    정답 5번만 36.1% -> 57.6% 로 오른 **교환**이었다. 총합 +0.9pp 는 그 둘이
    거의 상쇄된 결과였다. 그래서 층별 최저값('최저층')을 함께 낸다.
    """
    import json
    with open(result_path, encoding="utf-8") as fh:
        res = json.load(fh)
    idx = msm.map_to_result(notes_midi, res)
    tot = signed = 0
    gcnt = collections.Counter()
    ecnt = collections.Counter()
    layer_n = collections.Counter()
    layer_ok = collections.Counter()
    for key, g in nmap["notes"].items():
        mi = int(key)
        if mi not in idx:
            continue
        e = res[idx[mi]]
        gf, gh = int(g["finger"][0]), g["hand"]
        tot += 1
        gcnt[gf] += 1
        ecnt[e["finger"]] += 1
        layer_n[gf] += 1
        if gf * (1 if gh == "Right" else -1) == \
                e["finger"] * (1 if e["hand"] == "Right" else -1):
            signed += 1
            layer_ok[gf] += 1
    worst = max(abs(ecnt[f] / tot - gcnt[f] / tot) * 100 for f in range(1, 6))
    layers = {f: (layer_ok[f] / layer_n[f] if layer_n[f] else None)
              for f in range(1, 6)}
    floor = min(v for v in layers.values() if v is not None)
    return signed / tot, worst, tot, floor, layers


def sweep(configs, files, nmap, notes_midi):
    work = tempfile.mkdtemp(prefix="fw_sweep_")
    base_diff = dict(engine.FINGER_DIFFICULTY)
    base_bt = engine.BLACK_KEY_THUMB_PENALTY
    base_bp = engine.BLACK_KEY_PINKY_PENALTY
    rows = []
    print("=" * 108)
    print(f" 손가락 가중치 스윕 — {len(files)}곡 · 실곡 정답 {SCORE_PIECE}")
    print("=" * 108)
    print(_pad("설정", 12) + _pad("d3", 5) + _pad("d4", 5)
          + _pad("d5", 5) + _pad("흑엄", 6)
          + _pad("흑소", 6) + _pad("음표", 8) + _pad("하드", 6)
          + _pad("B14", 8) + _pad("Mgen", 8) + _pad("실곡", 8)
          + _pad("편차", 8) + _pad("간격", 8)
          + _pad("최저층", 9) + "판정")
    print("-" * 108)
    try:
        base = None
        for label, cfg in configs:
            agg = run_corpus(cfg, files, work)
            mgen = run_ref_mgen(cfg, work)
            sm, worst, tot, floor, layers = score_match(
                agg["score_path"], nmap, notes_midi)
            if base is None:
                base = dict(notes=agg["notes"], mgen=mgen, sm=sm,
                            split=agg["split"], worst=worst, floor=floor,
                            uneven=agg["uneven"] / max(agg["chords"], 1))
            flags = []
            if agg["hard"]:
                flags.append("하드위반")
            if agg["notes"] < base["notes"]:
                flags.append(f"유실+{base['notes'] - agg['notes']}")
            if mgen is not None and base["mgen"] is not None \
                    and mgen < base["mgen"] - 1e-9:
                flags.append(f"Mgen-{(base['mgen'] - mgen) * 100:.1f}pp")
            if agg["split"] > base["split"]:
                flags.append(f"B14+{agg['split'] - base['split']}")
            unev = agg["uneven"] / max(agg["chords"], 1)
            if unev > base["uneven"] + 1e-9:
                flags.append(f"간격+{(unev - base['uneven']) * 100:.2f}pp")
            if floor < base["floor"] - 1e-9:
                flags.append(f"최저층-{(base['floor'] - floor) * 100:.1f}pp")
            if sm > base["sm"] + 1e-9:
                # 순증감이다. 개선의 증거가 아니다 — 아래 안내문 참고
                flags.append(f"(실곡{(sm - base['sm']) * 100:+.1f}pp)")
            print(_pad(label, 12) + _pad(cfg["d3"], 5)
                  + _pad(cfg.get("d4", 6), 5) + _pad(cfg["d5"], 5)
                  + _pad(cfg["bt"], 6) + _pad(cfg["bp"], 6)
                  + _pad(agg["notes"], 8) + _pad(agg["hard"], 6)
                  + _pad(agg["split"], 8)
                  + _pad(f"{mgen * 100:.1f}%" if mgen else "—", 8)
                  + _pad(f"{sm * 100:.1f}%", 8)
                  + _pad(f"{worst:.1f}pp", 8)
                  + _pad(f"{unev * 100:.2f}%", 8)
                  + _pad(f"{floor * 100:.1f}%", 9)
                  + (" · ".join(flags) if flags else "변화없음"))
            for msg in agg["failed"]:
                print(f"    [실패] {msg}")
            rows.append((label, cfg, agg, mgen, sm, worst, unev,
                         floor, layers))
    finally:
        engine.FINGER_DIFFICULTY.clear()
        engine.FINGER_DIFFICULTY.update(base_diff)
        engine.BLACK_KEY_THUMB_PENALTY = base_bt
        engine.BLACK_KEY_PINKY_PENALTY = base_bp
        shutil.rmtree(work, ignore_errors=True)
    print("-" * 108)
    print(" 하드 0 · 유실 없음 · Mgen 하락 없음 · B14 악화 없음 은 타협 불가 조건이다.")
    print()
    print(" ※ '최저층' 이 주 지표다 — 정답 손가락 다섯 층 중 가장 낮은 정확도.")
    print("   총합이 평평해도 층별로는 교환이 일어난다. 2026-12-06 에 총합")
    print("   43.6%->44.5% 를 보고 적용했다가, 정답 4번 30.2%->15.5% ·")
    print("   정답 5번 36.1%->57.6% 의 교환임을 알고 되돌렸다.")
    print(" ※ '실곡' 열의 차이로 설정을 고르지 말 것. 2026-12-06 스윕에서 이 열의")
    print("   전 범위(43.6~44.5%)가 잡음 폭 안이었다 — 운지가 바뀐 음 171개 중")
    print("   60음 개선 · 52음 악화로 순증감 +8, 단측 이항검정 p = 0.25.")
    print("   방향별 비교: tools/measure_score_match.py --compare <이전 결과.json>")
    print(" ※ '간격' 열도 총량이다. 사람(달빛 악보)은 같은 화음에서 14.9% 이므로")
    print("   낮을수록 좋은 지표가 아니다. 악화인지 보려면 화음 단위로 잴 것:")
    print("   tools/measure_score_match.py --uneven-compare <이전 결과.json>")
    print(" ※ 정답이 달빛(Db장조·흑건 73.6%) 하나뿐이라 흑건 벌점은 과적합 위험이 있다.")
    print()
    return rows


def grid_configs():
    """1차원 결과로 축을 하나 잘라낸 격자.

    `BLACK_KEY_THUMB_PENALTY` 는 내리면 실곡 일치율이 떨어졌다
    (25 -> 15/8/0 에서 42.5 / 42.2 / 40.2%, 기준 43.6%). 흑건 엄지가 적게
    쓰인다는 **분포** 관찰에서 벌점 인하를 추론했는데 측정이 기각했다.
    그래서 25 로 고정하고 나머지 세 축만 본다.
    """
    out = [("기준", BASE)]
    for d3, d5, bp in itertools.product((0, 1, 2), (0, 2, 3), (0, 5, 10)):
        cfg = dict(BASE, d3=d3, d5=d5, bp=bp)
        if cfg == BASE:
            continue
        out.append((f"{d3}/{d5}/{bp}", cfg))
    return out


def main(argv):
    ap = argparse.ArgumentParser(description="손가락 가중치 스윕")
    ap.add_argument("--stage", choices=("1d", "grid", "d4"), default="1d")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args(argv)

    files = midi_files(quick=args.quick)
    if not files:
        print("MIDI 를 찾지 못함")
        return 2
    nmap = msm.load_notemap(SCORE_PIECE)
    notes_midi = msm.midi_order(os.path.join(MIDI_DIR, nmap["midi"]))
    configs = {"1d": STAGE_1D, "d4": STAGE_D4}.get(args.stage)         or grid_configs()
    sweep(configs, files, nmap, notes_midi)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
