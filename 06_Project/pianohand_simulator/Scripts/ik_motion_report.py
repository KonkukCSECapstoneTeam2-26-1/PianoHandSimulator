"""Plain-Python (no Unreal) report on the IK export and the fingering it was solved from - the numbers behind
Docs/Kyungmin/Final_Visual_Issues_Triage.md.

    python Scripts/ik_motion_report.py                      # default paths below (run from the project folder)
    python Scripts/ik_motion_report.py <joints.csv> <fingering_datatable.csv>

Sections:
  1. joint-angle percentiles per bone (IK convention: flex + = closing, abd + = toward the thumb)
  2. neighbour-finger abduction difference (+ = spread apart, - = converging / crossing)
  3. hold-then-jump pattern (frames where every finger is still vs frames with a big jump)
  4. does the FINGERING ask for crossings? (right hand, keys physically held at the same time = KeyHoldMs)
  5. at IK crossings, is the neighbour pressing a key or idle?
"""
import csv
import os
import statistics as st
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
JOINTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'Saved', 'IKExport', 'deb_clai_joints.csv')
FING = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    HERE, '..', '..', '..', '02_Implementation', '01_Fingering', 'results', 'ue5', 'deb_clai_polyphonic_result_datatable.csv')
FPS_MS = 1000.0 / 30.0
FINGERS = ['index', 'middle', 'ring', 'pinky']
NUM = dict(zip(FINGERS, [2, 3, 4, 5]))


def pct(v, q):
    v = sorted(v)
    return v[int(q * (len(v) - 1))]


# ---- IK joints
rows = defaultdict(dict)
for r in csv.DictReader(open(JOINTS)):
    rows[int(r['frame'])][r['bone']] = (float(r['flex_deg']), float(r['abd_deg']), float(r['twist_deg']))
frames = sorted(rows)
N = len(frames)
bones = sorted({b for f in frames for b in rows[f]})
print('== 1. joint angles: %d frames (%.0f s)' % (N, N / 30.0))
for b in bones:
    fl = [rows[f][b][0] for f in frames if b in rows[f]]
    ab = [rows[f][b][1] for f in frames if b in rows[f]]
    tw = [rows[f][b][2] for f in frames if b in rows[f]]
    print('%-12s flex p5/50/95 %6.1f %6.1f %6.1f | abd p5/50/95 %6.1f %6.1f %6.1f | twist max |%4.1f|' % (
        b, pct(fl, .05), pct(fl, .5), pct(fl, .95), pct(ab, .05), pct(ab, .5), pct(ab, .95), max(abs(x) for x in tw)))

print('== 2. neighbour abduction difference (+ spread / - converge)')
for a, c in zip(FINGERS, FINGERS[1:]):
    d = [rows[f][a + '_01_r'][1] - rows[f][c + '_01_r'][1] for f in frames]
    print('%-6s-%-6s p1/50/99 %6.1f %5.1f %5.1f | > +25 spread %4.1f%% | < -10 converge %4.1f%%' % (
        a, c, pct(d, .01), pct(d, .5), pct(d, .99), 100 * sum(x > 25 for x in d) / N, 100 * sum(x < -10 for x in d) / N))

print('== 3. hold-then-jump')
ch = [b for b in bones if not b.startswith('thumb')]
still = big = run = 0
runs = []
for f0, f1 in zip(frames, frames[1:]):
    m = max(max(abs(rows[f1][b][0] - rows[f0][b][0]), abs(rows[f1][b][1] - rows[f0][b][1])) for b in ch)
    if m < 0.5:
        still += 1
        run += 1
    else:
        if run:
            runs.append(run)
        run = 0
    big += m > 15
print('all fingers still (< 0.5 deg/frame) %.1f%% of frames, still runs median %d / p90 %d frames; > 15 deg/frame %.1f%%' % (
    100 * still / N, pct(runs, .5), pct(runs, .9), 100 * big / N))

# ---- fingering (right hand)
notes = [r for r in csv.DictReader(open(FING, encoding='utf-8-sig')) if r['Hand'] == 'Right']
for n in notes:
    n['s'] = float(n['StartMs'])
    n['e'] = n['s'] + float(n['KeyHoldMs'])        # key physically held (DurationMs includes the pedal)
    n['f'] = int(n['Finger'])
    n['p'] = int(n['Pitch'])
notes.sort(key=lambda n: n['s'])
print('== 4. fingering: %d right-hand notes, fingers %s' % (len(notes), dict(sorted(Counter(n['f'] for n in notes).items()))))
cross_sim = Counter()
pairs = 0
for i, a in enumerate(notes):
    for b in notes[i + 1:]:
        if b['s'] >= a['e'] - 1:
            if b['s'] >= a['e']:
                break
            continue
        pairs += 1
        if a['f'] != b['f']:
            lo, hi = (a, b) if a['f'] < b['f'] else (b, a)
            if lo['p'] > hi['p']:
                cross_sim['%d-%d' % (lo['f'], hi['f'])] += 1
cross_seq = Counter()
for a, b in zip(notes, notes[1:]):
    if b['s'] - a['s'] >= 1 and a['f'] != b['f']:
        lo, hi = (a, b) if a['f'] < b['f'] else (b, a)
        if lo['p'] > hi['p']:
            cross_seq['%d-%d' % (lo['f'], hi['f'])] += 1
print('keys held together: %d pairs, finger order against pitch order: %s (1 = thumb)' % (pairs, dict(cross_sim) or 'none'))
print('consecutive notes, finger order against pitch direction: %s' % dict(cross_seq))

print('== 5. IK crossings (< -15 deg) vs pressing state')
act = defaultdict(set)
for n in notes:
    for f in range(int(round(n['s'] / FPS_MS)), int(round(n['e'] / FPS_MS)) + 1):
        act[f].add(n['f'])
P, I = [], []
for a, b in zip(FINGERS, FINGERS[1:]):
    c = Counter()
    for f in frames:
        d = rows[f][a + '_01_r'][1] - rows[f][b + '_01_r'][1]
        if d < -15:
            pa, pb = NUM[a] in act[f], NUM[b] in act[f]
            c[pa + pb] += 1
            if pa != pb:
                p, i = (a, b) if pa else (b, a)
                P.append(abs(rows[f][p + '_01_r'][1]))
                I.append(abs(rows[f][i + '_01_r'][1]))
    print('%-6s-%-6s %4d frames: both pressing %d, one pressing %d, none %d' % (a, b, sum(c.values()), c[2], c[1], c[0]))
if P:
    print('one-pressing crossings: |abd| pressing finger median %.1f deg (%.0f%% at the 35 deg limit), idle neighbour median %.1f deg' % (
        st.median(P), 100 * sum(x > 34.5 for x in P) / len(P), st.median(I)))
