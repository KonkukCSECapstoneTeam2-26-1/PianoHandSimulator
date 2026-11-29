"""트랙 이름 기반 손 배정 힌트 검증 테스트.

`_detect_hand_from_track_name` 이 트랙 이름에서 왼손/오른손을 읽는다.
실곡 측정에서 이 함수가 손 배정을 틀리게 만드는 경우가 둘 확인되었다
(01_Design/15_Piano_Track_Selection.md 4.2.4).

  (1) 양쪽 단어가 함께 있을 때 — `Bass and Lead` 는 bass(왼손)와 lead(오른손)를
      모두 가지는데, 왼손을 먼저 검사하므로 조용히 왼손이 되었다.
      이 트랙 하나(200음, 음역 68~90)가 nds-mkds-titlescreen 선율 유실 36건의
      전부였다.

  (2) 한 글자 L/R — 게임 MIDI 의 `Marinba-R`/`Marinba-L` 같은 표기는 피아노의
      손이 아니라 스테레오 채널 쌍이다. `Light Bell-L`(음역 84~88)이 왼손으로
      배정되는 오류가 났다.

둘 다 `None`(불명확) 으로 돌려 음역 기반 동적 분리에 맡기는 것이 맞다.
온전한 단어(`Piano left` / `Piano right`)는 그대로 손으로 읽어야 한다 —
기준 코퍼스 전곡이 이 표기를 쓰므로, 여기가 깨지면 기준선이 무너진다.

실행: python tests/test_hand_hint.py
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(BASE_DIR, "../v5_polyphonic")))

import piano_fingering_engine as engine  # noqa: E402

LEFT, RIGHT, NONE = 0, 1, None
LABEL = {LEFT: "왼손", RIGHT: "오른손", NONE: "불명확"}

# (트랙 이름, 기대 힌트, 설명)
CASES = [
    # 온전한 단어 — 손으로 읽어야 한다 (기준 코퍼스가 쓰는 표기)
    ("Piano left", LEFT, "기준 코퍼스 표기"),
    ("Piano right", RIGHT, "기준 코퍼스 표기"),
    ("Left_Guitar", LEFT, "온전한 단어 + 구분자"),
    ("Right_Guitar", RIGHT, "온전한 단어 + 구분자"),
    ("LH", LEFT, "약어"),
    ("RH", RIGHT, "약어"),
    ("Treble", RIGHT, "음역 표현"),
    ("Bass", LEFT, "음역 표현"),
    ("Sine_Lead", RIGHT, "lead = 선율"),
    ("Melody", RIGHT, "melody = 선율"),

    # (1) 양쪽 단어가 함께 → 불명확
    ("Bass and Lead", NONE, "실곡 결함 사례 — 양쪽 단어"),
    ("Left Hand Melody", NONE, "양쪽 단어"),
    ("bass lead", NONE, "양쪽 단어 (소문자)"),

    # (2) 한 글자 L/R → 손으로 읽지 않는다 (스테레오 채널 표기)
    ("Marinba-L", NONE, "실곡 결함 사례 — 스테레오 쌍"),
    ("Marinba-R", NONE, "실곡 결함 사례 — 스테레오 쌍"),
    ("Light Bell-L", NONE, "실곡 결함 사례 — 음역 84~88"),
    ("L_Harmonica", NONE, "실곡 결함 사례 — 스테레오 쌍"),
    ("R_Harmonica", NONE, "실곡 결함 사례 — 스테레오 쌍"),

    # 힌트 없음
    ("", NONE, "빈 이름"),
    ("Nintendo DS", NONE, "관련 단어 없음"),
    ("Standard Kit", NONE, "관련 단어 없음"),
    ("Electric Bass Fingered", LEFT, "bass 는 유효 — 음역도 26~54 로 맞음"),
]


def main():
    print("=" * 78)
    print(" 트랙 이름 손 힌트 검증")
    print("=" * 78)
    print(f"{'트랙 이름':<26}{'결과':>8}{'기대':>8}  설명")
    print("-" * 78)

    failures = []
    for name, want, note in CASES:
        got = engine._detect_hand_from_track_name(name)
        ok = got == want
        mark = "OK  " if ok else "FAIL"
        print(f"{mark} {name[:24]!r:<24}{LABEL[got]:>8}{LABEL[want]:>8}  {note}")
        if not ok:
            failures.append(f"{name!r}: {LABEL[got]} (기대 {LABEL[want]})")

    print("-" * 78)
    print(f"케이스 {len(CASES)}건 · FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
