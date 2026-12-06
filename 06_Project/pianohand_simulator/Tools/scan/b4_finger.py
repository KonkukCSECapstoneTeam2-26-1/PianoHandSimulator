"""Transfer the scan's maps for ONE finger onto our mesh UV (both poses), aligned crease-to-fold-line.
  usage: b4_finger.py <tools/scan> <workdir> <thumb|index|middle|ring|pinky> [RES=4096]
Writes <workdir>/finger_<name>.npz: per covered texel of OUR UV the colour (open, bent), the height band the mesh can
carry (geo, cm) and the finer residual (res, cm) for the normal map, the coverage mask and the triangle id.

Alignment: the palmar flexion crease is the one landmark both hands have at every joint.
  scan  : the crease = minimum of the palmar detail height near the estimated joint (coarse unroll)
  ours  : the fold line = centre of the baked joint band (T_PH_WrinkleMask G ~ 0) on the palmar side
Both joint centres are slid along the finger onto their crease, so crease maps to fold line and the skin that folds in
the scan is the skin that folds on our mesh."""
import sys, os, time; sys.path.insert(0, sys.argv[1])
from scanlib import *
from fingermap import *
from b0_setup import our_finger, scan_finger
import cv2
sdir = sys.argv[2]; NAME = sys.argv[3]; RES = int(sys.argv[4]) if len(sys.argv) > 4 else 4096
PX = 20.0; W = 1440
HP_MM = 4.0            # detail = displacement minus this Gaussian (keeps the fold pads, drops the cage-scale shape)
GEO_MM = 0.35          # the part of the detail a 0.7 mm vertex spacing can carry; the rest goes to the normal map
K_MM = {1: 3.01, 5: 4.78}                                   # mm per unit of each pose's displacement map (b3 calibration)
T0MIN = 0.6 if NAME == 'thumb' else 0.0                     # unroll the first segment only from here (thumb: metacarpal)
RAMP = (0.75, 0.95) if NAME == 'thumb' else (0.10, 0.30)    # coverage fades in over this part of the first segment
t0 = time.time()
tex = PACK + '/01_Fist Sequence/Textures/'

def wrapblur(a, sy, sx=None):
    sx = sy if sx is None else sx
    p = int(3 * sx) + 1; b = cv2.GaussianBlur(np.hstack([a[:, -p:], a, a[:, :p]]), (0, 0), sigmaX=sx, sigmaY=sy); return b[:, p:-p]

def unroll(fs, V1, tv, tt, VT, px, w, chunk=1500):
    lens = [fs.L[0] * (1 - T0MIN), fs.L[1], fs.L[2] * (1 - fs.TIP_FRAC), fs.L[2] * fs.TIP_FRAC * np.pi / 2]
    rows = [max(int(round(L * 1000 * px)), 2) for L in lens]; off = np.concatenate([[0], np.cumsum(rows)]); H = int(off[-1])
    th = (np.arange(w) + 0.5) / w * 2 * np.pi - np.pi
    seg = np.concatenate([np.full(n * w, k) for k, n in enumerate(rows)])
    t = np.concatenate([np.repeat((np.arange(n) + 0.5) / n, w) for n in rows]); t = np.where(seg == 0, T0MIN + t * (1 - T0MIN), t)
    thv = np.tile(th, H)
    o, dr = fs.rays(seg, t, thv); dist, tri, b1, b2 = ray_mesh(o, dr, V1, tv, chunk=chunk)
    o, dr = fs.rays(seg, t, thv, rho=np.where(np.isfinite(dist), dist, 0.008)); dist, tri, b1, b2 = ray_mesh(o, dr, V1, tv, chunk=chunk)
    ok = tri >= 0; uv = np.zeros((len(seg), 2)); tr = tt[tri[ok]]
    uv[ok] = VT[tr[:, 0]] * (1 - b1[ok] - b2[ok])[:, None] + VT[tr[:, 1]] * b1[ok][:, None] + VT[tr[:, 2]] * b2[ok][:, None]
    return uv, ok, dist, rows, off, H

