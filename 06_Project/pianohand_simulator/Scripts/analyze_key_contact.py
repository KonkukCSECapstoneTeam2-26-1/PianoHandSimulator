"""Did the finger really press the key the keyboard shows going down? Classify every pressed sample of
Saved/IKExport/fingertip_samples.csv (written by Scripts/measure_fingertips.py during Play) and print statistics.

    python Scripts/analyze_key_contact.py [fingertip_samples.csv]

The keyboard presses keys from the fingering schedule, not from contact. For each moment a key is held, the nail tip of
the finger the fingering assigns to it is classed as
    HIT      on that key (laterally within its width, depth within its length) and touching (height <= TOUCH_CM above
             the unpressed key top)
    HOVER    on that key but higher than TOUCH_CM above it
    NEIGHBOR over another key (outside its own key's width)
    OFF      outside the keys' depth range (in front of / behind the keys)
Per note: the class of the note's middle sample (one vote per note), so long notes do not dominate.
Key geometry = PianoKeyboardActor defaults (white 16.4/7 cm wide, 15 cm long; black half as wide, from 5.5 to 15 cm).
"""
import csv
import os
import statistics
import sys
from collections import Counter, defaultdict

W = 16.4 / 7.0
WHITE_HALF = (W - 0.15) / 2.0
BLACK_HALF = W * 0.5 / 2.0
WHITE_DEPTH = (0.0, 15.0)
BLACK_DEPTH = (5.5, 15.0)
TOUCH_CM = 0.3          # nail tip this far above the key top still counts as touching (pad is below the nail tip)
FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky']
CLASSES = ['HIT', 'HOVER', 'NEIGHBOR', 'OFF']

here = os.path.dirname(os.path.abspath(__file__))
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, '..', 'Saved', 'IKExport', 'fingertip_samples.csv')


def classify(r):
    black = r['black'] == 'True'
    depth, lat_err, h = float(r['depth']), float(r['lat_err']), float(r['height_above_top'])
    lo, hi = BLACK_DEPTH if black else WHITE_DEPTH
    if not lo - 0.3 <= depth <= hi:
        return 'OFF'
    if lat_err > (BLACK_HALF if black else WHITE_HALF):
        return 'NEIGHBOR'
    return 'HIT' if h <= TOUCH_CM else 'HOVER'


rows = [r for r in csv.DictReader(open(path, encoding='utf-8')) if r['pressed'] == 'True' and r['lat_err'] != '']
for r in rows:
    r['cls'] = classify(r)

# the sampler takes one sample per editor frame at most, so the real spacing can be larger than FT_SAMPLE_DT
times = sorted({float(r['t']) for r in csv.DictReader(open(path, encoding='utf-8'))})
STEP = statistics.median(b - a for a, b in zip(times, times[1:]))
GAP = 1.5 * STEP

# one vote per note: consecutive samples of the same finger + pitch form a note
notes = defaultdict(list)
prev = {}
nid = 0
for r in sorted(rows, key=lambda x: (x['finger'], float(x['t']))):
    key = (r['finger'], r['pitch'])
    t = float(r['t'])
    if prev.get(r['finger']) is None or prev[r['finger']][0] != key or t - prev[r['finger']][1] > GAP:
        nid += 1
    prev[r['finger']] = (key, t)
    notes[nid].append(r)
note_cls = [(v[0]['finger'], v[0]['black'] == 'True', v[len(v) // 2]['cls']) for v in notes.values()]


def table(title, items):
    print(title)
    print('  %-14s %6s  %s' % ('', 'n', '  '.join('%8s' % c for c in CLASSES)))
    groups = [('all', items)] + [('white', [i for i in items if not i[1]]), ('black', [i for i in items if i[1]])] + \
             [(f, [i for i in items if i[0] == f]) for f in FINGERS]
    for name, g in groups:
        c = Counter(i[2] for i in g)
        n = len(g)
        if n:
            print('  %-14s %6d  %s' % (name, n, '  '.join('%7.1f%%' % (100.0 * c[k] / n) for k in CLASSES)))


print('%s: %d pressed samples, %d notes (right hand)\n' % (os.path.basename(path), len(rows), len(note_cls)))
table('Per note (middle sample of each held note)', note_cls)
print()
table('Per sample (every sample while held)', [(r['finger'], r['black'] == 'True', r['cls']) for r in rows])
print()
for cls in ('HOVER', 'NEIGHBOR'):
    sel = [r for r in rows if r['cls'] == cls]
    if sel:
        if cls == 'HOVER':
            print('HOVER: nail tip above key top, median %.2f cm (p90 %.2f)' % (
                statistics.median(float(r['height_above_top']) for r in sel),
                sorted(float(r['height_above_top']) for r in sel)[int(0.9 * len(sel))]))
        else:
            print('NEIGHBOR: lateral distance to own key centre, median %.2f cm (p90 %.2f)' % (
                statistics.median(float(r['lat_err']) for r in sel),
                sorted(float(r['lat_err']) for r in sel)[int(0.9 * len(sel))]))
hits = [float(r['height_above_top']) for r in rows if r['cls'] == 'HIT']
if hits:
    print('HIT: nail tip height vs key top median %+.2f cm (a pressed key front sits up to -1.0 cm)' % statistics.median(hits))
