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
import shared_constants                    # noqa: E402
import pig_match as pm                     # noqa: E402
import measure_score_match as msm          # noqa: E402
import measure_finger_balance as mfb        # noqa: E402

SKIP = {"test", "v2_test", "complex_test"}
#: 실곡 정답이 있는 곡
SCORE_PIECE = "deb_clai"
QUICK = ("deb_clai", "prelude-mi-mineur", "ref_06_position_shift")

#: 기준값 = 현재 shared_constants.py 의 값. 2026-12-06 에 d5 3->0 ·
#: bp 10->0 을 적용했다가 **되돌렸다** — 총합 일치율만 올랐고 정답
#: 약지 층이 30.2% -> 15.5% 로 무너졌다. 아래 "최저층" 절 참고.
BASE = dict(d3=0, d4=6, d5=3, bt=25, bp=10, am=24.0, tr=0.25, at=4.0)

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

#: 손 기준점 이동 비용(ANCHOR_MOVE_WEIGHT) 스윕.
#: 이 항은 운지에 의존하는 **첫 전이 항**이다 — 기존 wrist_move 는 음높이
#: 평균만 보므로 후보를 가르지 못했다. 근거는 shared_constants 의
#: ANCHOR_MOVE_THRESHOLD 주석.
STAGE_AM = (
    ("기준 am=0", BASE),
    ("am=1", dict(BASE, am=1.0)),
    ("am=2", dict(BASE, am=2.0)),
    ("am=4", dict(BASE, am=4.0)),
    ("am=6", dict(BASE, am=6.0)),
    ("am=8", dict(BASE, am=8.0)),
    ("am=12", dict(BASE, am=12.0)),
    ("am=20", dict(BASE, am=20.0)),
    ("am=40", dict(BASE, am=40.0)),
)

#: 기준점 가중치 x 엄지 교차 감면율 — 2차원.
#: 전면 감면(tr=1)은 음계를 지키지만 이득을 거의 다 버린다. 감면 없음(tr=0)은
#: 실곡을 크게 올리지만 ref_08_scale 을 깬다. 그 사이를 본다.
STAGE_AM2 = tuple(
    [("기준", BASE)]
    + [("am=%g tr=%g" % (am, tr), dict(BASE, am=am, tr=tr))
       for am in (4.0, 6.0, 12.0, 20.0)
       for tr in (0.0, 0.25, 0.5, 0.75)]
)

#: 임계값 x 가중치 — 임계 4.0 은 악보 측정에서 고른 값이고 스윕한 적이 없다.
STAGE_AT = tuple(
    [("기준", BASE)]
    + [("at=%g am=%g" % (at, am), dict(BASE, at=at, am=am, tr=0.25))
       for at in (3.0, 4.0, 5.0, 6.0, 7.0)
       for am in (12.0, 20.0)]
)

#: 같은 손가락 반복 벌점 x 기준점 가중치.
#: 기준점 비용이 B9 를 318 -> 371 로 올렸다. 손을 옮기지 않는 가장 싼 방법이
#: 손가락을 끌고 가는 것이기 때문이다. 반복 벌점을 올려 그 거래를 막는다.
STAGE_SF = tuple(
    [("기준 am=0", dict(BASE, am=0.0, tr=1.0, sf=60))]
    + [("sf=%d am=%g" % (sf, am), dict(BASE, sf=sf, am=am))
       for sf in (60, 90, 120, 180, 240)
       for am in (24.0,)]
)

#: 포지션 상태 — 머묾 보상(pr) x 이동 비용(pm). 띠는 2.0 고정.
#: **pr 이 보상이다.** 포지션 근처에 앉는 운지가 싸므로 손을 옮긴 뒤의 음들이
#: 실제로 싸진다. pm 만 있으면 벌점일 뿐이고, 그게 기존 ANCHOR_MOVE 의 한계였다.
STAGE_POS = tuple(
    [("기준 pos=0", dict(BASE, pr=0.0, pm=0.0))]
    + [("pr=%g pm=%g" % (pr, pm), dict(BASE, pr=pr, pm=pm))
       for pr in (0.0, 2.0, 4.0, 8.0)
       for pm in (0.0, 8.0, 16.0, 24.0)
       if not (pr == 0.0 and pm == 0.0)]
)

