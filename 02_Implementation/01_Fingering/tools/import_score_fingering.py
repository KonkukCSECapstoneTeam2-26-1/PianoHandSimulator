"""운지가 적힌 악보 PDF -> 정답 운지 주석 추출.

## 무엇을 하는가

MuseScore 가 내보낸 **벡터** PDF 에서 노트헤드와 운지 숫자를 좌표로 읽어,
저장소의 MIDI 음표에 손가락을 붙인다. 결과는 두 가지로 쓴다.

  · PIG 형식 txt      — `tools/pig_match.py --pig-dir` 로 Mgen/Mhigh/Msoft 측정
  · notemap JSON      — `tools/measure_score_match.py` 로 **실제 MIDI**(페달 포함)
                        결과와 비교

왜 둘이냐면, PIG 형식에는 페달 열이 없어서 pig_match 는 페달 없는 합성 MIDI 를
쓴다. 드뷔시처럼 페달이 운지를 좌우하는 곡은 두 수치가 다를 수밖에 없다.

## 음높이를 악보에서 읽지 않는다

조표·임시표·옥타브 기호를 해석하는 것이 OMR 에서 가장 틀리기 쉬운 부분이다.
그래서 **음높이는 MIDI 에서 가져오고, 악보는 (순서 · 오선 위 높이 · 손 ·
운지)만 공급한다.** 악보의 음도(diatonic step)와 MIDI 음높이를 반음 2개까지
허용해 정렬하므로, 임시표를 한 글자도 읽지 않아도 대응이 결정된다.

## 좌표 규칙 (MuseScore / Leland 폰트)

  · 음악 글리프는 Leland, 크기 20 -> 오선 한 칸 = 20/4 = 5.0pt, 한 음도 = 2.5pt
  · 글리프 origin 이 기준점이다. 노트헤드는 머리 중심, 음자리표는 기준선
      gClef origin = 아래에서 2번째 선(G4) / fClef origin = 위에서 2번째 선(F3)
    두 음자리표가 같은 보표에서도 서로 다른 선을 가리키므로, 보표를 묶기 전에
    **가운데 선(L3) 기준으로 정규화**해야 한다. 이것을 빼먹으면 한 보표가 둘로
    쪼개진다.
      L3 의 음도: 높은음자리표 B4 / 낮은음자리표 **D3**
    (D3 를 C3 로 잘못 넣으면 베이스 전체가 한 음도 낮게 읽힌다. 실제로 그
     버그를 냈고, '자연음 - MIDI' 차이 분포에서 -1 반음이 482건 쌓여 드러났다)
  · 운지 숫자는 Edwin-Roman 8pt. **스팬 단위**로 읽어야 한다 — `45` 는 손가락
    치환(4 로 누르고 5 로 바꿔쥐기)이고, 문자 단위로 읽으면 4 와 5 가 서로 다른
    음의 운지로 흩어진다. PIG 의 `4_5` 와 같은 뜻이라 첫 손가락으로 채점한다.
  · 10pt `+` 는 페달 **해제** 표시이고 운지가 아니다. 크기로 걸러진다.

## 운지를 어느 음에 붙이는가

같은 x 열의 운지 숫자와 노트헤드를 **각각 y 로 정렬해 순서대로** 짝짓는다.
개수가 정확히 맞는 열만 쓰고, 안 맞는 열은 버린다(정확도 우선).

타당성은 짐작이 아니라 측정으로 확인한다 — 화음 열에서 음높이가 올라갈 때
손가락 번호가 오른손은 커지고 왼손은 작아져야 한다(엄지가 오른손은 낮은 음,
왼손은 높은 음 쪽). `--report` 가 이 비율을 출력한다.

## 실행

    python tools/import_score_fingering.py --pdf <악보.pdf> --midi <같은곡.mid> \
        --name deb_clai --report

`--report` 없이 돌리면 파일만 쓴다. Windows 콘솔(cp949)에서는
`PYTHONIOENCODING=utf-8` 을 지정할 것.

## 한계

  · MuseScore 벡터 PDF 전용이다. 스캔 이미지는 읽지 못한다(글리프가 없다).
  · 악보와 MIDI 가 같은 편곡이어야 한다. 다르면 정렬률이 떨어지고,
    `--report` 의 '대응된 MIDI 음' 비율로 바로 드러난다.
  · 아르페지오는 악보에서 화음 하나로 그려지고 MIDI 에서는 쪼개져 있어
    1:N 로 대응시킨다. 그 경우 한 화음의 운지가 여러 온셋에 걸린다.
"""
import argparse
import collections
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
SCORE_DIR = os.path.join(FINGERING_DIR, "assets", "fingering_score")

