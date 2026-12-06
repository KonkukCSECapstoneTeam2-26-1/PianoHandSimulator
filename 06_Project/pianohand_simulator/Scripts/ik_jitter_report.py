"""Frame-to-frame jitter of the IK export (no Unreal needed).

    python Scripts/ik_jitter_report.py            (from the project directory)

For both hands (Data/IKExport/deb_clai_joints.csv, deb_clai_L_joints.csv):
  - zigzag per joint channel: a frame where the angle turns back and both steps are > ZIG_DEG (30 fps -> visible shake)
  - big steps: |step| > 15 deg (what the UE importer's speed limit flattens; smaller zigzags pass through it)
  - thumb_01 abd: frames at the +-40 deg limit, zigzags while the thumb plays a note (fingering CSV, +-50 ms),
    the seconds with the most zigzags
  - wrist (x / y / z / yaw / roll) zigzags, to rule the wrist path in or out
"""
import collections
import csv
import os

ZIG_DEG = 3.0
HERE = os.path.dirname(os.path.abspath(__file__))
IK_DIR = os.path.join(HERE, '..', 'Data', 'IKExport')
FINGERING = os.path.join(HERE, '..', '..', '..', '02_Implementation', '01_Fingering', 'results', 'ue5',
                         'deb_clai_polyphonic_result_datatable.csv')


def steps(v):
    return [v[i + 1] - v[i] for i in range(len(v) - 1)]


def zigzags(v, th):
    s = steps(v)
    return [i + 1 for i in range(len(s) - 1) if s[i] * s[i + 1] < 0 and abs(s[i]) > th and abs(s[i + 1]) > th]


def load_joints(path):
    d = collections.defaultdict(lambda: collections.defaultdict(list))
    t = collections.defaultdict(list)
    for r in csv.DictReader(open(path)):
        t[r['bone']].append(float(r['time_ms']) / 1000.0)
        for c in ('flex_deg', 'abd_deg', 'twist_deg'):
            d[r['bone']][c].append(float(r[c]))
    return d, t


thumb_notes = {'Right': [], 'Left': []}
if os.path.exists(FINGERING):
    for r in csv.DictReader(open(FINGERING, encoding='utf-8-sig')):
        if r.get('Finger') == '1' and r.get('Hand') in thumb_notes:
            s = float(r['StartMs']) / 1000.0
            thumb_notes[r['Hand']].append((s, s + float(r['KeyHoldMs']) / 1000.0))

for side, hand, sfx in (('right', 'Right', 'r'), ('left', 'Left', 'l')):
    jp = os.path.join(IK_DIR, 'deb_clai_joints.csv' if sfx == 'r' else 'deb_clai_L_joints.csv')
    wp = os.path.join(IK_DIR, 'deb_clai_wrist.csv' if sfx == 'r' else 'deb_clai_L_wrist.csv')
    d, times = load_joints(jp)
    print('== %s hand (%s)' % (side, os.path.basename(jp)))
    rows = []
    for b in d:
        for c, v in d[b].items():
            rows.append((len(zigzags(v, ZIG_DEG)), b, c, sum(1 for x in steps(v) if abs(x) > 15.0), min(v), max(v), len(v)))
    rows.sort(reverse=True)
    print('  top channels: zigzag (both steps > %.0f deg) / big steps (> 15 deg) / range' % ZIG_DEG)
    for z, b, c, big, lo, hi, n in rows[:8]:
        print('    %-12s %-9s zigzag %4d (%4.1f per 1000 frames)  big %4d  range %6.1f .. %5.1f' % (b, c, z, 1000.0 * z / n, big, lo, hi))

    bone = 'thumb_01_' + sfx
    a, t = d[bone]['abd_deg'], times[bone]
    zz = zigzags(a, ZIG_DEG)
    notes = thumb_notes[hand]

    def playing(x):
        return any(s - 0.05 <= x <= e + 0.05 for s, e in notes)
    at_limit = sum(1 for x in a if abs(abs(x) - 40.0) < 0.5)
    play_frac = sum(1 for x in t if playing(x)) / float(len(t))
    zz_play = sum(1 for i in zz if playing(t[i]))
    per_sec = collections.Counter(int(t[i]) for i in zz)
    print('  %s abd: at +-40 limit %.1f%% of frames | zigzags %d, %d while the thumb plays (%.0f%%; it plays %.0f%% of frames)'
          % (bone, 100.0 * at_limit / len(a), len(zz), zz_play, 100.0 * zz_play / max(len(zz), 1), 100.0 * play_frac))
    print('  worst seconds (zigzags in that second): %s' % ', '.join('%ds %d' % kv for kv in per_sec.most_common(6)))

    W = list(csv.DictReader(open(wp)))
    parts = []
    for c, th in (('x_cm', 0.3), ('y_cm', 0.3), ('z_cm', 0.3), ('yaw_deg', 1.0), ('roll_deg', 1.0)):
        v = [float(r[c]) for r in W]
        parts.append('%s %d' % (c, len(zigzags(v, th))))
    print('  wrist zigzags (cm > 0.3 / deg > 1): ' + ', '.join(parts))
