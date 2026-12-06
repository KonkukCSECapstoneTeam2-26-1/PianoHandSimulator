"""운지 일치율 지표 (Mgen / Mhigh / Msoft) 측정 도구.

## 왜 필요한가

`tools/metrics.py` 가 내는 지표는 전부 **자기 일관성** 검사다. 하드 제약(A군)은
"엔진이 스스로 정한 제약을 지켰는가"를 보고, 분포 지표(B군)는 좋음/나쁨의 절대
기준이 없다. 그래서 "이 운지가 **사람이 실제로 치는 운지와 얼마나 같은가**" 는
지금까지 측정할 수 없었다.

Nakamura, Saito, Yoshii (Information Sciences 517, 2020) 가 공개한 PIG
(Piano Fingering Dataset) 는 한 곡에 여러 피아니스트의 운지를 함께 담고 있다.
정답이 하나가 아니므로 일치율도 셋으로 나뉜다.

    Mgen  = 각 정답과의 일치율을 **평균**          (가장 엄격)
    Mhigh = 추정과 **가장 가까운** 정답 하나로 채점
    Msoft = 어느 정답 하나라도 맞으면 인정          (가장 관대)

논문이 보고한 사람끼리의 상호 일치율(= 사실상의 상한)은 Mgen 71.6 / Mhigh 77.5
/ Msoft 90.8 이다. 즉 **100% 는 목표가 아니다.**

## 측정 방법

PIG 주석 파일에서 음표열을 읽어 **MIDI 를 합성**한 뒤, 평소와 완전히 같은
`analyze_polyphonic()` 파이프라인에 통과시킨다. 엔진 내부를 우회하지 않으므로
화음 묶기·손 배정·화음 분리·순간 충돌 해소까지 실제 경로가 그대로 측정된다.

  · 합성 MIDI 는 1 tick = 1 ms (TPB 1000 · 60 BPM) 로 써서 온셋이 정수 ms 로
    보존된다. 따라서 (pitch, onset_ms) 로 결과 음표와 주석 음표를 정확히 맞출 수
    있다. PIG 의 ms 이하 자리만 버려진다.
  · 손 정보는 PIG 의 channel 열을 트랙 이름("Piano right"/"Piano left")으로
    넘겨 준다. 엔진은 이 힌트를 쓰지만 `split_wide_chords_between_hands()` 에서
    손을 바꿀 수 있으므로, 손 배정도 채점 대상에 포함된다.
  · 비교는 **부호 있는 손가락**(오른손 +1~+5, 왼손 -1~-5) 끼리 한다. 손을 틀리면
    손가락도 틀린 것으로 센다. 손만 따로 본 수치도 함께 출력한다.
  · 엔진이 버린 음표(음표 유실·5음 초과 화음 절단)는 **불일치로 센다.** 분모는
    항상 주석이 달린 음표 전체다. 유실 건수는 따로 보고한다.
  · PIG 의 손가락 교체 표기(`3_1`)는 **첫 손가락**으로 채점한다. 건반을 누른
    손가락이 첫 번째이고, 교체는 누른 뒤의 바꿔쥐기이기 때문이다.

## 한계

PIG 형식에는 페달 열이 없다. 따라서 합성 MIDI 에는 페달이 없고, 페달로 유지되는
곡에서는 `required_hold` 가 실제보다 짧게 잡힌다. 페달이 운지를 좌우하는 곡의
일치율은 이 때문에 낙관적으로 나올 수 있다.

## 입력

  1. PIG 데이터셋 (학술기관 전용 · 비영리 한정, 재배포 금지)
       https://beam.kisarazu.ac.jp/research/PianoFingeringDataset/
     150곡 / 309개 운지. 저장소에 포함하지 않으며 `--pig-dir` 로 경로를 준다.
  2. 저장소 내 기준 운지 `assets/fingering_ref/` (기본값)
     기준 코퍼스 5곡에 **교재 표준 운지**를 붙인 것. 주석자 1명(본 과제 작성자)
     이므로 Mgen = Mhigh = Msoft 이고 사람 상한도 계산되지 않는다.
     피아니스트 데이터가 아니므로 PIG 수치와 같은 성격이 아니다.
     생성: tools/make_fingering_ref.py

## 파일 형식 (PIG fingering txt)

공백(또는 탭) 구분 8열. `//` 로 시작하는 줄은 주석.

    note_id  onset_sec  offset_sec  spelled_pitch  on_vel  off_vel  channel  finger

    0 0.000000 0.150000 A5 64 64 0 5
    1 0.000000 1.200000 A3 64 64 1 -5

  channel : 0 = 오른손, 1 = 왼손
  finger  : +1~+5 오른손 / -1~-5 왼손 (1 = 엄지). `3_1` 은 손가락 교체.

파일명 `<곡>-<주석자번호>_fingering.txt` 로 같은 곡의 주석자를 묶는다.

## 실행

    python tools/pig_match.py                      # assets/fingering_ref/ 전체
    python tools/pig_match.py --pig-dir <경로>      # PIG 데이터셋
    python tools/pig_match.py <a.txt> <b.txt> ...  # 특정 파일
    python tools/pig_match.py --detail             # 손가락 혼동 행렬 추가

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.

지표 정의: 01_Design/10_Fingering_Metrics_Definition.md
측정 결과: 01_Design/23_Fingering_Match_Rate.md
"""
import argparse
import contextlib
import glob
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
REF_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_ref")
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))