#: 포지션 띠 폭 — 대조군 체류는 ±1.0 에서 날카롭지만 실곡은 얕다(중앙 2.1반음).
STAGE_PB = tuple(
    [("기준 pos=0", dict(BASE, pr=0.0, pm=0.0))]
    + [("띠=%g" % pb, dict(BASE, pb=pb, pr=4.0, pm=16.0))
       for pb in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0)]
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


#: 연속 손 모양(ss) x 약지 벌점(d4) 2차원.
#:
#: 한쪽만 움직이면 과거와 같은 층별 교환이 반복된다. 사람은 약지·소지 벌점을
#: 엔진보다 더 지불하므로(1,152 대 1,065점) 벌점이 과대해 보이지만, "왜 감수
#: 하는가" 를 재는 항이 없으면 벌점만 내린 2026-12-06 시도처럼 소지가 정답
#: 자리와 오답 자리에 똑같이 뿌려진다. ss 가 그 이유 쪽이다.
#: 근거: shared_constants.SEQ_SHAPE_WEIGHT 주석
STAGE_SS = (
    ("기준 ss=0", BASE),
) + tuple(
    ("ss=%g d4=%g" % (ss, d4), dict(BASE, ss=ss, d4=d4))
    for ss in (1.0, 2.0, 3.0, 4.0, 6.0)
    for d4 in (6,)
)

#: 손 모양 계열 x 포화된 연결 항. 절제·증폭 감사(13 §11.6)의 처방을 시험한다.
#:
#: 감사 결과: 손 모양(화음)은 조건이 19.2% 의 음에 닿는데 결정권은 3.0% 다
#: (6.4배 눌림). 반면 기준점 이동은 31.7% 를 쥐고 증폭해도 20.7% 로 포화다.
#: 눌린 항을 올리는 실험은 두 번 실패했으므로(d5 인하 7da4d9f · ss 6d96ed1),
#: 이번에는 **비율**을 바꾼다 — 손 모양을 올리고 연결 항을 함께 내린다.
#:
#: d4/d5 는 올리지 않는다. 약한 손가락 '벌점'이므로 올리면 악보에서 멀어진다 —
#: 사람은 약지·소지를 엔진보다 더 쓴다(808음에서 1,152 대 1,065점).
STAGE_HS = (
    ("기준", BASE),
    ("hs=2", dict(BASE, hs=2.0)),
    ("hs=4", dict(BASE, hs=4.0)),
    ("hs=8", dict(BASE, hs=8.0)),
    ("am=16", dict(BASE, am=16.0)),
    ("am=8", dict(BASE, am=8.0)),
    ("sf=30", dict(BASE, sf=30)),
    ("hs=2 am=16", dict(BASE, hs=2.0, am=16.0)),
    ("hs=4 am=16", dict(BASE, hs=4.0, am=16.0)),
    ("hs=4 am=8", dict(BASE, hs=4.0, am=8.0)),
    ("hs=8 am=16", dict(BASE, hs=8.0, am=16.0)),
    ("hs=4 sf=30", dict(BASE, hs=4.0, sf=30)),
    ("hs=4 am=16 sf=30", dict(BASE, hs=4.0, am=16.0, sf=30)),
    ("hs=4 am=16 ss=2", dict(BASE, hs=4.0, am=16.0, ss=2.0)),
)