def sampler(uv, H, w):
    def f(path):
        im = imread(path); h, ww = im.shape[:2]
        mx = (uv[:, 0] * ww - 0.5).astype(np.float32).reshape(H, w); my = ((1 - uv[:, 1]) * h - 0.5).astype(np.float32).reshape(H, w)
        return cv2.remap(im, mx, my, cv2.INTER_LINEAR)
    return f

# ---------- 0. our finger: texels, fold lines ----------
fo0, d, names = our_finger(NAME)
pos = np.array(d['pos']); tris = np.array(d['tris']); uvs = np.array(d['uvs'])
ib = [names.index('%s_0%d_r' % (NAME, i)) for i in (1, 2, 3)]
wgt = np.array([sum(x[1] for x in ws if x[0] in ib) for ws in d['weights']])
sel = np.where((wgt[tris] > 0.02).any(1))[0]
P = np.zeros((RES, RES, 3), np.float32); TID = np.full((RES, RES), -1, np.int32)
for ti in sel:
    pts = uvs[ti] * RES
    x0, y0 = np.maximum(np.floor(pts.min(0)).astype(int) - 1, 0); x1, y1 = np.minimum(np.ceil(pts.max(0)).astype(int) + 1, RES)
    if x1 <= x0 or y1 <= y0: continue
    gx_, gy_ = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    (ax, ay), (bx, by), (cx, cy) = pts; det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(det) < 1e-12: continue
    l0 = ((by - cy) * (gx_ - cx) + (cx - bx) * (gy_ - cy)) / det; l1 = ((cy - ay) * (gx_ - cx) + (ax - cx) * (gy_ - cy)) / det; l2 = 1 - l0 - l1
    ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
    pp = l0[..., None] * pos[tris[ti, 0]] + l1[..., None] * pos[tris[ti, 1]] + l2[..., None] * pos[tris[ti, 2]]
    P[y0:y1, x0:x1][ins] = pp[ins]; TID[y0:y1, x0:x1][ins] = ti