import mido  # noqa: E402

try:
    import piano_fingering_engine as engine  # noqa: E402
except Exception as exc:  # pragma: no cover - 환경 문제
    print(f"엔진 모듈 import 실패 (v5_polyphonic/piano_fingering_engine.py): {exc}")
    sys.exit(2)

#: 합성 MIDI 해상도. TPB 1000 + 60BPM(1,000,000 us/beat) => 1 tick = 1 ms.
#: 온셋을 정수 ms 로 보존해 주석 음표와 결과 음표를 정확히 대응시키기 위함.
SYNTH_TPB = 1000
SYNTH_TEMPO = 1000000

#: 합성 MIDI 의 note velocity. PIG 의 velocity 열은 상수 64 인 경우가 많아
#: 세기 정보로 신뢰할 수 없으므로 기준 코퍼스와 같은 값으로 고정한다.
SYNTH_VELOCITY = 80

#: 음표 하나의 최소 지속 (ms). offset == onset 인 주석을 방어한다.
MIN_DURATION_MS = 1

#: 파일명 → (곡, 주석자번호)
FILENAME_RE = re.compile(r"^(?P<piece>.+)-(?P<annotator>\d+)_fingering\.txt$",
                         re.IGNORECASE)

_STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_PITCH_RE = re.compile(r"^([A-Ga-g])([#b]*)(-?\d+)$")


# ─────────────────────────────────────────────────────────────
# PIG 주석 파싱
# ─────────────────────────────────────────────────────────────
def spelled_to_midi(text):
    """과학적 음높이 표기를 MIDI 번호로. 'C4' -> 60, 'Bbb2' -> 44."""
    m = _PITCH_RE.match(text.strip())
    if not m:
        raise ValueError(f"음높이 표기를 해석할 수 없음: {text!r}")
    letter, accidentals, octave = m.groups()
    alt = sum(1 if ch == "#" else -1 for ch in accidentals)
    return (int(octave) + 1) * 12 + _STEP[letter.upper()] + alt


def parse_finger(token):
    """손가락 열을 (타건 손가락, 전체 목록) 으로.

    '3' -> (3, [3]) / '-5_-1' -> (-5, [-5, -1])
    교체 표기에서 **첫 번째**가 건반을 누른 손가락이다.
    """
    parts = token.split("_")
    values = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        values.append(int(part))
    if not values:
        raise ValueError(f"손가락 번호가 비어 있음: {token!r}")
    for v in values:
        if not (1 <= abs(v) <= 5):
            raise ValueError(f"손가락 번호 범위 밖: {token!r}")
    return values[0], values