#: 손 모양 **공식** x 가중치. 가중치만 올리는 실험은 전부 기각됐다(22 §7.6) —
#: 절대 편차 합산이 "모두 조금씩 벌어진" 운지를 싸게 만들어서, 키우면 그
#: 오지정이 증폭된다. 공식을 바꾸고 그 공식에 맞는 가중치를 찾는다.
#: 크기가 공식마다 다르다 — 3음 화음에서 max 는 sum 의 약 1/3 이다.
#: 연속 항 + 허용폭. 화음 쪽은 기준(sum) 으로 두고 연속만 본다.
#: 허용폭이 있으면 음계 걸음(편차 0.05~0.19)이 공짜가 되므로, 6d96ed1 에서
#: ref_08_scale 오른손 100% 를 깬 원인(작은 편차에도 비용이 붙던 것)이 사라진다.
STAGE_SSH = (
    ("기준", BASE),
) + tuple(
    ("ss=%g tol=%g" % (ss, tol),
     dict(BASE, form="hinge", ss=ss, tol=tol, hs=1.0))
    for tol in (1.0,)
    for ss in (16.0,)
) + tuple(
    ("ss=16 d4=%g d5=%g" % (d4, d5),
     dict(BASE, form="hinge", ss=16.0, tol=1.0, d4=d4, d5=d5))
    for d4, d5 in ((4, 3), (3, 3), (6, 2), (4, 2), (3, 1))
)


#: 화음 손 모양 x 포화된 연결 항. 2026-12-06 측정의 처방이다.
#:
#: 근거: 달빛 838음에서 **화음(동시) 2-3 쌍이 악보 4.5% 대 엔진 10.3%** 로
#: 2.3배다(손 배정 일치 808음에서도 4.5% 대 10.4%). 선율(연속) 쪽은
#: ss=16 적용으로 14.1% 대 15.1% 까지 맞췄으나 화음은 움직이지 않았다 —
#: 22 §7.7 에 적어둔 그대로다. 절제 감사에서 손 모양(화음)의 결정권이
#: 3.0% 뿐이라 가중치 1.0 으로는 사정거리가 없다.
#:
#: 기존 STAGE_HS 와 조건이 다르다: 그 14개 기각은 공식이 sum·d4=6 이던
#: 시절이고, 지금은 hinge·d4=4·ss=16 이다. hinge 는 허용폭 안을 공짜로
#: 두므로 "모두 조금씩 벌어진" 운지를 싸게 만들던 sum 의 결함이 없다.
#: 크기도 작아졌으니 가중치는 더 올려야 한다.
BASE_NOW = dict(BASE, d4=4, ss=16.0, tol=1.0, form="hinge", hs=1.0)

STAGE_HS2 = (
    ("기준 hinge hs=1", BASE_NOW),
    ("hs=2", dict(BASE_NOW, hs=2.0)),
    ("hs=4", dict(BASE_NOW, hs=4.0)),
    ("hs=8", dict(BASE_NOW, hs=8.0)),
    ("hs=16", dict(BASE_NOW, hs=16.0)),
    ("hs=32", dict(BASE_NOW, hs=32.0)),
    ("am=16", dict(BASE_NOW, am=16.0)),
    ("hs=4 am=16", dict(BASE_NOW, hs=4.0, am=16.0)),
    ("hs=8 am=16", dict(BASE_NOW, hs=8.0, am=16.0)),
    ("hs=16 am=16", dict(BASE_NOW, hs=16.0, am=16.0)),
    ("hs=8 am=12", dict(BASE_NOW, hs=8.0, am=12.0)),
    ("hs=16 am=12", dict(BASE_NOW, hs=16.0, am=12.0)),
)