cov = TID >= 0; ys, xs = np.where(cov); Pq = P[ys, xs].astype(np.float64)
sg, tq, thq = fo0.encode(Pq)
M = cv2.imread(PROJ + '/Textures/T_PH_WrinkleMask.png', cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535.0     # BGRA
ms = M.shape[0]; mx = np.clip(((xs + 0.5) / RES * ms).astype(int), 0, ms - 1); my = np.clip(((ys + 0.5) / RES * ms).astype(int), 0, ms - 1)
band = M[my, mx, 2]; gdist = M[my, mx, 1] * 2.0                                # cm to the band centre (S_RANGE = 2.0)
sP = np.where(sg == 0, (tq - 1) * fo0.L[0], np.where(sg == 1, tq * fo0.L[1], fo0.L[1] + tq * fo0.L[2])) * 10   # mm from joint 1
palm = np.abs(thq) > np.radians(140)
ours_c = [0.0, 0.0, 0.0]
for k, offm in ((1, 0.0), (2, fo0.L[1] * 10)):
    m = palm & (np.abs(sP - offm) < 8) & (gdist < 0.08) & (band > 0.2) & (sg < 3)
    if m.sum() > 200: ours_c[k] = float(np.clip((band[m] * (sP[m] - offm)).sum() / band[m].sum(), -6, 6))
# 12-06: measured but NOT applied. The band-centre estimate came out at the clamp (-6 mm) on some joints and found
# nothing on others, while the bone positions were verified on the index finger (crease on the fold, knuckle patch on
# the apex at 90 degrees). Our joints stay at the bones.
ours_meas = list(ours_c); ours_c = [0.0, 0.0, 0.0]
e_o = unit(fo0.P[3] - fo0.P[0]); Jo = fo0.P[:3].copy()
for k in range(3): Jo[k] = Jo[k] + e_o * ours_c[k] * 0.1
fo = Finger(Jo, fo0.P[3], fo0.d[1], fo0.r[1])
sg, tq, thq = fo.encode(Pq); tq = np.clip(tq, 0, 1)

# ---------- 1. scan finger: creases from a coarse unroll, then the full unroll ----------
fs0, V1, VT, F, f, j = scan_finger(sdir, NAME)
tv, tt = triangulate(F); finmask = np.zeros(len(V1), bool); finmask[j['fin']] = True
keep = finmask[tv].all(1); tv = tv[keep]; tt = tt[keep]
PXc, Wc = 5.0, 360
uvc, okc, distc, rowsc, offc, Hc = unroll(fs0, V1, tv, tt, VT, PXc, Wc, chunk=3000)
dc = sampler(uvc, Hc, Wc)(tex + 'Displacement/1_Displacement.tif').astype(np.float32) / 65535.0
hc = (dc - wrapblur(dc, 2.5 * PXc)) * K_MM[1]
thc = (np.arange(Wc) + 0.5) / Wc * 2 * np.pi - np.pi; pc = np.abs(thc) > np.radians(140)
vc = okc.reshape(Hc, Wc)[:, pc]; prof = np.where(vc, hc[:, pc], 0).sum(1) / np.maximum(vc.sum(1), 1)
prof = cv2.GaussianBlur(prof[:, None], (0, 0), 0.4 * PXc)[:, 0]
scan_c = [0.0, 0.0, 0.0]
for k in (1, 2):
    lo = int(max(offc[k] - 7 * PXc, 0)); hi = int(min(offc[k] + 7 * PXc, Hc))
    r = lo + int(np.argmin(prof[lo:hi]))
    # a real crease is a groove: without one near the joint (thumb MCP) the estimated centre stays
    scan_c[k] = float((r + 0.5 - offc[k]) / PXc) if prof[r] < -0.025 else 0.0
print('%s: crease offsets (mm, + = towards the tip)  ours (measured, not applied) [joint2 %+.1f, joint3 %+.1f]  scan [joint2 %+.1f (depth %.2f), joint3 %+.1f (depth %.2f)]  | %.0f s'
      % (NAME, ours_meas[1], ours_meas[2], scan_c[1], prof[int(offc[1] + scan_c[1] * PXc)], scan_c[2], prof[int(offc[2] + scan_c[2] * PXc)], time.time() - t0))
SHIFT = (0.0, round(scan_c[1], 1), round(scan_c[2], 1))
fs, V1, VT, F, f, j = scan_finger(sdir, NAME, SHIFT)
cache = sdir + '/unroll2_%s_%g_%g_%d_%d_%g.npz' % (NAME, SHIFT[1], SHIFT[2], int(PX), W, T0MIN)
if os.path.exists(cache):
    z = np.load(cache); uv = z['uv']; ok = z['ok']; dist = z['dist']; rows = z['rows'].tolist(); off = z['off']; H = int(off[-1])
else:
    uv, ok, dist, rows, off, H = unroll(fs, V1, tv, tt, VT, PX, W)
    np.savez(cache, uv=uv, ok=ok, dist=dist, rows=np.array(rows), off=off)
valid = ok.reshape(H, W); rho_mm = float(np.median(dist[ok]) * 1000)
print('%s: unroll %d x %d, misses %.1f%%, median radius %.1f mm, lengths scan %s cm / ours %s cm | %.0f s'
      % (NAME, H, W, 100 * (~ok).mean(), rho_mm, np.round(fs.L * 100, 2).tolist(), np.round(fo.L, 2).tolist(), time.time() - t0))
samp = sampler(uv, H, W); xs_per_mm = W / (2 * np.pi * rho_mm)

# ---------- 2. our texels -> strip coordinates ----------
tt0 = np.where(sg == 0, np.clip((tq - T0MIN) / (1 - T0MIN), 0, 1), tq)
row = (off[sg] + tt0 * np.array(rows)[sg] - 0.5).astype(np.float32); row = np.clip(row, off[sg], off[sg + 1] - 1).astype(np.float32)
colx = ((thq + np.pi) / (2 * np.pi) * W - 0.5).astype(np.float32) + 2
def lookup(img):
    pad = np.hstack([img[:, -2:], img, img[:, :2]])
    n = len(colx); CH = 30000; m = (n + CH - 1) // CH * CH
    cx = np.zeros(m, np.float32); cy = np.zeros(m, np.float32); cx[:n] = colx; cy[:n] = row
    r = cv2.remap(pad, cx.reshape(-1, CH), cy.reshape(-1, CH), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return r.reshape((m,) + r.shape[2:])[:n]
THUMB = NAME == 'thumb'
if THUMB:   # the metacarpal lies inside the palm: nothing of segment 0, and the proximal phalanx only past the web
    ramp = np.where(sg == 0, 0.0, np.where(sg == 1, np.clip((tq - 0.2) / 0.3, 0, 1), 1.0))
else:
    ramp = np.where(sg == 0, np.clip((tq - RAMP[0]) / (RAMP[1] - RAMP[0]), 0, 1), 1.0)
S = {}; bad = np.zeros((H, W), np.float32)
for pose in (1, 5):
    # 12-06: the thumb of the fist scan lies pressed against the fingers - its relief is contact dents, not flexion
    # folds. The thumb keeps the open-hand relief for both ends and the dorsal IP patch is ironed analytically below.
    src = 1 if THUMB else pose
    col = samp(tex + 'Colour/8K JPG/%d_Colour.jpg' % src)[:, :, :3]
    dsp = samp(tex + 'Displacement/%d_Displacement.tif' % src).astype(np.float32) / 65535.0
    h = (dsp - wrapblur(dsp, HP_MM * PX, HP_MM * xs_per_mm)) * K_MM[src]                 # mm
    geo = wrapblur(h, GEO_MM * PX, GEO_MM * xs_per_mm); res = h - geo
    # where a ray lands on the web / the neighbouring finger the "detail" is streaks of +-1 mm and more; real folds
    # stay under ~0.4 mm RMS over a 2 mm window. Those places are dropped from the coverage.
    rms = np.sqrt(wrapblur(geo * geo, 2.0 * PX, 2.0 * xs_per_mm)); bad = np.maximum(bad, np.clip((rms - 0.5) / 0.4, 0, 1))
    S[pose] = (col, geo, res)
    print('%s pose %d: geo band std %.3f mm (1%%..99%% %+.2f..%+.2f), residual std %.3f mm' % (NAME, pose, geo[valid].std(), *np.percentile(geo[valid], [1, 99]), res[valid].std()))
good = 1.0 - np.clip(wrapblur(np.maximum(bad, (~valid).astype(np.float32)), 1.5 * PX, 1.5 * xs_per_mm) * 2.5, 0, 1)
print('%s: rejected as streaks %.1f%% of the strip' % (NAME, 100 * (good < 0.5).mean()))
mask = ramp * lookup(good.astype(np.float32))
mask = (mask * mask * (3 - 2 * mask)).astype(np.float32)
out = dict(ys=ys.astype(np.int32), xs=xs.astype(np.int32), tid=TID[ys, xs], mask=mask)
iron = np.ones(len(ys), np.float32)
if THUMB:
    dj = np.where(sg == 1, (1 - tq) * fo.L[1], np.where(sg == 2, tq * fo.L[2], 9.0))             # cm to the IP joint
    iron = (1 - 0.8 * np.exp(-(dj / 0.6) ** 2) * np.clip((np.cos(thq) + 0.2) / 0.7, 0, 1)).astype(np.float32)
prev = []
for pose in (1, 5):
    col, geo, res = S[pose]; k = iron if pose == 5 else 1.0
    out['C%d' % pose] = lookup(col); out['Hg%d' % pose] = (lookup(geo * good) * 0.1 * k).astype(np.float32); out['Hr%d' % pose] = (lookup(res * good) * 0.1 * k).astype(np.float32)
    prev.append(np.hstack([col[::-1], np.repeat(np.clip(128 + (geo * good)[::-1] / 0.4 * 127, 0, 255).astype(np.uint8)[:, :, None], 3, 2)]))
np.savez(sdir + '/finger_%s.npz' % NAME, **out)
pv = np.hstack(prev); cv2.imwrite(sdir + '/strip_%s.jpg' % NAME, cv2.resize(pv, None, fx=0.3, fy=0.3, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 85])
print('%s: %d texels, covered (mask > 0.5) %d | %.0f s' % (NAME, len(ys), int((mask > 0.5).sum()), time.time() - t0))