class Annotation:
    """PIG 주석 파일 하나 = 한 주석자가 한 곡에 붙인 운지."""

    __slots__ = ("path", "piece", "annotator", "notes", "substitutions",
                 "hand_mismatch")

    def __init__(self, path, piece, annotator, notes, substitutions,
                 hand_mismatch):
        self.path = path
        self.piece = piece
        self.annotator = annotator
        #: [(onset_ms, offset_ms, pitch, hand, signed_finger), ...] 온셋 정렬
        self.notes = notes
        self.substitutions = substitutions   # 손가락 교체 표기가 있던 음표 수
        self.hand_mismatch = hand_mismatch   # channel 과 손가락 부호가 어긋난 수

    def __len__(self):
        return len(self.notes)

    def keys(self):
        """음표 식별자 목록 — (onset_ms, pitch)."""
        return [(n[0], n[2]) for n in self.notes]

    def fingers(self):
        return [n[4] for n in self.notes]


def parse_pig(path):
    """PIG fingering txt 를 Annotation 으로. 형식 오류는 ValueError."""
    name = os.path.basename(path)
    m = FILENAME_RE.match(name)
    if m:
        piece, annotator = m.group("piece"), int(m.group("annotator"))
    else:
        # 파일명 규칙을 벗어나면 파일 자체를 한 곡/한 주석자로 본다
        piece, annotator = os.path.splitext(name)[0], 1

    notes = []
    substitutions = 0
    hand_mismatch = 0
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("//") or line.startswith("#"):
                continue
            cols = line.split()
            if len(cols) < 8:
                raise ValueError(f"{name}:{lineno} 열이 8개 미만 ({len(cols)}개)")
            try:
                onset = float(cols[1])
                offset = float(cols[2])
                pitch = spelled_to_midi(cols[3])
                channel = int(cols[6])
                finger, all_fingers = parse_finger(cols[7])
            except ValueError as exc:
                raise ValueError(f"{name}:{lineno} {exc}") from exc

            if len(all_fingers) > 1:
                substitutions += 1
            # 손은 channel 열을 기준으로 본다 (명시 필드). 손가락 부호와
            # 어긋나면 집계만 하고 channel 을 따른다.
            hand = 1 if channel == 0 else 0          # 1=Right, 0=Left
            if (finger > 0) != (hand == 1):
                hand_mismatch += 1
            signed = abs(finger) if hand == 1 else -abs(finger)

            onset_ms = int(round(onset * 1000))
            offset_ms = int(round(offset * 1000))
            if offset_ms <= onset_ms:
                offset_ms = onset_ms + MIN_DURATION_MS
            notes.append((onset_ms, offset_ms, pitch, hand, signed))

    if not notes:
        raise ValueError(f"{name}: 음표가 없음")
    notes.sort(key=lambda n: (n[0], n[2]))
    return Annotation(path, piece, annotator, notes, substitutions,
                      hand_mismatch)


def group_by_piece(paths):
    """주석 파일 목록을 곡별로 묶는다. {piece: [Annotation, ...]}"""
    groups = defaultdict(list)
    errors = []
    for path in sorted(paths):
        try:
            ann = parse_pig(path)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        groups[ann.piece].append(ann)
    for anns in groups.values():
        anns.sort(key=lambda a: a.annotator)
    return dict(groups), errors


def check_alignment(annotations):
    """같은 곡의 주석자들이 동일한 음표열을 가리키는지 확인.

    PIG 의 주석자별 파일은 같은 연주를 주석한 것이므로 음표열이 같아야 한다.
    다르면 음표 대응이 불가능하므로 비교를 거부한다 (조용히 엇갈린 비교를
    하는 것보다 측정 불가를 보고하는 편이 낫다).
    반환: 문제 설명 문자열, 문제 없으면 None.
    """
    base = annotations[0]
    base_keys = base.keys()
    for other in annotations[1:]:
        if other.keys() != base_keys:
            n_base, n_other = len(base_keys), len(other.keys())
            if n_base != n_other:
                return (f"주석자 {base.annotator}({n_base}음) 과 "
                        f"{other.annotator}({n_other}음) 의 음표 수가 다름")
            for i, (a, b) in enumerate(zip(base_keys, other.keys())):
                if a != b:
                    return (f"주석자 {base.annotator} 와 {other.annotator} 의 "
                            f"{i}번째 음표가 다름 {a} != {b}")
    return None