#: 중지 축 — 2026-12-06 재시험. 예전 기각(22 §7.3: 최저층 30.2->27.6% ·
#: 간격 +11.9pp)은 sum 공식 · d4=6 · ss=0 시절이다. 지금은 hinge · d4=4 ·
#: ss=16 이고 최저층이 40.5% · 간격 8.05% 로 기준 자체가 다르다.
#:
#: 근거: 달빛 838음을 화음/선율로 쪼개 보면 중지 과용이 **양쪽 같은 방향**이다
#: (화음 15.2% 대 20.1% · 선율 19.2% 대 23.2%). 검지는 양쪽 모자라고
#: (21.5 대 17.6 · 26.5 대 23.9), 약지는 양쪽 이미 맞다(17.0 대 17.8 ·
#: 11.0 대 12.0). d2 = d3 = 0 이라 검지와 중지를 가르는 항이 하나도 없다.
#: 2-4 쌍 부족(-7.3pp)의 원인은 약지 회피가 아니라 중지 대체였다.
STAGE_D3 = (
    ("기준 d3=0", BASE_NOW),
    ("d3=1", dict(BASE_NOW, d3=1)),
    ("d3=2", dict(BASE_NOW, d3=2)),
    ("d3=3", dict(BASE_NOW, d3=3)),
    ("d3=1 d5=2", dict(BASE_NOW, d3=1, d5=2)),
    ("d3=2 d5=2", dict(BASE_NOW, d3=2, d5=2)),
    ("d3=2 d5=1", dict(BASE_NOW, d3=2, d5=1)),
    ("d3=1 d4=3", dict(BASE_NOW, d3=1, d4=3)),
    ("d3=2 d4=3", dict(BASE_NOW, d3=2, d4=3)),
    ("d3=2 hs=2", dict(BASE_NOW, d3=2, hs=2.0)),
    ("d3=2 hs=4", dict(BASE_NOW, d3=2, hs=4.0)),
)


#: 화음 내 약한 손가락 벌점 배율. 2026-12-06 측정의 처방이다.
#:
#: 근거: 좁은 화음(0~4반음)에서 한 칸 건너뛴 쌍(1-3·2-4·3-5)이 악보 68.7%
#: 대 엔진 28.6% 다. 허용폭 1.0 에서 이 셋의 손 모양 비용이 모두 0 으로
#: 동점이라, 실제로 가르는 것은 FINGER_DIFFICULTY(1-3 0점 / 3-5 3점 /
#: 2-4 4점)다. 전역 인하는 23개 설정 전부 기각됐으므로(22 §7.8) 선율
#: 서열은 유지하고 화음에서만 완화한다.
#: 자세한 근거: shared_constants.CHORD_DIFFICULTY_SCALE 주석
STAGE_CDS = (
    ("기준 cds=1", BASE_NOW),
    ("cds=0.75", dict(BASE_NOW, cds=0.75)),
    ("cds=0.5", dict(BASE_NOW, cds=0.5)),
    ("cds=0.25", dict(BASE_NOW, cds=0.25)),
    ("cds=0", dict(BASE_NOW, cds=0.0)),
    ("cds=0.5 hs=2", dict(BASE_NOW, cds=0.5, hs=2.0)),
    ("cds=0.25 hs=2", dict(BASE_NOW, cds=0.25, hs=2.0)),
    ("cds=0 hs=2", dict(BASE_NOW, cds=0.0, hs=2.0)),
    ("cds=0.25 hs=4", dict(BASE_NOW, cds=0.25, hs=4.0)),
    ("cds=0.5 tol=2", dict(BASE_NOW, cds=0.5, tol=2.0)),
    ("cds=0.25 tol=2", dict(BASE_NOW, cds=0.25, tol=2.0)),
    ("cds=0.25 d5=2", dict(BASE_NOW, cds=0.25, d5=2)),
)


#: 화음 허용폭 — 연속 항과 분리해 내린다. 2026-12-06 측정의 처방이다.
#: 근거: shared_constants.CHORD_SHAPE_TOLERANCE 주석. 허용폭 1.0 이 좁은
#: 화음에서 건너뛴 쌍의 서열(3-5 0.23 / 1-3 0.86 / 2-4 0.94)을 동점으로
#: 뭉갠다. tol 을 올리는 쪽(2.0)은 이미 악화로 확인됐다(22 §7.9.2).
STAGE_CTOL = (
    ("기준 ctol=1", BASE_NOW),
) + tuple(
    ("ctol=%g" % t, dict(BASE_NOW, ctol=t))
    for t in (0.9, 0.8, 0.7, 0.6, 0.5, 0.25, 0.0)
) + tuple(
    ("ctol=%g hs=%g" % (t, hs), dict(BASE_NOW, ctol=t, hs=hs))
    for t in (0.5, 0.0)
    for hs in (2.0, 4.0)
) + (
    ("ctol=0 hs=8", dict(BASE_NOW, ctol=0.0, hs=8.0)),
    ("ctol=0 form=max hs=2", dict(BASE_NOW, ctol=0.0, form="max", hs=2.0)),
)


