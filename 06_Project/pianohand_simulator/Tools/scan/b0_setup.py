"""Build the two Finger objects (ours, scan) for one finger and print how they compare."""
import sys; sys.path.insert(0, sys.argv[1])
from scanlib import *
from fingermap import *
FN = ['thumb', 'index', 'middle', 'ring', 'pinky']

def our_finger(name='index'):
    d, names = ours()
    B = {b['name']: b for b in d['bones']}
    pos = np.array(d['pos'])
    J = np.array([B['%s_0%d_r' % (name, i)]['pos'] for i in (1, 2, 3)])
    flex = unit(np.array(B['%s_02_r' % name]['flex'])); fwd3 = unit(np.array(B['%s_03_r' % name]['fwd']))
    i3 = names.index('%s_03_r' % name)
    w3 = np.array([sum(w for b, w in ws if b == i3) for ws in d['weights']])
    cand = np.where(w3 > 0.5)[0]; tip = pos[cand[np.argmax((pos[cand] - J[2]) @ fwd3)]]
    e = unit(J[2] - J[0])
    dorsal = np.cross(flex, e)                                    # bake_skin_maps.py: u = cross(flexAxis, boneDir) is dorsal
    other = 'middle' if name != 'middle' else 'ring'
    radial = J[0] - np.array(B['%s_01_r' % other]['pos'])
    if name == 'middle': radial = -radial
    if name in ('ring', 'pinky'): radial = np.array(B['%s_01_r' % {'ring': 'middle', 'pinky': 'ring'}[name]]['pos']) - J[0]
    return Finger(J, tip, dorsal, radial), d, names

def scan_finger(sdir, name='index', shift_mm=(0.0, 0.0, 0.0)):
    """shift_mm: move the MCP / PIP / DIP centre towards the tip by this much (crease positions read off the unrolled strip)."""
    j = np.load(sdir + '/joints_%s.npz' % name); f = np.load(sdir + '/fingers.npz')
    V1, VT, F = load_obj(fist(1))
    FI = FN.index(name); gt = f['gt']
    J = np.array([j['MCP'], j['PIP'], j['DIP']]); tip = j['tip']
    flexax = unit(unit(j['aPIP']) + unit(j['aDIP']))
    # slide each centre along its hinge axis onto the finger's centreline (any point of the hinge line is a valid centre)
    fin = j['fin']; lab = j['lab']
    for k, (a, pieces) in enumerate([(unit(j['aMCP']), (2,)), (unit(j['aPIP']), (2, 1)), (unit(j['aDIP']), (1, 0))]):
        vs = V1[fin[np.isin(lab, pieces)]]
        near = vs[np.argsort(np.abs((vs - J[k]) @ unit(tip - J[0])))[:40]]      # cross-section ring near the joint
        J[k] = J[k] + a * ((near.mean(0) - J[k]) @ a)
    e = unit(tip - J[0])
    for k in range(3): J[k] = J[k] + e * shift_mm[k] * 0.001
    e = unit(J[2] - J[0])
    dorsal = np.cross(e, flexax)                                  # right-handed scan data: flexion = +rotation about the axis
    oi = FI + 1 if FI < 4 else FI - 1
    own = gt.argmin(1); radial = V1[(own == FI) & (gt[:, FI] < 0.08)].mean(0) - V1[(own == oi) & (gt[:, oi] < 0.08)].mean(0)
    if FI == 4: radial = -radial
    return Finger(J, tip, dorsal, radial), V1, VT, F, f, j

if __name__ == '__main__':
    fo, d, names = our_finger('index'); fs, V1, VT, F, f, j = scan_finger(sys.argv[2], 'index')
    print('ours  lengths (cm) proximal %.2f middle %.2f distal-to-tip %.2f | bends %.0f / %.0f deg' % (*fo.L, *[np.degrees(np.arccos(np.clip(fo.e[k] @ fo.e[k + 1], -1, 1))) for k in (0, 1)]))
    print('scan  lengths (cm) proximal %.2f middle %.2f distal-to-tip %.2f | bends %.0f / %.0f deg' % (*(fs.L * 100), *[np.degrees(np.arccos(np.clip(fs.e[k] @ fs.e[k + 1], -1, 1))) for k in (0, 1)]))
    for nm, fg in (('ours', fo), ('scan', fs)):
        print(nm, 'chirality (e x dorsal) . radial = %+.2f' % (np.cross(fg.e[1], fg.d[1]) @ fg.r[1]))