# ─────────────────────────────────────────────────────────────
# 엔진 실행
# ─────────────────────────────────────────────────────────────
def synth_midi(annotation, out_path):
    """주석의 음표열로 Format 1 MIDI 를 합성한다.

    1 tick = 1 ms 이므로 온셋이 정수 ms 그대로 보존된다. 손 정보는 트랙 이름
    힌트로 전달한다 (`_detect_hand_from_track_name` 이 'right'/'left' 를 읽는다).
    PIG 에는 페달 정보가 없으므로 CC64 는 쓰지 않는다.
    """
    mid = mido.MidiFile(type=1, ticks_per_beat=SYNTH_TPB)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("track_name", name=annotation.piece, time=0))
    meta.append(mido.MetaMessage("set_tempo", tempo=SYNTH_TEMPO, time=0))
    mid.tracks.append(meta)

    for hand, track_name in ((1, "Piano right"), (0, "Piano left")):
        events = []
        for onset, offset, pitch, h, _finger in annotation.notes:
            if h != hand:
                continue
            events.append((onset, 1,
                           mido.Message("note_on", note=pitch,
                                        velocity=SYNTH_VELOCITY)))
            events.append((offset, 0,
                           mido.Message("note_off", note=pitch, velocity=0)))
        # 같은 tick 에서는 note_off 를 note_on 보다 먼저 (레가토 경계 보호)
        events.sort(key=lambda e: (e[0], e[1]))
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("track_name", name=track_name, time=0))
        prev = 0
        for tick, _order, msg in events:
            msg.time = tick - prev
            prev = tick
            track.append(msg)
        mid.tracks.append(track)

    mid.save(out_path)
    return out_path


def run_engine(annotation, work_dir, quiet=True):
    """주석 음표열에 엔진을 돌려 (onset_ms, pitch) -> 부호 있는 손가락 을 반환.

    같은 (onset_ms, pitch) 에 결과 음표가 둘 이상 오면 어느 쪽이 그 주석 음표인지
    정할 수 없으므로 **대응 실패**로 둔다 (ambiguous 로 집계).
    반환: (estimate dict, 통계 dict)
    """
    midi_path = os.path.join(work_dir, annotation.piece + ".mid")
    synth_midi(annotation, midi_path)

    sink = io.StringIO()
    ctx = contextlib.redirect_stdout(sink) if quiet \
        else contextlib.nullcontext()
    with ctx:
        result_path = engine.analyze_polyphonic(midi_path,
                                                output_dir=work_dir)
    with open(result_path, "r", encoding="utf-8") as f:
        rows = json.load(f)

    seen = Counter()
    estimate = {}
    for row in rows:
        key = (int(round(row["start_ms"])), int(row["pitch"]))
        seen[key] += 1
        finger = int(row.get("finger") or 0)
        hand = 1 if row.get("hand") == "Right" else 0
        estimate[key] = (finger if hand == 1 else -finger) if finger else None
    ambiguous = 0
    for key, count in seen.items():
        if count > 1:
            ambiguous += 1
            estimate[key] = None

    stats = {
        "engine_notes": len(rows),
        "ambiguous": ambiguous,
        "log": sink.getvalue(),
    }
    return estimate, stats


# ─────────────────────────────────────────────────────────────
# 일치율 계산
# ─────────────────────────────────────────────────────────────
def match_rate(estimate, truth):
    """두 운지열의 일치율. estimate 의 None 은 불일치."""
    if not truth:
        return 0.0
    hit = sum(1 for e, t in zip(estimate, truth) if e is not None and e == t)
    return hit / len(truth)


def match_rate_hand(estimate, truth, hand):
    """한 손만 채점. 정답 운지의 부호로 손을 가른다 (+오른손 / -왼손).

    **총량 Mgen 은 손별 교환을 보지 못한다.** 2026-12-06 에 ref_08_scale 에서
    오른손이 72.4% -> 100.0%, 왼손이 72.4% -> 44.8% 로 바뀌었는데 Mgen 은
    42/58 -> 42/58 로 정확히 같았다. 손별로 쪼개지 않으면 놓친다.
    """
    want = 1 if hand == "R" else -1
    idx = [i for i, t in enumerate(truth)
           if t is not None and (1 if t > 0 else -1) == want]
    if not idx:
        return None, 0
    hit = sum(1 for i in idx
              if estimate[i] is not None and estimate[i] == truth[i])
    return hit / len(idx), len(idx)