# ── 악보 좌표 상수 ───────────────────────────────────────────────────────
NOTEHEADS = {"", "", ""}   # whole / half / black
GCLEF, FCLEF = "", ""
SPACE = 5.0                  # 오선 한 칸 (Leland size 20)
STEP = SPACE / 2.0           # 한 음도
#: 음자리표 origin -> 가운데 선(L3). 아래쪽이 + 방향
CLEF_TO_MID = {GCLEF: -SPACE, FCLEF: +SPACE}
#: L3 의 음도 index (C4 = 0). 높은음자리표 B4 = 6 / 낮은음자리표 D3 = -6
CLEF_MID_STEP = {GCLEF: 6, FCLEF: -6}

SYSTEM_GAP = 85.0            # 이보다 벌어지면 다른 시스템
CHORD_X_TOL = 4.5            # 같은 화음으로 볼 x 오차
FING_X_TOL = 3.5             # 같은 운지 열로 볼 x 오차
FING_X_MAX = 6.0             # 운지와 노트헤드 열의 최대 x 거리

STEP_LETTER = "CDEFGAB"
NAT_SEMI = {0: 0, 1: 2, 2: 4, 3: 5, 4: 7, 5: 9, 6: 11}
#: 음도 -> 올림/내림 표기 (PIG 는 철자된 음높이를 쓴다)
FLAT_SPELL = {0: "C", 1: "Db", 2: "D", 3: "Eb", 4: "E", 5: "F",
              6: "Gb", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}

# ── 정렬 비용 ────────────────────────────────────────────────────────────
GAP_COST = 3.0
SUB_TOL = 2                  # 자연음과 MIDI 음의 허용 반음차 (임시표 흡수)
SUB_COST = 3.0
EVENT_SKIP = 4.0
MERGE_PEN = 0.5
MAX_MERGE_PDF = 2            # 화음 안 2도가 x 로 갈라진 경우
MAX_MERGE_MIDI = 8           # 아르페지오
ARP_TICK_TOL = 200


def natural_midi(step):
    octv, within = divmod(step, 7)
    return 60 + 12 * octv + NAT_SEMI[within]


def step_name(step):
    octv, within = divmod(step, 7)
    return f"{STEP_LETTER[within]}{4 + octv}"


def spell(pitch):
    return f"{FLAT_SPELL[pitch % 12]}{pitch // 12 - 1}"


# ── 1. PDF 읽기 ──────────────────────────────────────────────────────────
def read_pdf(path):
    """-> (heads, fings, clefs). 운지는 스팬 단위."""
    import fitz
    doc = fitz.open(path)
    heads, fings, clefs = [], [], []
    for pi in range(doc.page_count):
        for block in doc[pi].get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    font, size = span["font"], round(span["size"], 2)
                    text = "".join(c["c"] for c in span["chars"])
                    if font == "Edwin-Roman" and abs(size - 8.0) < 0.01:
                        core = text.strip().rstrip("-")
                        if core and all(ch in "12345" for ch in core):
                            c0 = span["chars"][0]
                            fings.append(dict(page=pi + 1, x=c0["origin"][0],
                                              y=c0["origin"][1], text=core))
                        continue
                    for c in span["chars"]:
                        item = dict(page=pi + 1, ch=c["c"], size=size,
                                    x=c["origin"][0], y=c["origin"][1])
                        if c["c"] in NOTEHEADS:
                            heads.append(item)
                        elif c["c"] in (GCLEF, FCLEF) and size >= 15:
                            item["mid"] = item["y"] + CLEF_TO_MID[c["c"]]
                            clefs.append(item)
    doc.close()
    if not clefs:
        raise SystemExit("음자리표를 찾지 못했다 — MuseScore 벡터 PDF 인지 확인할 것")
    return heads, fings, clefs


def build_staves(clefs):
    """가운데 선 기준으로 음자리표를 묶어 보표를 만든다."""
    by_page = collections.defaultdict(list)
    for c in clefs:
        by_page[c["page"]].append(c)
    out = []
    for page in sorted(by_page):
        cs = sorted(by_page[page], key=lambda c: c["mid"])
        cur = [cs[0]]
        for c in cs[1:]:
            if c["mid"] - cur[-1]["mid"] > SPACE * 1.2:
                out.append((page, cur))
                cur = []
            cur.append(c)
        out.append((page, cur))
    staves = [dict(page=p, mid_y=sum(c["mid"] for c in g) / len(g),
                   clefs=sorted((c["x"], c["ch"]) for c in g))
              for p, g in out]
    staves.sort(key=lambda s: (s["page"], s["mid_y"]))
    for i, s in enumerate(staves):
        s["idx"] = i
    return staves