#: 과제 18 — 연속 손 모양(ss) x 기준점 이동(am) 2차원.
#:
#: 근거: 절제 감사에서 기준점 이동이 단독으로 운지 31.7% 를 결정하고
#: 증폭해도 20.7% 로 포화다(13 §11.2). 두 항은 같은 결정을 놓고 다툰다 —
#: ss 는 "손 모양을 유지하라", am 은 "손을 옮기지 마라" 다. am 단독 인하는
#: 이미 악화로 확인됐다(am=16 에서 최저손 16.7->10.3% · 왼손 -6.9pp,
#: 22 §7.8.2). 비율을 바꿔 보는 것이 남은 축이다.
#: 첫 행은 **반드시 적용값**이어야 한다 — sweep() 은 첫 설정을 판정
#: 기준으로 쓴다. 2026-12-06 에 이것을 빼서 ss=8 am=24 가 기준이 되어
#: 모든 판정이 어긋났다.
STAGE_SSAM = (
    ("기준 ss=16 am=24", BASE_NOW),
) + tuple(
    ("ss=%g am=%g" % (ss, am), dict(BASE_NOW, ss=ss, am=am))
    for am in (24.0, 18.0, 12.0)
    for ss in (8.0, 16.0, 24.0, 32.0)
    if not (ss == 16.0 and am == 24.0)
)


STAGE_FORM = (
    ("기준 sum hs=1", BASE),
) + tuple(
    ("max hs=%g" % hs, dict(BASE, form="max", hs=hs))
    for hs in (1.0, 2.0, 4.0, 8.0)
) + tuple(
    ("hinge hs=%g" % hs, dict(BASE, form="hinge", hs=hs))
    for hs in (1.0, 2.0, 4.0, 8.0)
) + tuple(
    ("maxhinge hs=%g" % hs, dict(BASE, form="maxhinge", hs=hs))
    for hs in (2.0, 4.0, 8.0, 16.0)
)

def apply_cfg(cfg):
    engine.FINGER_DIFFICULTY[3] = cfg["d3"]
    engine.FINGER_DIFFICULTY[4] = cfg.get("d4", 6)
    engine.FINGER_DIFFICULTY[5] = cfg["d5"]
    engine.BLACK_KEY_THUMB_PENALTY = cfg["bt"]
    engine.BLACK_KEY_PINKY_PENALTY = cfg["bp"]
    engine.ANCHOR_MOVE_WEIGHT = cfg.get("am", 0.0)
    engine.ANCHOR_THUMB_RELIEF = cfg.get("tr", 1.0)
    engine.ANCHOR_MOVE_THRESHOLD = cfg.get(
        "at", shared_constants.ANCHOR_MOVE_THRESHOLD)
    engine.SAME_FINGER_REPEAT_PENALTY = cfg.get(
        "sf", shared_constants.SAME_FINGER_REPEAT_PENALTY)
    engine.POSITION_BAND = cfg.get(
        "pb", shared_constants.POSITION_BAND)
    engine.POSITION_REACH_WEIGHT = cfg.get(
        "pr", shared_constants.POSITION_REACH_WEIGHT)
    engine.POSITION_MOVE_WEIGHT = cfg.get(
        "pm", shared_constants.POSITION_MOVE_WEIGHT)
    engine.SEQ_SHAPE_WEIGHT = cfg.get(
        "ss", shared_constants.SEQ_SHAPE_WEIGHT)
    engine.HAND_SHAPE_PENALTY = cfg.get(
        "hs", shared_constants.HAND_SHAPE_PENALTY)
    engine.HAND_SHAPE_FORM = cfg.get(
        "form", shared_constants.HAND_SHAPE_FORM)
    engine.HAND_SHAPE_TOLERANCE = cfg.get(
        "tol", shared_constants.HAND_SHAPE_TOLERANCE)
    engine.CHORD_DIFFICULTY_SCALE = cfg.get(
        "cds", shared_constants.CHORD_DIFFICULTY_SCALE)
    engine.CHORD_SHAPE_TOLERANCE = cfg.get(
        "ctol", shared_constants.CHORD_SHAPE_TOLERANCE)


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