def match_rates(estimate, truths):
    """Mgen / Mhigh / Msoft + 손별 분해.

    estimate : 추정 운지 리스트 (None = 미배정/유실)
    truths   : [정답 운지 리스트, ...] — 모두 estimate 와 같은 길이·순서
    """
    n = len(estimate)
    if n == 0 or not truths:
        return {"n": 0, "Mgen": 0.0, "Mhigh": 0.0, "Msoft": 0.0,
                "per_truth": [], "Mgen_R": None, "Mgen_L": None,
                "n_R": 0, "n_L": 0}
    per_truth = [match_rate(estimate, t) for t in truths]
    soft = 0
    for i in range(n):
        e = estimate[i]
        if e is not None and any(t[i] == e for t in truths):
            soft += 1
    hand_rates = {}
    for hand in ("R", "L"):
        vals = [match_rate_hand(estimate, t, hand) for t in truths]
        got = [v for v, cnt in vals if v is not None]
        hand_rates[hand] = (sum(got) / len(got)) if got else None
        hand_rates["n_" + hand] = vals[0][1] if vals else 0

    return {
        "n": n,
        "Mgen": sum(per_truth) / len(per_truth),
        "Mhigh": max(per_truth),
        "Msoft": soft / n,
        "per_truth": per_truth,
        "Mgen_R": hand_rates["R"],
        "Mgen_L": hand_rates["L"],
        "n_R": hand_rates["n_R"],
        "n_L": hand_rates["n_L"],
    }


def human_ceiling(truths):
    """주석자 상호 일치율 (leave-one-out). 주석자 2명 미만이면 None.

    각 주석자를 차례로 '추정'으로 보고 나머지를 정답으로 채점한 뒤 평균한다.
    논문이 보고한 사람 상한(Mgen 71.6 / Mhigh 77.5 / Msoft 90.8)과 같은 계산.
    """
    if len(truths) < 2:
        return None
    acc = {"Mgen": [], "Mhigh": [], "Msoft": []}
    for i, est in enumerate(truths):
        others = [t for j, t in enumerate(truths) if j != i]
        r = match_rates(est, others)
        for k in acc:
            acc[k].append(r[k])
    return {k: sum(v) / len(v) for k, v in acc.items()}


def hand_agreement(estimate, truths):
    """손 배정만 본 일치율 (부호만 비교). 손가락 번호는 무시."""
    n = len(estimate)
    if n == 0 or not truths:
        return 0.0
    rates = []
    for truth in truths:
        hit = sum(1 for e, t in zip(estimate, truth)
                  if e is not None and (e > 0) == (t > 0))
        rates.append(hit / n)
    return sum(rates) / len(rates)


def finger_only_rate(estimate, truths):
    """손이 맞은 음표만 모아 본 손가락 일치율 (|finger| 비교).

    손 배정 오류와 손가락 선택 오류를 분리해 보기 위한 보조 수치다.
    반환: (일치율, 분모가 된 음표 수)
    """
    hits = 0
    total = 0
    for truth in truths:
        for e, t in zip(estimate, truth):
            if e is None or (e > 0) != (t > 0):
                continue
            total += 1
            if abs(e) == abs(t):
                hits += 1
    return (hits / total if total else 0.0), total


def confusion(estimate, truths):
    """정답 손가락(|f|) × 추정 손가락(|f|) 혼동 행렬. 손이 맞은 음표만."""
    table = Counter()
    for truth in truths:
        for e, t in zip(estimate, truth):
            if e is None or (e > 0) != (t > 0):
                continue
            table[(abs(t), abs(e))] += 1
    return table


# ─────────────────────────────────────────────────────────────
# 출력
# ─────────────────────────────────────────────────────────────
def _width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in str(text))


def _pad(text, width):
    return str(text) + " " * max(0, width - _width(text))


COL = (34, 9, 9, 9, 22)
LINE = "-" * sum(COL)


