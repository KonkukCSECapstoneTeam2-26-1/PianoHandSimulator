"""Merge the per-finger transfers (b4_finger.py) into one texture set in OUR UV space.
  usage: b5_merge.py <tools/scan> <workdir> [RES=4096] [part=hand]
Writes into <pack>/_baked:
  T_PH_ScanColor_<part>[_bent].png   colour, alpha = coverage
  T_PH_ScanNormal_<part>[_bent].png  tangent-space normal of the RESIDUAL height only (what the mesh cannot carry)
  T_PH_ScanHeight_<part>.png         16 bit: R open-hand height, G fist height, B coverage; 0.5 = 0, full scale +-HEIGHT_RANGE_CM
"""
import sys, os; sys.path.insert(0, sys.argv[1])
from scanlib import *
import cv2
sdir = sys.argv[2]; RES = int(sys.argv[3]) if len(sys.argv) > 3 else 4096; PART = sys.argv[4] if len(sys.argv) > 4 else 'hand'
HEIGHT_RANGE_CM = 0.3     # +-3 mm: room for the bone / tendon relief of the back of the hand, not only skin folds
OUT = PACK + '/_baked'; os.makedirs(OUT, exist_ok=True)
d, names = ours(); pos = np.array(d['pos']); tris = np.array(d['tris']); uvs = np.array(d['uvs'])

def unit(v): return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)
Mk = np.zeros((RES, RES), np.float32); TID = np.full((RES, RES), -1, np.int32)
F = {k: np.zeros((RES, RES) + ((3,) if k[0] == 'C' else ()), np.float32) for k in ('C1', 'C5', 'Hg1', 'Hg5', 'Hr1', 'Hr5')}
have = []
for nm in ('thumb', 'index', 'middle', 'ring', 'pinky'):
    p = sdir + '/finger_%s.npz' % nm
    if not os.path.exists(p): print('missing', nm); continue
    z = np.load(p); ys, xs, m = z['ys'], z['xs'], z['mask']
    # a texel two fingers claim (the web) goes to the one that covers it more; uncovered texels still take the data
    win = (m >= Mk[ys, xs]) | (TID[ys, xs] < 0)
    ys, xs = ys[win], xs[win]
    for k in F: F[k][ys, xs] = z[k][win]
    Mk[ys, xs] = m[win]; TID[ys, xs] = z['tid'][win]; have.append(nm)
    print('%-6s texels %d, covered %d' % (nm, len(m), int((m > 0.5).sum())))
# the back of the hand (b6_dorsum.py) fills what the fingers leave: weight = its mask x (1 - finger coverage)
for part in ('dorsum', 'palm', 'ulnar', 'radial'):
  p = sdir + '/finger_%s.npz' % part
  if os.path.exists(p):
      z = np.load(p); ys, xs = z['ys'], z['xs']; mf = Mk[ys, xs]; wd = z['mask'] * (1 - mf); tot = np.maximum(mf + wd, 1e-6)
      for k in F:
          a = F[k][ys, xs]; b = z[k]
          F[k][ys, xs] = (a * mf[:, None] + b * wd[:, None]) / tot[:, None] if a.ndim == 2 else (a * mf + b * wd) / tot
      Mk[ys, xs] = np.clip(mf + wd, 0, 1); new = TID[ys, xs] < 0; TID[ys[new], xs[new]] = z['tid'][new]; have.append(part)
      print(part + ' texels %d, adds coverage to %d' % (len(wd), int((wd > 0.5).sum())))
cov = TID >= 0; ys, xs = np.where(cov)

def dilate(img, hit, it=8):
    img = img.copy(); hit = hit.copy(); k = np.ones((3, 3), np.float32)
    for _ in range(it):
        s = cv2.filter2D(np.where(hit[..., None] if img.ndim == 3 else hit, img, 0).astype(np.float32), -1, k); n = cv2.filter2D(hit.astype(np.float32), -1, k)
        new = (~hit) & (n > 0); img[new] = (s[new] / (n[new][:, None] if img.ndim == 3 else n[new])); hit |= new
    return img