def clef_at(staff, x):
    """해당 x 를 지배하는 음자리표 (중간 음자리표 변경 처리)."""
    ch = staff["clefs"][0][1]
    for cx, cc in staff["clefs"]:
        if cx <= x + 1.0:
            ch = cc
        else:
            break
    return ch


def assign_staff(staves, items):
    by_page = collections.defaultdict(list)
    for s in staves:
        by_page[s["page"]].append(s)
    for it in items:
        it["staff"] = min(by_page[it["page"]],
                          key=lambda s: abs(s["mid_y"] - it["y"]))["idx"]


def mark_systems(staves, *groups):
    """보표를 시스템으로 묶고 하단 보표(= 왼손 기본)를 표시한다."""
    sys_of, cur, prev = {}, 0, None
    for s in staves:
        if prev is not None and (s["page"] != prev["page"]
                                 or s["mid_y"] - prev["mid_y"] > SYSTEM_GAP):
            cur += 1
        sys_of[s["idx"]] = cur
        prev = s
    lower = {}
    for sy in set(sys_of.values()):
        lower[sy] = max(i for i, v in sys_of.items() if v == sy)
    for items in groups:
        for it in items:
            it["sys"] = sys_of[it["staff"]]
            it["lower"] = (it["staff"] == lower[it["sys"]])
    return sys_of, lower


def decode_heads(staves, heads):
    """중복 그리기를 지우고 음도를 계산한다."""
    seen, out = set(), []
    for h in sorted(heads, key=lambda h: (h["page"], h["staff"], h["x"], h["y"])):
        key = (h["staff"], round(h["x"], 1), round(h["y"], 1))
        if key in seen:
            continue
        seen.add(key)
        staff = staves[h["staff"]]
        delta = (staff["mid_y"] - h["y"]) / STEP
        h["step"] = CLEF_MID_STEP[clef_at(staff, h["x"])] + int(round(delta))
        h["grid_off"] = abs(delta - round(delta))
        out.append(h)
    return out


# ── 2. 운지 붙이기 ──────────────────────────────────────────────────────
def _columns(items, tol):
    if not items:
        return []
    items = sorted(items, key=lambda it: it["x"])
    out, cur = [], [items[0]]
    for it in items[1:]:
        if it["x"] - cur[-1]["x"] > tol:
            out.append(cur)
            cur = []
        cur.append(it)
    out.append(cur)
    return out


def attach_fingers(heads, fings):
    """같은 x 열을 y 순서로 짝짓는다. 개수가 맞는 열만 쓴다."""
    stat = collections.Counter()
    heads_by = collections.defaultdict(list)
    fings_by = collections.defaultdict(list)
    for h in heads:
        heads_by[(h["sys"], h["staff"])].append(h)
    for f in fings:
        fings_by[(f["sys"], f["staff"])].append(f)
    sys_staves = collections.defaultdict(set)
    for sy, st in list(heads_by) + list(fings_by):
        sys_staves[sy].add(st)
    cols = {k: _columns(v, CHORD_X_TOL) for k, v in heads_by.items()}

    for (sy, st), flist in sorted(fings_by.items()):
        for fcol in _columns(flist, FING_X_TOL):
            fx = sum(f["x"] for f in fcol) / len(fcol)
            fy = sum(f["y"] for f in fcol) / len(fcol)
            best = None
            # 시스템 내 두 보표 모두 후보 (보표 사이에 찍힌 운지)
            for st2 in sorted(sys_staves[sy]):
                for col in cols.get((sy, st2), []):
                    cx = sum(h["x"] for h in col) / len(col)
                    cy = sum(h["y"] for h in col) / len(col)
                    if abs(cx - fx) > FING_X_MAX:
                        continue
                    key = (round(abs(cx - fx), 1), abs(cy - fy))
                    if best is None or key < best[0]:
                        best = (key, col, st2)
            if best is None:
                stat["열매칭실패"] += len(fcol)
                continue
            _, col, st2 = best
            if st2 != st:
                stat["교차보표"] += 1
            hs = sorted(col, key=lambda h: h["y"])
            fs = sorted(fcol, key=lambda f: f["y"])
            if len(hs) != len(fs):
                stat["개수불일치열"] += 1
                stat[f"  불일치 운지{len(fs)}/음{len(hs)}"] += 1
                continue
            stat["개수일치열"] += 1
            for h, f in zip(hs, fs):
                if "finger" in h:
                    stat["중복배정"] += 1
                    continue
                h["finger"] = f["text"]
                stat["배정"] += 1
    return stat