def _row(*cells):
    out = ""
    for cell, width in zip(cells, COL):
        out += _pad(cell, width)
    print(out.rstrip())


def _pct(value):
    return f"{value * 100:.1f}%"


def evaluate_piece(piece, annotations, work_dir, quiet=True, detail=False,
                   show=0):
    """곡 하나를 평가하고 결과 dict 를 반환. 실패하면 None."""
    problem = check_alignment(annotations)
    if problem:
        print(f"  {piece}: 음표 대응 불가 — {problem}")
        return None

    base = annotations[0]
    keys = base.keys()
    truths = [a.fingers() for a in annotations]

    try:
        estimate_map, stats = run_engine(base, work_dir, quiet=quiet)
    except Exception as exc:
        print(f"  {piece}: 엔진 실행 실패 {type(exc).__name__}: {exc}")
        return None

    estimate = [estimate_map.get(k) for k in keys]
    missing = sum(1 for e in estimate if e is None)

    rates = match_rates(estimate, truths)
    ceiling = human_ceiling(truths)
    fo_rate, fo_total = finger_only_rate(estimate, truths)

    return {
        "piece": piece,
        "annotators": len(annotations),
        "n": len(keys),
        "missing": missing,
        "ambiguous": stats["ambiguous"],
        "substitutions": sum(a.substitutions for a in annotations),
        "hand_mismatch": sum(a.hand_mismatch for a in annotations),
        "rates": rates,
        "ceiling": ceiling,
        "hand": hand_agreement(estimate, truths),
        "finger_only": fo_rate,
        "finger_only_n": fo_total,
        "confusion": confusion(estimate, truths) if detail else None,
        "estimate": estimate,
        "truths": truths,
        "keys": keys,
        "show": show,
    }


def print_confusion(table):
    """손가락 혼동 행렬 출력 (행=정답, 열=추정)."""
    print("      추정→   " + "".join(f"{e:>7}" for e in range(1, 6)) + "    계")
    for t in range(1, 6):
        row_total = sum(table.get((t, e), 0) for e in range(1, 6))
        cells = ""
        for e in range(1, 6):
            v = table.get((t, e), 0)
            cells += f"{v:>7}" if v else "      ·"
        print(f"      정답 {t}" + cells + f"{row_total:>7}")
    col = "".join(f"{sum(table.get((t, e), 0) for t in range(1, 6)):>7}"
                  for e in range(1, 6))
    print("      계     " + col + f"{sum(table.values()):>7}")


