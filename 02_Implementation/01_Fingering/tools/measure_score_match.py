"""악보 정답 운지와 엔진 결과의 일치율 측정 (실제 MIDI 기준).

## `pig_match.py` 와 무엇이 다른가

둘 다 "사람이 적은 운지와 얼마나 같은가" 를 재지만 입력 경로가 다르다.

  pig_match.py           주석에서 **MIDI 를 합성**해 엔진에 넣는다. PIG 형식에
                         페달 열이 없으므로 합성 MIDI 에는 페달이 없다.
  measure_score_match.py 저장소의 **원곡 MIDI**(페달 포함)를 돌린 결과
                         `results/<곡>_polyphonic_result.json` 과 직접 비교한다.

드뷔시 '달빛' 처럼 페달이 운지를 좌우하는 곡은 두 수치가 다르다. 엔진이 실제로
그 곡을 어떻게 처리하는지 보려면 이쪽이 맞다. `pig_match.py` 쪽은 PIG 논문
수치와 성격을 맞추기 위한 경로다.

## 채점 규칙 (pig_match.py 와 동일)

  · **부호 있는 손가락**으로 비교한다 (오른손 +1~+5 / 왼손 -1~-5).
    손을 틀리면 손가락도 틀린 것으로 센다. 손만 따로 본 수치도 출력한다.
  · 손가락 치환 표기(`4_5` / 악보의 `45`)는 **첫 손가락**으로 채점한다.
    건반을 누른 손가락이 첫 번째이기 때문이다.
  · 분모는 **정답 운지가 붙은 음표 전체**다. 엔진이 버린 음표는 불일치로 센다.
  · 주석자가 1명이므로 Mgen = Mhigh = Msoft 이고 사람 상한은 계산되지 않는다.
    따라서 이 수치를 PIG 논문의 64.5% 와 나란히 놓고 읽을 수 없다.

## 함께 출력하는 것

일치율 하나만 보면 "어디가 어떻게 다른지" 를 알 수 없다. 그래서 같이 낸다.

  · 손 교차표 — 손 배정이 어긋난 음이 어디에 몰렸는가
  · 혼동 행렬 — 정답 N 번을 엔진이 몇 번으로 바꿨는가
  · 손가락 사용 분포 차이 — 엔진이 어느 손가락에 쏠렸는가
  · 정답 운지의 동시 같은손가락 충돌 — **추출 건전성 검사**. 0 이어야 한다.
    같은 손가락 집합을 무작위로 섞으면 수십 건이 나오므로, 0 은 추출이
    뒤섞이지 않았다는 독립 증거가 된다.

## 실행

    python tools/measure_score_match.py                      # deb_clai
    python tools/measure_score_match.py --name deb_clai --confusion

변경 전후를 비교할 때는 **순증감을 보지 말고** `--compare` 를 쓸 것.

    git show <커밋>:02_Implementation/01_Fingering/results/deb_clai_polyphonic_result.json > old.json
    python tools/measure_score_match.py --compare old.json

일치율이 43.6% -> 44.5% 로 올라도 운지가 바뀐 음이 171개면 59음 개선 ·
52음 악화일 수 있다. 그때 방향은 잡음과 구분되지 않는다(p = 0.28).
`--compare` 는 전이를 방향별로 세고 단측 이항검정 p 값을 함께 낸다.

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import collections
import json
import math
import os
import random
import sys
import unicodedata

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
SCORE_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_score")
RESULTS_DIR = os.path.join(FINGERING_DIR, "results")

SHUFFLE_TRIALS = 5


def _w(text):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in str(text))


def _pad(text, width):
    return str(text) + " " * max(0, width - _w(text))


def load_notemap(name):
    path = os.path.join(SCORE_DIR, f"{name}_notemap.json")
    if not os.path.exists(path):
        raise SystemExit(f"정답 운지가 없다: {path}\n"
                         f"  먼저 tools/import_score_fingering.py 를 돌릴 것")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_result(name):
    path = os.path.join(RESULTS_DIR, f"{name}_polyphonic_result.json")
    if not os.path.exists(path):
        raise SystemExit(f"엔진 결과가 없다: {path}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def midi_order(midi_path):
    """원곡 MIDI 의 note_on 을 (tick, pitch) 순으로 반환."""
    import mido
    mf = mido.MidiFile(midi_path)
    notes = []
    for ti, track in enumerate(mf.tracks):
        t = 0
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                notes.append((t, msg.note, ti))
    notes.sort()
    return notes


def map_to_result(notes, result):
    """MIDI 음표 index -> 결과 JSON index.

    엔진은 같은 MIDI 를 읽으므로 음표 수가 같고, (시각, 음높이) 순서가 같다.
    음높이가 한 개라도 어긋나면 대응을 신뢰할 수 없으므로 중단한다.
    """
    if len(notes) != len(result):
        raise SystemExit(f"음표 수가 다르다: MIDI {len(notes)} vs 결과 "
                         f"{len(result)} — 결과가 이 MIDI 로 생성된 것인지 확인")
    r_idx = sorted(range(len(result)),
                   key=lambda i: (result[i]["start_ms"], result[i]["pitch"]))
    m_idx = sorted(range(len(notes)), key=lambda i: (notes[i][0], notes[i][1]))
    bad = sum(1 for a, b in zip(r_idx, m_idx)
              if result[a]["pitch"] != notes[b][1])
    if bad:
        raise SystemExit(f"대응에서 음높이 불일치 {bad}건 — 중단")
    return {b: a for a, b in zip(r_idx, m_idx)}


def collisions(rows):
    """같은 온셋에서 같은 (손, 손가락) 이 서로 다른 건반에 쓰인 횟수."""
    by_on = collections.defaultdict(list)
    for r in rows:
        by_on[r["on"]].append(r)
    bad = 0
    for grp in by_on.values():
        seen = collections.defaultdict(set)
        for r in grp:
            seen[(r["hand"], r["finger"])].add(r["pitch"])
        bad += sum(1 for v in seen.values() if len(v) > 1)
    return bad


def compare(nmap, old, new, idx_old, idx_new):
    """두 결과를 정답에 대고 **음 단위**로 비교한다.

    순증감(43.6% -> 44.5%) 만 보면 개선인지 알 수 없다. 운지가 바뀐 음이
    171개인데 순증감이 +8 이면, 59음이 좋아지고 52음이 나빠진 것일 수 있다.
    그 경우 방향은 동전 던지기와 구분되지 않는다. 그래서 전이를 세고
    단측 이항검정 p 값을 함께 낸다.
    """
    fixed = broke = same_wrong = moved = tot = 0
    ok_old = ok_new = 0
    examples = {"fixed": [], "broke": []}
    for key, g in sorted(nmap["notes"].items(), key=lambda kv: int(kv[0])):
        mi = int(key)
        if mi not in idx_old or mi not in idx_new:
            continue
        gf = int(g["finger"][0]) * (1 if g["hand"] == "Right" else -1)
        o = old[idx_old[mi]]
        nw = new[idx_new[mi]]
        os_ = o["finger"] * (1 if o["hand"] == "Right" else -1)
        ns = nw["finger"] * (1 if nw["hand"] == "Right" else -1)
        tot += 1
        ok_old += 1 if os_ == gf else 0
        ok_new += 1 if ns == gf else 0
        if os_ == ns:
            continue
        moved += 1
        if os_ != gf and ns == gf:
            fixed += 1
            if len(examples["fixed"]) < 5:
                examples["fixed"].append((g["tick"], g["pitch"], gf, os_, ns))
        elif os_ == gf and ns != gf:
            broke += 1
            if len(examples["broke"]) < 5:
                examples["broke"].append((g["tick"], g["pitch"], gf, os_, ns))
        else:
            same_wrong += 1

    print("=" * 76)
    print(" 두 결과 비교 — 순증감이 아니라 방향별 개수")
    print("=" * 76)
    print(f" 채점 음표              {tot}")
    print(f" 이전 맞음              {ok_old:5d}  ({ok_old / tot * 100:.1f}%)")
    print(f" 이후 맞음              {ok_new:5d}  ({ok_new / tot * 100:.1f}%)")
    print("-" * 76)
    print(f" 운지가 바뀐 음         {moved:5d}  "
          f"(채점 음표의 {moved / tot * 100:.1f}%)")
    print(f"   틀림 -> 맞음         {fixed:5d}")
    print(f"   맞음 -> 틀림         {broke:5d}")
    print(f"   틀림 -> 틀림(다름)   {same_wrong:5d}")
    print(f"   순증감               {fixed - broke:+5d}")
    print("-" * 76)
    n, k = fixed + broke, fixed
    if n:
        pv = sum(math.comb(n, i) for i in range(k, n + 1)) / 2.0 ** n
        print(f" 방향이 결정된 {n}음 중 {k}음 개선 — 단측 이항검정 p = {pv:.4f}")
        if pv > 0.05:
            print(" → 방향이 잡음과 구분되지 않는다. 순증감을 개선으로 읽지 말 것")
    for kind, label in (("fixed", "좋아진 예"), ("broke", "나빠진 예")):
        if examples[kind]:
            print()
            print(f" {label} (tick, pitch, 정답, 이전, 이후)")
            for row in examples[kind]:
                print("   " + "  ".join(f"{v:>6}" for v in row))
    print()
    return dict(total=tot, old=ok_old, new=ok_new, moved=moved,
                fixed=fixed, broke=broke)


def uneven_compare(nmap, old, new, idx_old, idx_new):
    """화음 간격 배분을 **악보와 화음 단위로** 비교.

    총량(사람 14.9% / 전 10.4% / 후 17.9%)은 분포 지표다. 정답이 있으면
    화음마다 사람과 같은 판정이 나오는지를 세야 한다. 총량이 크게 움직여도
    화음 단위로는 제자리인 경우가 있다 (80.6% -> 79.1%, p = 0.75).
    """
    sys.path.insert(0, BASE_DIR)
    import measure_finger_balance as mfb

    groups = collections.defaultdict(list)
    for key, g in nmap["notes"].items():
        mi = int(key)
        if mi in idx_old and mi in idx_new:
            groups[(g["tick"], g["hand"])].append((mi, g))

    def judgeable(chord):
        return len([1 for a, b in zip(chord, chord[1:])
                    if b["finger"] != a["finger"]]) >= 2

    judged = 0
    tot = {"사람": 0, "이전": 0, "이후": 0}
    agree = {"이전": 0, "이후": 0}
    up = dn = 0
    for _key, mem in sorted(groups.items()):
        if len(mem) < 3:
            continue
        mem.sort(key=lambda t: t[1]["pitch"])
        sets = {
            "사람": [{"pitch": g["pitch"], "finger": int(g["finger"][0])}
                   for _mi, g in mem],
            "이전": [{"pitch": g["pitch"], "finger": old[idx_old[mi]]["finger"]}
                   for mi, g in mem],
            "이후": [{"pitch": g["pitch"], "finger": new[idx_new[mi]]["finger"]}
                   for mi, g in mem],
        }
        if not all(judgeable(v) for v in sets.values()):
            continue
        judged += 1
        h = mfb.uneven(sets["사람"])
        tot["사람"] += h
        verdict = {}
        for k in ("이전", "이후"):
            e = mfb.uneven(sets[k])
            tot[k] += e
            verdict[k] = (e == h)
            agree[k] += verdict[k]
        if not verdict["이전"] and verdict["이후"]:
            up += 1
        if verdict["이전"] and not verdict["이후"]:
            dn += 1

    if not judged:
        print(" 판정 가능한 화음이 없다 — 비교 생략")
        print()
        return None

    print("=" * 76)
    print(" 화음 간격 배분 — 악보와 화음 단위로 비교")
    print("=" * 76)
    print(f" 판정 가능한 화음  {judged}")
    print(" 총량 (분포 지표 · 이것으로 판단하지 말 것)")
    for k in ("사람", "이전", "이후"):
        print(f"   {k}   {tot[k]:3d}/{judged} = {tot[k] / judged * 100:5.1f}%")
    print("-" * 76)
    print(" 악보와 화음 단위 일치")
    for k in ("이전", "이후"):
        print(f"   {k}   {agree[k]:3d}/{judged} "
              f"= {agree[k] / judged * 100:5.1f}%")
    print("-" * 76)
    print(f" 악보와 일치하게 된 화음   {up}")
    print(f" 악보와 어긋나게 된 화음   {dn}")
    n, k = up + dn, up
    if n:
        pv = sum(math.comb(n, i) for i in range(k, n + 1)) / 2.0 ** n
        print(f" 방향이 결정된 {n}개 중 {k}개 개선 — 단측 이항검정 p = {pv:.4f}")
        if pv > 0.05:
            print(" → 잡음과 구분되지 않는다")
    print()
    return dict(judged=judged, agree_old=agree["이전"],
                agree_new=agree["이후"], up=up, down=dn)


def report(name, nmap, result, idx_map, show_confusion=True):
    tot = hand_ok = sign_ok = finger_ok = subs = 0
    conf = collections.Counter()
    hconf = collections.Counter()
    rows, erows = [], []
    for key, g in sorted(nmap["notes"].items(), key=lambda kv: int(kv[0])):
        mi = int(key)
        if mi not in idx_map:
            continue
        e = result[idx_map[mi]]
        gf = int(g["finger"][0])
        if len(g["finger"]) > 1:
            subs += 1
        gh, eh, ef = g["hand"], e["hand"], e["finger"]
        tot += 1
        hconf[(gh, eh)] += 1
        if gh == eh:
            hand_ok += 1
            conf[(gf, ef)] += 1
            if gf == ef:
                finger_ok += 1
        if gf * (1 if gh == "Right" else -1) == ef * (1 if eh == "Right" else -1):
            sign_ok += 1
        rows.append(dict(on=e["start_ms"], pitch=e["pitch"], hand=gh, finger=gf))
        erows.append(dict(on=e["start_ms"], pitch=e["pitch"], hand=eh, finger=ef))

    print("=" * 76)
    print(f" 악보 정답 운지 일치율 — {name} (실제 MIDI · 페달 포함)")
    print("=" * 76)
    if nmap.get("source"):
        print(f" 악보 출처: {nmap['source']}")
    print(f" 채점 음표 {tot} / 곡 전체 {len(result)}음 "
          f"({tot / len(result) * 100:.1f}% 에 정답 운지가 있음)")
    print(f" 치환 표기 {subs}건은 첫 손가락으로 채점")
    print("-" * 76)
    print(f" 부호 포함 일치 (손+손가락)      {sign_ok:5d}/{tot}  "
          f"= {sign_ok / tot * 100:5.1f}%   ← 주 지표")
    print(f" 손 일치                         {hand_ok:5d}/{tot}  "
          f"= {hand_ok / tot * 100:5.1f}%")
    print(f" 손 일치 음의 손가락 일치        {finger_ok:5d}/{hand_ok}  "
          f"= {finger_ok / hand_ok * 100:5.1f}%")
    print("-" * 76)

    print("\n 손 배정 교차표 (정답 → 엔진)")
    for k in sorted(hconf):
        flag = "" if k[0] == k[1] else "   ← 어긋남"
        print(f"   {_pad(k[0], 7)}→ {_pad(k[1], 7)} {hconf[k]:5d}{flag}")

    if show_confusion:
        print("\n 혼동 행렬 (손이 맞은 음만 · 행=정답, 열=엔진)")
        print("          " + "".join(f"{c:7d}" for c in range(1, 6))
              + "     합계   정확도")
        for r in range(1, 6):
            s = sum(conf[(r, c)] for c in range(1, 6))
            cells = "".join(f"{conf[(r, c)]:7d}" for c in range(1, 6))
            acc = conf[(r, r)] / s * 100 if s else 0.0
            print(f"   정답{r}  {cells}   {s:6d}   {acc:5.1f}%")

    print("\n 손가락 사용 분포")
    gcnt = collections.Counter()
    ecnt = collections.Counter()
    for r in range(1, 6):
        for c in range(1, 6):
            gcnt[r] += conf[(r, c)]
            ecnt[c] += conf[(r, c)]
    n = sum(gcnt.values()) or 1
    for f in range(1, 6):
        gp, ep = gcnt[f] / n * 100, ecnt[f] / n * 100
        mark = "  ←" if abs(ep - gp) >= 5.0 else ""
        print(f"   {f}번   정답 {gp:5.1f}%   엔진 {ep:5.1f}%   "
              f"({ep - gp:+5.1f}pp){mark}")

    print("\n 추출 건전성 — 정답 운지의 동시 같은손가락 충돌")
    gc = collisions(rows)
    ec = collisions(erows)
    shuffled = []
    rnd = random.Random(0)
    for _ in range(SHUFFLE_TRIALS):
        fs = [r["finger"] for r in rows]
        rnd.shuffle(fs)
        shuffled.append(collisions([dict(r, finger=f) for r, f in zip(rows, fs)]))
    print(f"   정답 운지            {gc}건  (0 이어야 한다)")
    print(f"   엔진 결과(같은 음)   {ec}건")
    print(f"   대조군(무작위 셔플)  {shuffled}")
    if gc == 0 and min(shuffled) > 5:
        print("   → 추출이 뒤섞이지 않았다는 독립 증거")
    print()
    return dict(total=tot, signed=sign_ok, hand=hand_ok, finger=finger_ok,
                collisions=gc, shuffled=shuffled)


def main(argv):
    ap = argparse.ArgumentParser(description="악보 정답 운지 일치율")
    ap.add_argument("--name", default="deb_clai")
    ap.add_argument("--no-confusion", action="store_true")
    ap.add_argument("--compare", metavar="OLD_RESULT.json",
                    help="이전 결과 JSON 과 음 단위로 비교 (방향별 개수 + p 값). "
                         "예: git show <커밋>:<경로> > old.json")
    ap.add_argument("--uneven-compare", metavar="OLD_RESULT.json",
                    help="화음 간격 배분을 악보와 화음 단위로 비교")
    args = ap.parse_args(argv)

    nmap = load_notemap(args.name)
    result = load_result(args.name)
    midi = os.path.join(FINGERING_DIR, "assets", "midi",
                        nmap.get("midi") or f"{args.name}.mid")
    notes = midi_order(midi)
    idx_map = map_to_result(notes, result)
    report(args.name, nmap, result, idx_map,
           show_confusion=not args.no_confusion)
    if args.compare:
        with open(args.compare, encoding="utf-8") as fh:
            old = json.load(fh)
        compare(nmap, old, result, map_to_result(notes, old), idx_map)
    if args.uneven_compare:
        with open(args.uneven_compare, encoding="utf-8") as fh:
            old = json.load(fh)
        uneven_compare(nmap, old, result, map_to_result(notes, old), idx_map)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