def _num(value):
    """지표 반환값에서 개수만 꺼낸다 (숫자 / 튜플 / 딕트 모두 대응)."""
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, dict):
        for k in ("count", "repeated", "total", "n"):
            if k in value:
                return value[k]
        return sum(v for v in value.values() if isinstance(v, (int, float)))
    if isinstance(value, (tuple, list)) and value:
        return _num(value[0])
    return 0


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
               chords=0, uneven=0, b9=0, b9b=0, failed=[])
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
        # B9 / B9b — 같은 손가락으로 다른 건반 (전체 / 쉼표 뒤)
        agg["b9"] += _num(M.single_note_runs(chords))
        agg["b9b"] += _num(M.single_note_runs_after_rest(chords))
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
    """기준 코퍼스 Mgen — (전체, 최저손, 곡x손 표).

    **'최저손' 이 총량보다 중요하다.** 2026-12-06 에 ref_08_scale 에서
    오른손 72.4% -> 100.0%, 왼손 72.4% -> 44.8% 로 바뀌었는데 Mgen 총량은
    42/58 -> 42/58 로 정확히 같았다. 손별로 쪼개지 않으면 못 본다.
    최저층(정답 손가락별)과 같은 이유다.
    """
    apply_cfg(cfg)
    paths = sorted(glob.glob(os.path.join(REF_FINGERING_DIR,
                                          "*_fingering.txt")))
    if not paths:
        return None, None, {}
    groups, _err = pm.group_by_piece(paths)
    sub = os.path.join(work, "ref")
    shutil.rmtree(sub, ignore_errors=True)
    os.makedirs(sub, exist_ok=True)
    num = den = 0
    hands = {}
    for piece in sorted(groups):
        with contextlib.redirect_stdout(io.StringIO()):
            r = pm.evaluate_piece(piece, groups[piece], sub, quiet=True)
        if not r:
            continue
        num += r["rates"]["Mgen"] * r["n"]
        den += r["n"]
        for h in ("R", "L"):
            v = r["rates"].get("Mgen_" + h)
            if v is not None and r["rates"].get("n_" + h):
                hands[(piece, h)] = v
    hfloor = min(hands.values()) if hands else None
    lefts = [v for (p, h), v in hands.items() if h == "L"]
    lmean = (sum(lefts) / len(lefts)) if lefts else None
    return (num / den if den else None), hfloor, hands, lmean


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
    base_am = engine.ANCHOR_MOVE_WEIGHT
    base_tr = engine.ANCHOR_THUMB_RELIEF
    base_at = engine.ANCHOR_MOVE_THRESHOLD
    base_sf = engine.SAME_FINGER_REPEAT_PENALTY
    base_pb = engine.POSITION_BAND
    base_ss = engine.SEQ_SHAPE_WEIGHT
    base_hs = engine.HAND_SHAPE_PENALTY
    base_form = engine.HAND_SHAPE_FORM
    base_tol = engine.HAND_SHAPE_TOLERANCE
    base_pr = engine.POSITION_REACH_WEIGHT
    base_pm = engine.POSITION_MOVE_WEIGHT
    rows = []
    print("=" * 142)
    print(f" 손가락 가중치 스윕 — {len(files)}곡 · 실곡 정답 {SCORE_PIECE}")
    print("=" * 142)
    print(_pad("설정", 12) + _pad("d3", 5) + _pad("d4", 5)
          + _pad("d5", 5) + _pad("흑엄", 6)
          + _pad("흑소", 6) + _pad("기준점", 8) + _pad("감면", 6)
          + _pad("임계", 6) + _pad("반복", 6)
          + _pad("띠", 5) + _pad("머묾", 6) + _pad("이동", 6)
          + _pad("손모양", 7) + _pad("화음모양", 9) + _pad("공식", 10) + _pad("허용", 6)
          + _pad("음표", 8) + _pad("하드", 6)
          + _pad("B14", 8) + _pad("B9", 7)
          + _pad("Mgen", 8) + _pad("최저손", 9) + _pad("왼손", 8)
          + _pad("실곡", 8)
          + _pad("편차", 8) + _pad("간격", 8)
          + _pad("최저층", 9) + "판정")
    print("-" * 142)
    try:
        base = None
        for label, cfg in configs:
            agg = run_corpus(cfg, files, work)
            mgen, hfloor, hands, lmean = run_ref_mgen(cfg, work)
            sm, worst, tot, floor, layers = score_match(
                agg["score_path"], nmap, notes_midi)
            if base is None:
                base = dict(notes=agg["notes"], mgen=mgen, sm=sm, hands=hands,
                            hfloor=hfloor, lmean=lmean,
                            split=agg["split"], worst=worst, floor=floor,
                            b9=agg["b9"],
                            uneven=agg["uneven"] / max(agg["chords"], 1))
            flags = []
            if agg["hard"]:
                flags.append("하드위반")
            if agg["notes"] < base["notes"]:
                flags.append(f"유실+{base['notes'] - agg['notes']}")
            if mgen is not None and base["mgen"] is not None \
                    and mgen < base["mgen"] - 1e-9:
                flags.append(f"(Mgen{(mgen - base['mgen']) * 100:+.1f}pp)")
            # 기준 코퍼스는 **칸별**로 본다. 총량 Mgen 하락을 타협 불가
            # 조건으로 쓰면 이 프로젝트의 원칙(총량으로 판단하지 않는다 —
            # 지표 과제 12)을 스스로 어긴다. 2026-12-06 의 d3 시험에서
            # 총량 -1.7pp 가 전부 ref_02_block_chords 한 칸(L -11.1 ·
            # R -16.7)에서 나왔고 나머지 8칸은 ±0.0 이었다. 총량만 보면
            # '전반적 악화' 로 읽히지만 실제로는 한 음형의 교재 운지가
            # 깨진 것이다. 어느 칸이 깨졌는지를 말해야 원인을 찾을 수 있다.
            if hands and base.get("hands"):
                drop = sorted(
                    ((k, base["hands"][k] - v) for k, v in hands.items()
                     if k in base["hands"] and v < base["hands"][k] - 1e-9),
                    key=lambda x: -x[1])
                if drop:
                    flags.append("칸퇴행 " + " ".join(
                        "%s%s-%.1f" % (k[0].replace("ref_", "").split("_")[0],
                                       k[1], d * 100)
                        for k, d in drop[:3])
                        + (" +%d칸" % (len(drop) - 3) if len(drop) > 3 else ""))
            if agg["split"] > base["split"]:
                flags.append(f"B14+{agg['split'] - base['split']}")
            if agg["b9"] > base["b9"]:
                flags.append(f"B9+{agg['b9'] - base['b9']}")
            unev = agg["uneven"] / max(agg["chords"], 1)
            if unev > base["uneven"] + 1e-9:
                flags.append(f"간격+{(unev - base['uneven']) * 100:.2f}pp")
            if floor < base["floor"] - 1e-9:
                flags.append(f"최저층-{(base['floor'] - floor) * 100:.1f}pp")
            if hfloor is not None and base["hfloor"] is not None \
                    and hfloor < base["hfloor"] - 1e-9:
                flags.append(
                    f"최저손-{(base['hfloor'] - hfloor) * 100:.1f}pp")
            if lmean is not None and base["lmean"] is not None \
                    and lmean < base["lmean"] - 1e-9:
                flags.append(
                    f"왼손-{(base['lmean'] - lmean) * 100:.1f}pp")
            if sm > base["sm"] + 1e-9:
                # 순증감이다. 개선의 증거가 아니다 — 아래 안내문 참고
                flags.append(f"(실곡{(sm - base['sm']) * 100:+.1f}pp)")
            print(_pad(label, 12) + _pad(cfg["d3"], 5)
                  + _pad(cfg.get("d4", 6), 5) + _pad(cfg["d5"], 5)
                  + _pad(cfg["bt"], 6) + _pad(cfg["bp"], 6)
                  + _pad(cfg.get("am", 0.0), 8)
                  + _pad(cfg.get("tr", 1.0), 6)
                  + _pad(cfg.get("at", 4.0), 6)
                  + _pad(cfg.get("sf", 60), 6)
                  + _pad(cfg.get("pb", 2.0), 5)
                  + _pad(cfg.get("pr", 0.0), 6)
                  + _pad(cfg.get("pm", 0.0), 6)
                  + _pad(cfg.get("ss", 0.0), 7)
                  + _pad(cfg.get("hs", 1.0), 9)
                  + _pad(cfg.get("form", "sum"), 10)
                  + _pad(cfg.get("tol", 1.0), 6)
                  + _pad(agg["notes"], 8) + _pad(agg["hard"], 6)
                  + _pad(agg["split"], 8)
                  + _pad(agg["b9"], 7)
                  + _pad(f"{mgen * 100:.1f}%" if mgen else "—", 8)
                  + _pad(f"{hfloor * 100:.1f}%"
                         if hfloor is not None else "—", 9)
                  + _pad(f"{lmean * 100:.1f}%"
                         if lmean is not None else "—", 8)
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
        engine.ANCHOR_MOVE_WEIGHT = base_am
        engine.ANCHOR_THUMB_RELIEF = base_tr
        engine.ANCHOR_MOVE_THRESHOLD = base_at
        engine.SAME_FINGER_REPEAT_PENALTY = base_sf
        engine.POSITION_BAND = base_pb
        engine.POSITION_REACH_WEIGHT = base_pr
        engine.POSITION_MOVE_WEIGHT = base_pm
        engine.SEQ_SHAPE_WEIGHT = base_ss
        engine.HAND_SHAPE_PENALTY = base_hs
        engine.HAND_SHAPE_FORM = base_form
        engine.HAND_SHAPE_TOLERANCE = base_tol
        shutil.rmtree(work, ignore_errors=True)
    print("-" * 142)
    print(" 하드 0 · 유실 없음 · 칸퇴행 없음 · B14 악화 없음 은 타협 불가 조건이다.")
    print(" ※ 기준 코퍼스는 총량(Mgen)이 아니라 **칸별**로 본다 — 총량을")
    print("   조건으로 쓰면 과제 12(총량으로 판단하지 않는다)를 스스로 어긴다.")
    print("   2026-12-06 d3 시험에서 총량 -1.7pp 가 전부 ref_02 한 칸에서")
    print("   나왔고 나머지 8칸은 ±0.0 이었다. 'Mgen' 열은 참고값이다.")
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
    ap.add_argument("--stage",
                    choices=("1d", "grid", "d4", "am", "am2", "at", "sf",
                             "pos", "pb", "ss", "hs", "form", "ssh", "hs2", "d3b", "cds", "ctol", "ssam"),
                    default="1d")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args(argv)

    files = midi_files(quick=args.quick)
    if not files:
        print("MIDI 를 찾지 못함")
        return 2
    nmap = msm.load_notemap(SCORE_PIECE)
    notes_midi = msm.midi_order(os.path.join(MIDI_DIR, nmap["midi"]))
    configs = ({"1d": STAGE_1D, "d4": STAGE_D4, "am": STAGE_AM,
                "am2": STAGE_AM2, "at": STAGE_AT, "sf": STAGE_SF,
                "pos": STAGE_POS, "pb": STAGE_PB,
                "ss": STAGE_SS, "hs": STAGE_HS,
                "form": STAGE_FORM,
                "ssh": STAGE_SSH,
                "hs2": STAGE_HS2,
                "d3b": STAGE_D3,
                "cds": STAGE_CDS,
                "ctol": STAGE_CTOL,
                "ssam": STAGE_SSAM}
               .get(args.stage) or grid_configs())
    sweep(configs, files, nmap, notes_midi)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