def chord_monotonicity(heads):
    """화음 열에서 음높이 상승 대비 손가락 번호 추이. 배정 타당성 검사."""
    cnt = collections.Counter()
    groups = collections.defaultdict(list)
    for h in heads:
        if "finger" in h:
            groups[(h["staff"], round(h["x"], 1))].append(h)
    for grp in groups.values():
        if len(grp) < 2:
            continue
        grp.sort(key=lambda h: h["step"])
        fs = [int(h["finger"][0]) for h in grp]
        hand = "왼손" if grp[0]["lower"] else "오른손"
        if all(a < b for a, b in zip(fs, fs[1:])):
            kind = "증가"
        elif all(a > b for a, b in zip(fs, fs[1:])):
            kind = "감소"
        else:
            kind = "혼재"
        cnt[(hand, kind)] += 1
    return cnt


# ── 3. MIDI 와 정렬 ─────────────────────────────────────────────────────
def read_midi(path):
    """-> (notes, events, onsets, midifile).

    notes = [(onset_tick, pitch, track, offset_tick)] — 소리가 꺼지는 시점까지
    읽는다. PIG 형식의 offset 열에 원곡의 실제 길이를 쓰기 위한 것이다. 임의값
    (예: 다음 온셋까지)을 쓰면 합성 MIDI 의 음 길이가 원곡과 달라져
    `required_hold` 가 바뀌고, 그만큼 측정이 원곡에서 멀어진다.
    """
    import mido
    mf = mido.MidiFile(path)
    notes = []
    for ti, track in enumerate(mf.tracks):
        t = 0
        pending = collections.defaultdict(list)
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                pending[msg.note].append(len(notes))
                notes.append([t, msg.note, ti, None])
            elif (msg.type == "note_off"
                  or (msg.type == "note_on" and msg.velocity == 0)):
                if pending[msg.note]:
                    notes[pending[msg.note].pop(0)][3] = t
        for idxs in pending.values():           # note_off 가 없는 음
            for k in idxs:
                notes[k][3] = t
    notes = [tuple(n) for n in notes]
    notes.sort()
    by_onset = collections.defaultdict(list)
    for idx, (t, p, ti, _off) in enumerate(notes):
        by_onset[t].append((p, ti, idx))
    onsets = sorted(by_onset)
    return notes, [by_onset[t] for t in onsets], onsets, mf


def _inner(score_vals, midi_vals):
    """음도열 <-> 음높이열 최소 비용 정렬 + 대응 쌍."""
    n, m = len(score_vals), len(midi_vals)
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0] = D[i - 1][0] + GAP_COST
    for j in range(1, m + 1):
        D[0][j] = D[0][j - 1] + GAP_COST
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            c = 0.0 if abs(score_vals[i - 1] - midi_vals[j - 1]) <= SUB_TOL \
                else SUB_COST
            D[i][j] = min(D[i - 1][j - 1] + c,
                          D[i - 1][j] + GAP_COST, D[i][j - 1] + GAP_COST)
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        c = 0.0 if abs(score_vals[i - 1] - midi_vals[j - 1]) <= SUB_TOL \
            else SUB_COST
        if abs(D[i][j] - (D[i - 1][j - 1] + c)) < 1e-9:
            if c == 0.0:
                pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif abs(D[i][j] - (D[i - 1][j] + GAP_COST)) < 1e-9:
            i -= 1
        else:
            j -= 1
    return D[n][m], pairs[::-1]