def report(results):
    """곡별 표 + 전체 집계."""
    print("=" * sum(COL))
    print(" 운지 일치율 — PIG 지표 (Mgen / Mhigh / Msoft)")
    print("=" * sum(COL))
    _row("곡", "Mgen", "Mhigh", "Msoft", "음표 (주석자)")
    print(LINE)
    for r in results:
        rates = r["rates"]
        note = f"{r['n']} ({r['annotators']}명)"
        if r["missing"]:
            note += f" 유실 {r['missing']}"
        _row(r["piece"][:33], _pct(rates["Mgen"]), _pct(rates["Mhigh"]),
             _pct(rates["Msoft"]), note)
    print(LINE)

    # 집계 두 가지. micro = 음표 가중(곡 길이 반영), macro = 곡 평균.
    total_n = sum(r["n"] for r in results)
    micro = {k: sum(r["rates"][k] * r["n"] for r in results) / total_n
             for k in ("Mgen", "Mhigh", "Msoft")} if total_n else {}
    macro = {k: sum(r["rates"][k] for r in results) / len(results)
             for k in ("Mgen", "Mhigh", "Msoft")} if results else {}
    if micro:
        _row("전체 (음표 가중 micro)", _pct(micro["Mgen"]),
             _pct(micro["Mhigh"]), _pct(micro["Msoft"]), f"{total_n}음")
        _row("전체 (곡 평균 macro)", _pct(macro["Mgen"]),
             _pct(macro["Mhigh"]), _pct(macro["Msoft"]), f"{len(results)}곡")

    ceilings = [r["ceiling"] for r in results if r["ceiling"]]
    if ceilings:
        print(LINE)
        ch = {k: sum(c[k] for c in ceilings) / len(ceilings)
              for k in ("Mgen", "Mhigh", "Msoft")}
        _row("주석자 상호 일치 (사람 상한)", _pct(ch["Mgen"]),
             _pct(ch["Mhigh"]), _pct(ch["Msoft"]),
             f"{len(ceilings)}곡 (2명 이상)")
        if micro:
            _row("  상한 대비 달성률",
                 _pct(micro["Mgen"] / ch["Mgen"]) if ch["Mgen"] else "n/a",
                 _pct(micro["Mhigh"] / ch["Mhigh"]) if ch["Mhigh"] else "n/a",
                 _pct(micro["Msoft"] / ch["Msoft"]) if ch["Msoft"] else "n/a",
                 "")
    else:
        print(LINE)
        print(" 주석자가 곡마다 1명이므로 Mgen=Mhigh=Msoft 이고 사람 상한은")
        print(" 계산되지 않음. 여러 주석자가 필요하다 (PIG 데이터셋).")
    print(LINE)
    print()

    # 보조 수치
    print("[보조] 손 배정과 손가락 선택을 분리해 본 수치")
    print(LINE)
    hand_avg = sum(r["hand"] * r["n"] for r in results) / total_n if total_n else 0
    fo_num = sum(r["finger_only"] * r["finger_only_n"] for r in results)
    fo_den = sum(r["finger_only_n"] for r in results)
    _row("손 배정 일치율", _pct(hand_avg), "", "", f"{total_n}음")
    _row("손가락 일치율 (손 맞은 음표만)",
         _pct(fo_num / fo_den) if fo_den else "n/a", "", "",
         f"{fo_den}쌍")
    missing = sum(r["missing"] for r in results)
    ambiguous = sum(r["ambiguous"] for r in results)
    subs = sum(r["substitutions"] for r in results)
    hmm = sum(r["hand_mismatch"] for r in results)
    _row("엔진 미배정·유실 (불일치로 셈)", f"{missing}", "", "",
         _pct(missing / total_n) if total_n else "")
    _row("대응 모호 (동일 onset·pitch 중복)", f"{ambiguous}", "", "", "")
    _row("주석의 손가락 교체 표기 (첫 손가락 채점)", f"{subs}", "", "", "")
    _row("주석의 channel/부호 불일치", f"{hmm}", "", "", "")
    print(LINE)
    print()

    for r in results:
        if not r.get("show"):
            continue
        print(f"[대조] {r['piece']} — 불일치 음표 (최대 {r['show']}건)")
        print(LINE)
        shown = 0
        for key, est, truths in zip(r["keys"], r["estimate"],
                                    zip(*r["truths"])):
            if est is not None and est in truths:
                continue
            shown += 1
            if shown > r["show"]:
                continue
            onset, pitch = key
            hand = "R" if truths[0] > 0 else "L"
            answer = "/".join(str(abs(t)) for t in truths)
            got = "미배정" if est is None else str(abs(est))
            flip = "" if est is None or (est > 0) == (truths[0] > 0) \
                else "  (손 다름)"
            print(f"  {onset:>7}ms {hand} p{pitch:<4} 정답 {answer:<8}"
                  f"추정 {got}{flip}")
        if shown > r["show"]:
            print(f"  … 이하 {shown - r['show']}건 생략")
        print(f"  불일치 {shown} / {r['n']}")
        print(LINE)
        print()

    if any(r["confusion"] for r in results):
        merged = Counter()
        for r in results:
            if r["confusion"]:
                merged.update(r["confusion"])
        print("[상세] 손가락 혼동 행렬 (손이 맞은 음표만, 전곡 합계)")
        print_confusion(merged)
        print()

    return micro, macro


