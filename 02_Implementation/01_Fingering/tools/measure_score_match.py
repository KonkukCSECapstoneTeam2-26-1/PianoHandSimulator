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

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import collections
import json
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
    args = ap.parse_args(argv)

    nmap = load_notemap(args.name)
    result = load_result(args.name)
    midi = os.path.join(FINGERING_DIR, "assets", "midi",
                        nmap.get("midi") or f"{args.name}.mid")
    notes = midi_order(midi)
    idx_map = map_to_result(notes, result)
    report(args.name, nmap, result, idx_map,
           show_confusion=not args.no_confusion)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