def align(pdf_events, midi_events, onsets):
    """악보 이벤트 열과 MIDI 온셋 열을 정렬한다.

    전이: 1:1 / 2:1(화음 안 2도 분리) / 1:N(아르페지오) / 한쪽 건너뜀(타이).
    """
    N, M = len(pdf_events), len(midi_events)
    pmax, mmax = [], []
    for i in range(N):
        k = 1
        while (k < MAX_MERGE_PDF and i + k < N
               and pdf_events[i + k][0]["sys"] == pdf_events[i][0]["sys"]
               and pdf_events[i + k][0]["x"] - pdf_events[i][-1]["x"] <= 8.0):
            k += 1
        pmax.append(k)
    for j in range(M):
        k = 1
        while (k < MAX_MERGE_MIDI and j + k < M
               and onsets[j + k] - onsets[j] <= ARP_TICK_TOL):
            k += 1
        mmax.append(k)

    def pflat(i, k):
        hs = [h for e in pdf_events[i:i + k] for h in e]
        hs.sort(key=lambda h: -natural_midi(h["step"]))
        return hs

    def mflat(j, k):
        ns = [n for e in midi_events[j:j + k] for n in e]
        ns.sort(key=lambda n: -n[0])
        return ns

    INF = float("inf")
    D = [[INF] * (M + 1) for _ in range(N + 1)]
    B = [[None] * (M + 1) for _ in range(N + 1)]
    D[0][0] = 0.0
    for i in range(N + 1):
        for j in range(M + 1):
            base = D[i][j]
            if base == INF:
                continue
            if i < N:
                c = base + EVENT_SKIP + GAP_COST * (len(pdf_events[i]) - 1)
                if c < D[i + 1][j]:
                    D[i + 1][j], B[i + 1][j] = c, (1, 0, None)
            if j < M:
                c = base + EVENT_SKIP + GAP_COST * (len(midi_events[j]) - 1)
                if c < D[i][j + 1]:
                    D[i][j + 1], B[i][j + 1] = c, (0, 1, None)
            if i >= N or j >= M:
                continue
            for kp in range(1, pmax[i] + 1):
                hs = pflat(i, kp)
                sv = [natural_midi(h["step"]) for h in hs]
                for km in range(1, mmax[j] + 1):
                    ns = mflat(j, km)
                    cost, pr = _inner(sv, [n[0] for n in ns])
                    c = base + cost + MERGE_PEN * (kp - 1 + km - 1)
                    if c < D[i + kp][j + km]:
                        D[i + kp][j + km] = c
                        B[i + kp][j + km] = (kp, km,
                                             [(hs[a], ns[b]) for a, b in pr])
    out, i, j = [], N, M
    stat = collections.Counter()
    while i > 0 or j > 0:
        back = B[i][j]
        if back is None:
            stat["정렬막힘"] += 1
            break
        kp, km, pr = back
        if pr is None:
            stat["악보건너뜀" if kp else "MIDI건너뜀"] += 1
        else:
            out.extend(pr)
            stat[f"{kp}:{km}"] += 1
        i -= kp
        j -= km
    return out[::-1], stat


# ── 4. 출력 ─────────────────────────────────────────────────────────────
def build_truth(pairs, notes, mf):
    """-> {midi_index: dict(finger, hand, onset_s, offset_s, pitch)}"""
    import mido
    # tick -> 초 (템포 변화 반영)
    tempo, t, abs_s = 500000, 0, {}
    merged = mido.merge_tracks(mf.tracks)
    sec = 0.0
    for msg in merged:
        t += msg.time
        sec += mido.tick2second(msg.time, mf.ticks_per_beat, tempo)
        if msg.type == "set_tempo":
            tempo = msg.tempo
        abs_s[t] = sec
    ticks = sorted(abs_s)

    def tick_sec(tick):
        import bisect
        k = bisect.bisect_left(ticks, tick)
        if k < len(ticks) and ticks[k] == tick:
            return abs_s[tick]
        lo = ticks[max(0, k - 1)]
        return abs_s[lo] + mido.tick2second(tick - lo, mf.ticks_per_beat, tempo)

    truth = {}
    for head, note in pairs:
        if "finger" not in head:
            continue
        pitch, _track, idx = note
        tick, _p, _ti, off_tick = notes[idx]
        truth[idx] = dict(finger=head["finger"],
                          hand="Left" if head["lower"] else "Right",
                          pitch=pitch, onset=round(tick_sec(tick), 4),
                          offset=round(tick_sec(off_tick), 4), tick=tick)
    return truth