# ─────────────────────────────────────────────────────────────
# 입력 수집
# ─────────────────────────────────────────────────────────────
def collect_paths(args):
    """평가할 주석 파일 목록을 모은다."""
    paths = []
    for target in args.files:
        if os.path.isdir(target):
            paths.extend(glob.glob(os.path.join(target, "**", "*_fingering.txt"),
                                   recursive=True))
        else:
            paths.append(target)
    if args.pig_dir:
        # PIG 데이터셋은 FingeringFiles/ 아래에 곡별 파일을 둔다.
        # 루트를 줘도 되게 재귀 탐색한다.
        found = glob.glob(os.path.join(args.pig_dir, "**", "*_fingering.txt"),
                          recursive=True)
        if not found:
            print(f"PIG 주석 파일을 찾지 못함: {args.pig_dir}/**/*_fingering.txt")
        paths.extend(found)
    if not paths:
        paths = sorted(glob.glob(os.path.join(REF_DIR, "*_fingering.txt")))
        if not paths:
            print(f"기준 운지 파일이 없음: {REF_DIR}/*_fingering.txt")
            print("생성: python tools/make_fingering_ref.py")
            return None
        print(f"입력 없음 → 저장소 기준 운지 사용: {REF_DIR}")
        print("  (주석자 1명 · 교재 표준 운지. 피아니스트 데이터가 아님)")
        print()
    return sorted(set(paths))


USAGE_EPILOG = """\
PIG 데이터셋은 비영리·학술 용도로만 배포되며 재배포가 금지되어 저장소에
포함하지 않는다. 입수: https://beam.kisarazu.ac.jp/research/PianoFingeringDataset/

종료 코드: 0=측정 성공, 2=측정 실패 (일치율 자체로는 실패 판정하지 않음)"""


def main(argv):
    parser = argparse.ArgumentParser(
        description="운지 일치율 (Mgen/Mhigh/Msoft) 측정",
        epilog=USAGE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*",
                        help="PIG 주석 txt 또는 그 디렉터리")
    parser.add_argument("--pig-dir",
                        help="PIG 데이터셋 경로 (PianoFingeringDataset_v1.2)")
    parser.add_argument("--detail", action="store_true",
                        help="손가락 혼동 행렬 출력")
    parser.add_argument("--show", type=int, nargs="?", const=30, default=0,
                        metavar="N",
                        help="곡별 불일치 음표를 N건까지 나열 (기본 30)")
    parser.add_argument("--verbose", action="store_true",
                        help="엔진 로그를 숨기지 않음")
    parser.add_argument("--limit", type=int,
                        help="앞쪽 N곡만 (대용량 데이터셋 확인용)")
    parser.add_argument("--json", help="곡별 결과를 JSON 으로 저장")
    args = parser.parse_args(argv)

    paths = collect_paths(args)
    if paths is None:
        return 2

    groups, errors = group_by_piece(paths)
    for err in errors:
        print(f"  [형식 오류] {err}")
    if not groups:
        print("평가할 곡이 없음")
        return 2

    pieces = sorted(groups)
    if args.limit:
        pieces = pieces[:args.limit]

    work_dir = tempfile.mkdtemp(prefix="pig_match_")
    results = []
    try:
        for piece in pieces:
            r = evaluate_piece(piece, groups[piece], work_dir,
                               quiet=not args.verbose, detail=args.detail,
                               show=args.show)
            if r:
                results.append(r)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    if not results:
        print("측정에 성공한 곡이 없음")
        return 2

    micro, macro = report(results)

    print(" ※ 논문 보고값 (Nakamura 외, Information Sciences 517, 2020)")
    print("   피아니스트 상호 일치 : Mgen 71.6 / Mhigh 77.5 / Msoft 90.8")
    print("   논문 HMM 모델        : Mgen 64.5 / Mhigh 71.0 / Msoft 85.5")
    print("   (PIG 150곡 기준. 다른 곡으로 측정한 값과는 직접 비교할 수 없음)")
    print()

    if args.json:
        payload = []
        for r in results:
            payload.append({
                "piece": r["piece"], "annotators": r["annotators"],
                "notes": r["n"], "missing": r["missing"],
                "Mgen": r["rates"]["Mgen"], "Mhigh": r["rates"]["Mhigh"],
                "Msoft": r["rates"]["Msoft"],
                "ceiling": r["ceiling"],
                "hand": r["hand"], "finger_only": r["finger_only"],
            })
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"pieces": payload, "micro": micro, "macro": macro},
                      f, ensure_ascii=False, indent=2)
        print(f" 곡별 결과 저장: {args.json}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
