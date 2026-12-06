"""Joint centres / hinge axes of one scan finger from the pose set (all scans share vertices).
k-rigid clustering: distal / middle / proximal phalanx + back of the hand, initialised along the geodesic distance from
the fingertip, then every finger vertex is reassigned to the piece whose rigid motions (over all poses) explain it best.
Joints are the points that two adjacent pieces carry to the same place in every pose."""
import sys; sys.path.insert(0, sys.argv[1])
from scanlib import *
import cv2
out = sys.argv[2]; FI = int(sys.argv[3]) if len(sys.argv) > 3 else 1
names = ['thumb', 'index', 'middle', 'ring', 'pinky']
poses = [(n, load_obj(p)[0]) for n, p in pose_files()]
V1, VT, F = load_obj(fist(1)); tv, tt = triangulate(F)
d = np.load(out + '/fingers.npz'); gt = d['gt']; tips = d['tips']
u = gt[:, FI]; own = gt.argmin(1) == FI
z = V1[:, 2]
base = np.where((gt.min(1) > 0.105) & (z > z.max() - 0.17))[0]
fin = np.where(own & (u < 0.15))[0]
INIT = [(0.0, 0.030), (0.039, 0.057), (0.072, 0.095)]          # plateaus of the local-rotation staircase (a5_profile.py), index finger
# other fingers: the same plateaus scaled by finger length; the thumb's pieces are distal / proximal phalanx / metacarpal
SC = [None, 1.0, 1.08, 1.0, 0.80][FI]
INIT = [(0.0, 0.026), (0.036, 0.055), (0.070, 0.100)] if FI == 0 else [(a * SC, b * SC) for a, b in INIT]
members = [fin[(u[fin] >= lo) & (u[fin] < hi)] for lo, hi in INIT] + [base]

def fit(idx):
    return [kabsch(V1[idx], V[idx]) for n, V in poses[1:]]
def resid(Ts, idx):
    e = np.zeros(len(idx))
    for (R, t), (n, V) in zip(Ts, poses[1:]): e += (((V1[idx] @ R.T + t) - V[idx]) ** 2).sum(1)
    return e
for it in range(12):
    Ts = []
    for m in members:
        T0 = fit(m); e = resid(T0, m); keep = m[e <= np.quantile(e, 0.7)]      # trimmed refit
        Ts.append(fit(keep))
    E = np.stack([resid(T, fin) for T in Ts], 1)
    lab = E.argmin(1)
    new = [fin[lab == k] for k in range(3)] + [base]
    if all(len(a) == len(b) and (a == b).all() for a, b in zip(new[:3], members[:3])): break
    members = new
print('iterations', it + 1, 'piece sizes distal/middle/proximal', [len(m) for m in members[:3]], '| finger verts left with the hand', int((lab == 3).sum()))
print('rms residual of finger verts in their own piece: %.2f mm' % (1000 * np.sqrt(E.min(1).mean() / (len(poses) - 1))))

def joint(A, B, c0):
    M = []; rhs = []; axes = []; angs = []
    for (Ra, ta), (Rb, tb) in zip(Ts[A], Ts[B]):
        M.append(Ra - Rb); rhs.append(tb - ta)
        Rrel = Ra.T @ Rb
        ang = np.arccos(np.clip((np.trace(Rrel) - 1) / 2, -1, 1))
        ax = np.array([Rrel[2, 1] - Rrel[1, 2], Rrel[0, 2] - Rrel[2, 0], Rrel[1, 0] - Rrel[0, 1]])
        axes.append(ax / (np.linalg.norm(ax) + 1e-12) * ang); angs.append(np.degrees(ang))
    M = np.vstack(M); rhs = np.concatenate(rhs); lam = 0.05
    c = np.linalg.lstsq(np.vstack([M, lam * np.eye(3)]), np.concatenate([rhs, lam * c0]), rcond=None)[0]
    axes = np.array(axes); ref = axes[np.argmax(np.linalg.norm(axes, axis=1))]
    axes = axes * np.sign(axes @ ref)[:, None]; a = axes.sum(0); a /= np.linalg.norm(a)
    res = np.linalg.norm(M @ c - rhs) / np.sqrt(len(poses) - 1)
    return c, a, angs, res
res = {}
for nm, A, B in [('DIP', 1, 0), ('PIP', 2, 1), ('MCP', 3, 2)]:
    # prior: centroid of the vertices on the boundary between the two pieces
    I, J = edges_from_faces(F, len(V1)); full = np.full(len(V1), -1); full[fin] = lab
    bd = {a for a, b in zip(I, J) if full[a] == (A if A < 3 else 3) and full[b] == B} | {b for a, b in zip(I, J) if full[a] == (A if A < 3 else 3) and full[b] == B}
    c0 = V1[list(bd)].mean(0) if bd else V1[members[B]].mean(0)
    c, a, angs, r = joint(A, B, c0); res[nm] = (c, a)
    print('%s centre %s axis %s | angle per pose %s | residual %.2f mm | boundary verts %d, centre to boundary centroid %.1f mm' % (nm, c.round(4), a.round(3), np.round(angs).astype(int).tolist(), r * 1000, len(bd), 1000 * np.linalg.norm(c - c0)))
tip = V1[tips[FI]]
L = [np.linalg.norm(res['PIP'][0] - res['MCP'][0]), np.linalg.norm(res['DIP'][0] - res['PIP'][0]), np.linalg.norm(tip - res['DIP'][0])]
print('phalanx lengths (cm): proximal %.2f middle %.2f distal(to tip) %.2f' % tuple(100 * x for x in L))
np.savez(out + '/joints_%s.npz' % names[FI], MCP=res['MCP'][0], PIP=res['PIP'][0], DIP=res['DIP'][0], tip=tip,
         aMCP=res['MCP'][1], aPIP=res['PIP'][1], aDIP=res['DIP'][1], fin=fin, lab=lab)
col = np.full((len(V1), 3), 0.7)
for k, cc in enumerate([[1, .4, .4], [.4, 1, .4], [.4, .6, 1]]): col[fin[lab == k]] = cc
c0 = (res['MCP'][0] + tip) / 2
pts = [(res[k][0], (255, 255, 255)) for k in ('MCP', 'PIP', 'DIP')] + [(tip, (255, 255, 255))]
ims = [render(V1, tv, v, up, 640, colors=col, zoom=(c0, 0.065), pts=pts, labels=['MCP', 'PIP', 'DIP', 'tip']) for v, up in [((0, -1, 0), (0, 0, 1)), ((0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1))]]
cv2.imwrite(out + '/scan_joints_%s.jpg' % names[FI], np.hstack(ims), [cv2.IMWRITE_JPEG_QUALITY, 85])