# per-texel metric of our mesh (cm per UV unit) for the tangent-space normal
tid = TID[ys, xs]; p0, p1, p2 = pos[tris[tid, 0]], pos[tris[tid, 1]], pos[tris[tid, 2]]; u0, u1, u2 = uvs[tid, 0], uvs[tid, 1], uvs[tid, 2]
e1 = p1 - p0; e2 = p2 - p0; du1 = u1 - u0; du2 = u2 - u0; dt = du1[:, 0] * du2[:, 1] - du2[:, 0] * du1[:, 1]
Pu = (e1 * du2[:, 1:2] - e2 * du1[:, 1:2]) / dt[:, None]; Pv = (e2 * du1[:, 0:1] - e1 * du2[:, 0:1]) / dt[:, None]
E = (Pu * Pu).sum(1); Fm = (Pu * Pv).sum(1); G = (Pv * Pv).sum(1); dd = E * G - Fm * Fm
Tn = unit(Pu); Bn = unit(Pv - (Pv * Tn).sum(1, keepdims=True) * Tn)
def normal_of(Hres):
    Hd = dilate(Hres, cov, 6)
    hu = (np.gradient(Hd, axis=1) * RES)[ys, xs]; hv = (np.gradient(Hd, axis=0) * RES)[ys, xs]
    a = (G * hu - Fm * hv) / dd; b = (E * hv - Fm * hu) / dd; g = a[:, None] * Pu + b[:, None] * Pv
    n = unit(np.stack([-(g * Tn).sum(1), -(g * Bn).sum(1), np.ones(len(ys))], 1))
    N = np.zeros((RES, RES, 3), np.float32); N[..., 2] = 1; N[ys, xs] = n
    sl = np.hypot(n[:, 0], n[:, 1]) / n[:, 2]
    return unit(dilate(N, cov, 8)), float(np.median(sl)), float(np.percentile(sl, 99))

A = np.clip(Mk * 255, 0, 255).astype(np.uint8)
for pose, suf in ((1, ''), (5, '_bent')):
    Cd = dilate(F['C%d' % pose], cov, 8)
    cv2.imwrite(OUT + '/T_PH_ScanColor_%s%s.png' % (PART, suf), np.dstack([np.clip(Cd, 0, 255).astype(np.uint8), A]))
    N, med, p99 = normal_of(F['Hr%d' % pose])
    cv2.imwrite(OUT + '/T_PH_ScanNormal_%s%s.png' % (PART, suf), np.clip((N[:, :, ::-1] * 0.5 + 0.5) * 255, 0, 255).astype(np.uint8))
    hg = F['Hg%d' % pose][ys, xs] * 10
    print('pose %d: residual-normal slope median %.3f, 99%% %.2f | mesh height band (mm) std %.3f, 1%%..99%% %+.2f..%+.2f, clipped %.2f%%'
          % (pose, med, p99, hg.std(), *np.percentile(hg, [1, 99]), 100 * (np.abs(hg) > HEIGHT_RANGE_CM * 10).mean()))
enc = lambda Hh: np.clip(32768 + dilate(Hh, cov, 8) / HEIGHT_RANGE_CM * 32767, 0, 65535).astype(np.uint16)
# cv2 writes BGRA: B = coverage, G = fist, R = open
cv2.imwrite(OUT + '/T_PH_ScanHeight_%s.png' % PART, np.dstack([np.clip(Mk * 65535, 0, 65535).astype(np.uint16), enc(F['Hg5']), enc(F['Hg1']), np.full((RES, RES), 65535, np.uint16)]))
x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
Cp = cv2.imread(OUT + '/T_PH_ScanColor_%s.png' % PART)[y0:y1, x0:x1]; Hp = np.repeat(np.clip(128 + F['Hg1'][y0:y1, x0:x1] / 0.04 * 127, 0, 255).astype(np.uint8)[:, :, None], 3, 2)
Mp = np.repeat(A[y0:y1, x0:x1, None], 3, 2)
pv = np.hstack([Cp, Hp, Mp]); sc = 1500.0 / pv.shape[0]
cv2.imwrite(sdir + '/merge_%s.jpg' % PART, cv2.resize(pv, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 85])
print('merged', have, '->', OUT, '| uv bbox px', x0, x1, y0, y1)