def write_pig(truth, notes, mf, path, piece, annotator=1, source=""):
    """PIG 형식 8열 txt. onset/offset 은 원곡 MIDI 의 실제 시각이다."""
    rows = sorted(truth.items(), key=lambda kv: (kv[1]["onset"], kv[1]["pitch"]))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"//Version: PianoFingering_v170101\n")
        fh.write(f"//Piece: {piece}\n")
        if source:
            fh.write(f"//Source: {source}\n")
        fh.write("//note_id onset offset pitch on_vel off_vel channel finger\n")
        for nid, (_idx, v) in enumerate(rows):
            end = max(v["offset"], v["onset"] + 0.01)
            ch = 0 if v["hand"] == "Right" else 1
            fg = v["finger"] if len(v["finger"]) == 1 else \
                "_".join(v["finger"])
            sign = "" if v["hand"] == "Right" else "-"
            fg = sign + fg.replace("_", f"_{sign}") if sign else fg
            fh.write(f"{nid}\t{v['onset']:.4f}\t{end:.4f}\t{spell(v['pitch'])}"
                     f"\t80\t80\t{ch}\t{fg}\n")
    return len(rows)


def main(argv):
    ap = argparse.ArgumentParser(description="악보 PDF 에서 정답 운지 추출")
    ap.add_argument("--pdf", required=True, help="MuseScore 벡터 PDF")
    ap.add_argument("--midi", required=True, help="같은 곡의 MIDI")
    ap.add_argument("--name", required=True, help="곡 이름 (출력 파일명)")
    ap.add_argument("--out-dir", default=SCORE_DIR)
    ap.add_argument("--source", default="", help="악보 출처 표기")
    ap.add_argument("--report", action="store_true", help="검증 수치 출력")
    args = ap.parse_args(argv)

    heads, fings, clefs = read_pdf(args.pdf)
    staves = build_staves(clefs)
    assign_staff(staves, heads)
    assign_staff(staves, fings)
    heads = decode_heads(staves, heads)
    mark_systems(staves, heads, fings)
    fstat = attach_fingers(heads, fings)

    pdf_events = []
    for sy in sorted({h["sys"] for h in heads}):
        hs = sorted((h for h in heads if h["sys"] == sy), key=lambda h: h["x"])
        cur = [hs[0]]
        for h in hs[1:]:
            if h["x"] - cur[-1]["x"] > CHORD_X_TOL:
                pdf_events.append(cur)
                cur = []
            cur.append(h)
        pdf_events.append(cur)

    notes, midi_events, onsets, mf = read_midi(args.midi)
    pairs, astat = align(pdf_events, midi_events, onsets)
    truth = build_truth(pairs, notes, mf)

    os.makedirs(args.out_dir, exist_ok=True)
    pig = os.path.join(args.out_dir, f"{args.name}-1_fingering.txt")
    n = write_pig(truth, notes, mf, pig, args.name, source=args.source)
    nmap = os.path.join(args.out_dir, f"{args.name}_notemap.json")
    with open(nmap, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"piece": args.name, "midi": os.path.basename(args.midi),
                   "source": args.source,
                   "notes": {str(k): dict(finger=v["finger"], hand=v["hand"],
                                          pitch=v["pitch"], tick=v["tick"])
                             for k, v in sorted(truth.items())}},
                  fh, ensure_ascii=False, indent=1)
    print(f"PIG 형식    {pig}  ({n}음)")
    print(f"notemap     {nmap}")

    if args.report:
        matched = len({p[1][2] for p in pairs})
        print("\n" + "=" * 72)
        print(" 추출 검증")
        print("=" * 72)
        print(f" 보표 {len(staves)}  시스템 {len({h['sys'] for h in heads})}")
        print(f" 노트헤드 {len(heads)}  운지 스팬 {len(fings)}")
        off = sum(1 for h in heads if h["grid_off"] > 0.15)
        print(f" 반칸 격자 이탈 노트헤드 {off} (0 에 가까워야 한다)")
        print(f" MIDI 음 {len(notes)} 중 악보와 대응 {matched} "
              f"({matched / len(notes) * 100:.2f}%)")
        print(f" 정답 운지가 붙은 MIDI 음 {len(truth)} "
              f"({len(truth) / len(notes) * 100:.1f}%)")
        print("\n 운지-음표 대응:")
        for k in sorted(fstat):
            print(f"   {k}: {fstat[k]}")
        print("\n 정렬 전이:")
        for k in sorted(astat):
            print(f"   {k}: {astat[k]}")
        print("\n 배정 타당성 — 화음에서 음높이가 오를 때 손가락 번호 추이")
        print(" (오른손은 증가, 왼손은 감소여야 한다)")
        mono = chord_monotonicity(heads)
        for k in sorted(mono):
            print(f"   {k[0]} {k[1]}: {mono[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
