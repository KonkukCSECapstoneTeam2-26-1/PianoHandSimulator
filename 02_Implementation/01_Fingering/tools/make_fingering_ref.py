"""기준 운지(정답) 주석 생성기 — PIG 형식.

## 왜 필요한가

운지 일치율(Mgen/Mhigh/Msoft)은 **정답 운지**가 있어야 계산된다. 피아니스트
주석 데이터셋 PIG 는 비영리·학술 용도로만 배포되고 재배포가 금지되어 저장소에
넣을 수 없다(입수 경로는 `tools/pig_match.py` 문서 참조). 데이터셋 없이도 지표
코드가 동작하는지, 그리고 엔진이 **명백한 경우**에 교재 운지를 내는지는 확인할
수 있어야 한다.

그래서 기준 코퍼스(`assets/midi/reference/`) 중 **운지가 교재 수준에서 일의적인
5곡**에만 운지를 붙여 PIG 형식으로 내보낸다.

## 성격 — 과대 해석 금지

  · 주석자 **1명**(본 과제 작성자)이므로 Mgen = Mhigh = Msoft 이고,
    주석자 상호 일치율(사람 상한)은 계산되지 않는다.
  · 피아니스트 연주 기록이 아니라 **교재 표준 운지를 적어 넣은 것**이다.
    PIG 로 측정한 값과 같은 성격의 수치가 아니다.
  · 곡이 짧고 쉬우므로 일치율이 높게 나오는 것이 당연하다. 이 수치로
    "엔진이 사람과 X% 일치한다"고 말할 수 없다. 여기서 읽을 수 있는 것은
    **명백한 구간에서 교재 운지를 벗어나지 않는가** 뿐이다.

## 운지 근거

| 곡 | 운지 | 근거 |
|---|---|---|
| ref_01_five_finger | R 1-2-3-4-5 / L 5-4-3-2-1 | 고정 5지 포지션. 음역이 5음이므로 다른 배정이 없다 |
| ref_02_block_chords | R 1-3-5 / L 5-3-1 | 근음 위치 3화음(간격 7반음). 교재 기본형 |
| ref_03_alberti | L 5-1-3-1 / R 고정 5지 | 알베르티 베이스(도-솔-미-솔)의 표준 운지 |
| ref_06_position_shift | R 1-2-3-4-3-2 / L 5-4-3-2-3-4 | 각 포지션 내 5음 패턴 |
| ref_08_scale | 아래 SCALE_* 참조 | 다장조 2옥타브 음계 표준 운지 |
| ref_13_double_thirds | R 1-3 / 2-4 / 3-5, L 5-3 / 4-2 / 3-1 | 3도 겹음. 한 포지션 고정이라 운지가 유일 |
| ref_14_arpeggio_octave | R 1-2-3-5 / L 5-3-2-1 | 옥타브 아르페지오. 교재 기본형 |

ref_13·14 는 2026-12-06 에 추가했다 — 좁은 화음의 건너뛴 쌍 결함(달빛에서
악보 68.8% 대 엔진 35.3%)과 넓은 음형의 소지 바깥 선택을 기준 코퍼스에서 측정할
칸이 없어, 스윕이 그 개선을 보상하지 못했다 (지표 과제 16·23).

운지를 붙이지 않은 7곡(ref_04·05·07·09·10·11·12)은 페달·내성 유지·흑건 처리가
걸려 교재 운지가 하나로 정해지지 않는다. 임의로 하나를 골라 '정답'이라 부르면
지표가 그 선택을 측정하게 되므로 제외했다.

## 출력 형식

PIG fingering txt (공백 구분 8열). 파일명은 `<곡>-1_fingering.txt` 로,
`-1` 은 주석자 번호다.

    note_id onset_sec offset_sec spelled_pitch on_vel off_vel channel finger

실행: python tools/make_fingering_ref.py
출력: assets/fingering_ref/*.txt
측정: python tools/pig_match.py
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
OUT_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_ref")

#: 기준 코퍼스와 동일한 템포(120 BPM). 1 beat = 0.5 초.
SEC_PER_BEAT = 0.5

#: PIG 의 velocity 열. 실제 세기 정보가 아니므로 상수로 둔다
#: (PIG 변환 도구들도 기본값 64 를 쓴다).
VELOCITY = 64

#: 주석자 번호. 주석자가 한 명뿐이므로 1 고정.
ANNOTATOR = 1

#: 음높이 표기. 검은건반은 내림표로 적는다 (본 5곡의 조성 맥락에 맞다).
#: 표기는 가독성용이며 pig_match 가 MIDI 번호로 환산해 비교하므로
#: 지표 값에는 영향이 없다.
_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]


def spell(pitch):
    """MIDI 번호 -> 과학적 음높이 표기. 60 -> 'C4'."""
    return f"{_SPELL[pitch % 12]}{pitch // 12 - 1}"


class RefPiece:
    """운지가 붙은 음표를 모아 PIG 형식으로 쓴다."""

    def __init__(self, name, rationale):
        self.name = name
        self.rationale = rationale
        #: (onset_sec, offset_sec, pitch, hand, finger) — hand 1=Right, 0=Left
        self.notes = []

    def add(self, hand, start_beat, dur_beat, pitch, finger):
        """hand: 'R' | 'L' / finger: 1(엄지)~5, 부호 없이."""
        if not (1 <= finger <= 5):
            raise ValueError(f"{self.name}: 손가락 번호 범위 밖 {finger}")
        h = 1 if hand == "R" else 0
        self.notes.append((start_beat * SEC_PER_BEAT,
                           (start_beat + dur_beat) * SEC_PER_BEAT,
                           pitch, h, finger))

    def add_seq(self, hand, start_beat, step_beat, dur_beat, pitches, fingers):
        """같은 간격으로 늘어선 단선율 한 줄. pitches 와 fingers 는 길이가 같아야 한다."""
        if len(pitches) != len(fingers):
            raise ValueError(f"{self.name}: 음표 {len(pitches)}개 vs "
                             f"운지 {len(fingers)}개")
        for k, (pitch, finger) in enumerate(zip(pitches, fingers)):
            self.add(hand, start_beat + k * step_beat, dur_beat, pitch, finger)

    def write(self, out_dir):
        # PIG 는 온셋 순으로 정렬돼 있다. 동시 음표는 피치 순으로 둔다.
        notes = sorted(self.notes, key=lambda n: (n[0], n[2]))
        path = os.path.join(out_dir,
                            f"{self.name}-{ANNOTATOR}_fingering.txt")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"//Piece: {self.name}\n")
            f.write(f"//Fingering: {self.rationale}\n")
            f.write("//Source: tools/make_fingering_ref.py "
                    "(교재 표준 운지, 주석자 1명 — 피아니스트 데이터 아님)\n")
            f.write("//Format: note_id onset offset pitch on_vel off_vel "
                    "channel finger  (channel 0=right 1=left)\n")
            for i, (onset, offset, pitch, hand, finger) in enumerate(notes):
                channel = 0 if hand == 1 else 1
                signed = finger if hand == 1 else -finger
                f.write(f"{i} {onset:.6f} {offset:.6f} {spell(pitch)} "
                        f"{VELOCITY} {VELOCITY} {channel} {signed}\n")
        return path, len(notes)


# ─────────────────────────────────────────────────────────────
# 곡별 정의 — tools/make_reference_corpus.py 의 음표 구성을 그대로 따른다.
# 음표를 바꿀 때는 두 파일을 함께 고쳐야 한다 (test_pig_match 가 일치를 검사한다).
# ─────────────────────────────────────────────────────────────
def ref_01_five_finger():
    """고정 5지 포지션. 오른손 엄지=C4, 왼손 소지=C3 에 고정된다."""
    p = RefPiece("ref_01_five_finger", "고정 5지 포지션 R 1-2-3-4-5 / L 5-4-3-2-1")
    rh = [60, 62, 64, 65, 67, 65, 64, 62]
    lh = [48, 50, 52, 53, 55, 53, 52, 50]
    # 포지션이 고정이므로 운지는 음높이에서 바로 나온다 (C4=1 ... G4=5)
    rh_f = [1, 2, 3, 4, 5, 4, 3, 2]
    lh_f = [5, 4, 3, 2, 1, 2, 3, 4]
    t = 0.0
    for _ in range(4):
        p.add_seq("R", t, 0.5, 0.45, rh, rh_f)
        p.add_seq("L", t, 0.5, 0.45, lh, lh_f)
        t += 4.0
    return p


def ref_02_block_chords():
    """근음 위치 3화음 블록. 간격이 7반음이므로 1-3-5 (왼손 5-3-1)."""
    p = RefPiece("ref_02_block_chords", "근음 위치 3화음 R 1-3-5 / L 5-3-1")
    chords_r = [(60, 64, 67), (62, 65, 69), (64, 67, 71), (60, 64, 67)]
    chords_l = [(48, 52, 55), (50, 53, 57), (52, 55, 59), (48, 52, 55)]
    t = 0.0
    for i in range(6):
        for finger, pitch in zip((1, 3, 5), chords_r[i % len(chords_r)]):
            p.add("R", t, 0.9, pitch, finger)
        for finger, pitch in zip((5, 3, 1), chords_l[i % len(chords_l)]):
            p.add("L", t, 0.9, pitch, finger)
        t += 1.0
    return p


def ref_03_alberti():
    """알베르티 베이스 + 단선율. 왼손 도-솔-미-솔 = 5-1-3-1."""
    p = RefPiece("ref_03_alberti", "알베르티 L 5-1-3-1 / R 고정 5지(C4=1)")
    alberti = [48, 55, 52, 55]              # C3 G3 E3 G3
    alberti_f = [5, 1, 3, 1]
    melody = [67, 65, 64, 62, 60, 62, 64, 65]
    # 오른손은 C4~G4 안에서만 움직이므로 엄지를 C4 에 둔 고정 포지션
    position = {60: 1, 62: 2, 64: 3, 65: 4, 67: 5}
    t = 0.0
    for bar in range(6):
        for k in range(8):
            idx = k % 4
            p.add("L", t + k * 0.25, 0.22, alberti[idx], alberti_f[idx])
        for offset, pitch in ((0.0, melody[(bar * 2) % len(melody)]),
                              (1.0, melody[(bar * 2 + 1) % len(melody)])):
            p.add("R", t + offset, 0.95, pitch, position[pitch])
        t += 2.0
    return p


def ref_06_position_shift():
    """쉼표로 분리된 포지션 이동. 각 포지션 안의 패턴은 동일하다."""
    p = RefPiece("ref_06_position_shift",
                 "포지션 내 5음 패턴 R 1-2-3-4-3-2 / L 5-4-3-2-3-4")
    positions_r = [60, 67, 72, 65]
    positions_l = [48, 43, 36, 41]
    steps = [0, 2, 4, 5, 4, 2]
    # step 0,2,4,5 는 포지션의 1,2,3,4번째 음이다 — 손가락이 그대로 따라간다
    r_f = [1, 2, 3, 4, 3, 2]
    l_f = [5, 4, 3, 2, 3, 4]
    t = 0.0
    for i in range(6):
        base_r = positions_r[i % len(positions_r)]
        base_l = positions_l[i % len(positions_l)]
        p.add_seq("R", t, 0.25, 0.22, [base_r + s for s in steps], r_f)
        p.add_seq("L", t, 0.25, 0.22, [base_l + s for s in steps], l_f)
        t += 2.0
    return p


#: 다장조 2옥타브 음계 표준 운지 (상행 15음).
#: 오른손 1-2-3 / 1-2-3-4 로 엄지를 넘기고 마지막 C 에 5번.
SCALE_UP_R = [1, 2, 3, 1, 2, 3, 4, 1, 2, 3, 1, 2, 3, 4, 5]
#: 왼손은 5-4-3-2-1 로 내려온 뒤 3-2-1 / 4-3-2-1 로 넘긴다.
SCALE_UP_L = [5, 4, 3, 2, 1, 3, 2, 1, 4, 3, 2, 1, 3, 2, 1]


def ref_08_scale():
    """2옥타브 다장조 음계. 하행은 상행 운지를 역순으로 되짚는다."""
    p = RefPiece("ref_08_scale",
                 "다장조 2옥타브 표준 운지 (상행 R 1-2-3-1-2-3-4-1-2-3-1-2-3-4-5)")
    major = [0, 2, 4, 5, 7, 9, 11]
    up_r = [60 + 12 * o + st for o in range(2) for st in major] + [84]
    up_l = [36 + 12 * o + st for o in range(2) for st in major] + [60]
    # 상행 후 하행 — 꼭대기 음은 한 번만 (make_reference_corpus 와 동일)
    seq_r = up_r + up_r[-2::-1]
    seq_l = up_l + up_l[-2::-1]
    # 하행 운지 = 상행 운지(꼭대기 제외)의 역순. 같은 음에 같은 손가락이 온다.
    fin_r = SCALE_UP_R + SCALE_UP_R[-2::-1]
    fin_l = SCALE_UP_L + SCALE_UP_L[-2::-1]
    # 간격 0.25박 · 지속 0.22박 — make_reference_corpus.piece_scale 과 동일
    p.add_seq("R", 0.0, 0.25, 0.22, seq_r, fin_r)
    p.add_seq("L", 0.0, 0.25, 0.22, seq_l, fin_l)
    return p


def ref_13_double_thirds():
    """3도 겹음, 한 포지션 고정. 교재 운지는 1-3 / 2-4 / 3-5.

    좁은 화음(3~4반음)에서 **건너뛴 쌍**이 정답이라는 표본이다. 과제 23 —
    달빛 악보만으로는 64화음·2-4 18쌍뿐이라 임계값을 정할 수 없었다.
    손이 고정이므로 운지는 음높이에서 바로 나오고 다른 배정이 없다.
    """
    p = RefPiece("ref_13_double_thirds",
                 "3도 겹음 한 포지션 R 1-3 / 2-4 / 3-5, L 5-3 / 4-2 / 3-1")
    pairs_r = [(60, 64), (62, 65), (64, 67)]
    pairs_l = [(48, 52), (50, 53), (52, 55)]
    fing_r = [(1, 3), (2, 4), (3, 5)]
    fing_l = [(5, 3), (4, 2), (3, 1)]
    order = [0, 1, 2, 1, 0, 1, 2, 1]
    t = 0.0
    for _ in range(2):
        for k in order:
            for finger, pitch in zip(fing_r[k], pairs_r[k]):
                p.add("R", t, 0.45, pitch, finger)
            for finger, pitch in zip(fing_l[k], pairs_l[k]):
                p.add("L", t, 0.45, pitch, finger)
            t += 0.5
    return p


def ref_14_arpeggio_octave():
    """옥타브 아르페지오. 교재 운지 R 1-2-3-5 / L 5-3-2-1.

    넓은 음형에서 **소지가 바깥을 잡는다**는 표본이다. 과제 16 —
    `ref_06` 왼손 16.7% · `ref_08` 왼손 44.8% 가 어떤 기하 항으로도
    움직이지 않았고, 달빛 악보에는 소지 바깥 음형이 75음(사람 f5 27음)
    뿐이라 임계값을 정할 수 없었다.
    """
    p = RefPiece("ref_14_arpeggio_octave",
                 "다장조 아르페지오 R 1-2-3-5 / L 5-3-2-1")
    up_r, fr = [60, 64, 67, 72], [1, 2, 3, 5]
    up_l, fl = [36, 40, 43, 48], [5, 3, 2, 1]
    seq_r = list(zip(up_r, fr)) + list(zip(up_r, fr))[::-1][1:]
    seq_l = list(zip(up_l, fl)) + list(zip(up_l, fl))[::-1][1:]
    t = 0.0
    for _ in range(3):
        for pitch, finger in seq_r:
            p.add("R", t, 0.45, pitch, finger)
            t += 0.5
    t = 0.0
    for _ in range(3):
        for pitch, finger in seq_l:
            p.add("L", t, 0.45, pitch, finger)
            t += 0.5
    return p


PIECES = [ref_01_five_finger, ref_02_block_chords, ref_03_alberti,
          ref_06_position_shift, ref_08_scale,
          ref_13_double_thirds, ref_14_arpeggio_octave]


def build(out_dir=OUT_DIR):
    """모든 기준 운지 파일을 생성하고 [(경로, 음표수)] 를 반환."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for factory in PIECES:
        piece = factory()
        written.append(piece.write(out_dir))
    return written


def main():
    print("=" * 74)
    print(" 기준 운지(정답) 주석 생성 — PIG 형식")
    print("=" * 74)
    print(" 주석자 1명 · 교재 표준 운지. 피아니스트 데이터가 아님.")
    print(" 운지가 일의적인 7곡만 포함 (근거는 모듈 docstring 표 참조).")
    print()
    total = 0
    for path, count in build():
        print(f"  {os.path.basename(path):<44} {count:>5}음")
        total += count
    print(f"  {'합계':<44} {total:>5}음")
    print()
    print(f" 출력: {OUT_DIR}")
    print(" 측정: python tools/pig_match.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
