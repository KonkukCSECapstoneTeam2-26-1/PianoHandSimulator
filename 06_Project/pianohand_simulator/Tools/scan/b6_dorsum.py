"""Back of the hand: the scan's bone / tendon / vein relief and skin folds, transferred into OUR UV space.
  usage: b6_dorsum.py <tools/scan> <workdir> [RES=4096]
The dorsum is close to a plane, so both hands get the same planar chart: origin on the index MCP, v along the MCP row
(index -> pinky, the four MCP joints of one hand map onto the four of the other), u from the MCP row towards the wrist.
The scan's mesh is a ~5 mm cage, so tendons and veins live in its displacement map: the relief is that map minus an
8 mm Gaussian (fingers use 4 mm - folds only). Writes <workdir>/finger_dorsum.npz in the format of b4_finger.py."""
import sys, os, time; sys.path.insert(0, sys.argv[1])
from scanlib import *
from fingermap import *
from b0_setup import *
import cv2
from scipy import ndimage
sdir = sys.argv[2]; RES = int(sys.argv[3]) if len(sys.argv) > 3 else 4096
SIDE = sys.argv[4] if len(sys.argv) > 4 else 'dorsum'      # 'dorsum' or 'palm': same chart, seen from the other side
SG = 1.0 if SIDE == 'dorsum' else -1.0
PX = 10.0; HP_MM = 8.0; GEO_MM = 0.35; K_MM = 3.01
FN4 = ['index', 'middle', 'ring', 'pinky']; t0 = time.time()
tex = PACK + '/01_Fist Sequence/Textures/'
ss = lambda x, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))

def vnormals(V, tris):
    fn = np.cross(V[tris[:, 1]] - V[tris[:, 0]], V[tris[:, 2]] - V[tris[:, 0]]); N = np.zeros_like(V)
    for k in range(3): np.add.at(N, tris[:, k], fn)
    N = unit(N); fn = unit(fn)
    # outward whatever the winding: our bake mesh is wound the other way round from the scan
    if ((V - V.mean(0)) * N).sum() < 0: N = -N; fn = -fn
    return N, fn

def chart(M, n0, e0, V, VN):
    """-> origin, x (towards the wrist), a (index -> pinky), n (dorsal). Plane fitted to the dorsum's own vertices."""
    a = unit(M[3] - M[0]); n = unit(n0 - (n0 @ a) * a)
    for _ in range(3):
        x = unit(np.cross(a, n)); x = x if x @ e0 < 0 else -x
        u = (V - M[0]) @ x; v = (V - M[0]) @ a; W = (M[3] - M[0]) @ a
        s = (u > 5) & (u < 55) & (v > -3) & (v < W + 3) & (VN @ n > 0.5)
        c = V[s].mean(0); nn = np.linalg.svd(V[s] - c)[2][2]; n = nn if nn @ n > 0 else -nn
        a = unit(a - (a @ n) * n)
    x = unit(np.cross(a, n)); x = x if x @ e0 < 0 else -x
    return M[0], x, a, n, int(s.sum())

# ---------- our hand (mm) ----------
d, names = ours(); pos = np.array(d['pos']) * 10.0; tris = np.array(d['tris']); uvs = np.array(d['uvs'])
B = {b['name']: b for b in d['bones']}
fo = {nm: our_finger(nm)[0] for nm in FN4}
Mo = np.array([fo[nm].P[0] for nm in FN4]) * 10.0
VNo, FNo = vnormals(pos, tris)
Oo, xo, ao, no, cnt_o = chart(Mo, unit(sum(fo[nm].d[0] for nm in FN4)), unit(sum(fo[nm].e[0] for nm in FN4)), pos, VNo)
wrist_u = float((np.array(B['hand_r']['pos']) * 10.0 - Oo) @ xo)
muo = (Mo - Oo) @ xo; mvo = (Mo - Oo) @ ao

# ---------- scan hand (mm) ----------
sf = {nm: scan_finger(sdir, nm) for nm in FN4}
V1 = sf['index'][1] * 1000.0; VT = sf['index'][2]; F = sf['index'][3]; tv, tt = triangulate(F)
Ms = np.array([sf[nm][0].P[0] for nm in FN4]) * 1000.0
VNs, FNs = vnormals(V1, tv)
Os, xs_, as_, ns, cnt_s = chart(Ms, unit(sum(sf[nm][0].d[0] for nm in FN4)), unit(sum(sf[nm][0].e[0] for nm in FN4)), V1, VNs)
mus = (Ms - Os) @ xs_; mvs = (Ms - Os) @ as_
S = float((mvs[3] - mvs[0]) / (mvo[3] - mvo[0]))
print('chart: ours %d verts, MCP row v %s u %s, wrist u %.1f mm | scan %d verts, v %s u %s | scan/ours scale %.3f'
      % (cnt_o, np.round(mvo, 1).tolist(), np.round(muo, 1).tolist(), wrist_u, cnt_s, np.round(mvs, 1).tolist(), np.round(mus, 1).tolist(), S))

# the four charts: back / palm look along the plane normal, ulnar / radial look across the hand (second axis = thickness)
LAT = SIDE in ('ulnar', 'radial'); K = 3 if SIDE == 'ulnar' else 0
if LAT:
    sg2 = 1.0 if SIDE == 'ulnar' else -1.0
    do, wo, Wo = ao * sg2, no, Mo[K]; ds, ws_, Ws = as_ * sg2, ns, Ms[K]
else:
    do, wo, Wo = no * SG, ao, Oo; ds, ws_, Ws = ns * SG, as_, Os
uW = float((Ws - Os) @ xs_)
def to_scan(u, v):
    if LAT: return (u - muo[K]) * S + mus[K], v * S
    co = np.interp(v, mvo, muo)
    vs = np.where(v < mvo[0], mvs[0] + (v - mvo[0]) * S, np.where(v > mvo[3], mvs[3] + (v - mvo[3]) * S, np.interp(v, mvo, mvs)))
    return (u - co) * S + np.interp(vs, mvs, mus), vs

# ---------- scan chart: rays from above the back of the hand ----------
U0, U1 = -30.0, 135.5     # fixed, so the ray-cast cache does not depend on our hand; reaches past the wrist
V0, V1r = (-35.0, 35.0) if LAT else (mvs[0] - 45.0, mvs[3] + 25.0)
H = int((U1 - U0) * PX); W = int((V1r - V0) * PX)
cache = sdir + '/%s_chart_%d_%d_%d.npz' % (SIDE, H, W, int(PX))
if os.path.exists(cache):
    z = np.load(cache); uv = z['uv']; ok = z['ok']
else:
    gu, gv = np.meshgrid(U0 + (np.arange(H) + 0.5) / PX, V0 + (np.arange(W) + 0.5) / PX, indexing='ij')
    o = Ws + (gu.reshape(-1, 1) - uW) * xs_ + gv.reshape(-1, 1) * ws_ + ds * 120.0; dr = np.repeat(-ds[None], H * W, 0)
    tc = V1[tv].mean(1); tu = (tc - Os) @ xs_; tw = (tc - Ws) @ ws_
    keep = (tu > U0 - 15) & (tu < U1 + 15) & (tw > V0 - 15) & (tw < V1r + 15) & (FNs @ ds > 0.0)
    dist, tri, b1, b2 = ray_mesh(o, dr, V1, tv[keep], chunk=4000)
    ok = (tri >= 0); ok[ok] &= (FNs[keep][tri[ok]] @ ds > 0.25)
    uv = np.zeros((H * W, 2)); tr = tt[keep][tri[ok]]
    uv[ok] = VT[tr[:, 0]] * (1 - b1[ok] - b2[ok])[:, None] + VT[tr[:, 1]] * b1[ok][:, None] + VT[tr[:, 2]] * b2[ok][:, None]
    np.savez(cache, uv=uv, ok=ok)
valid = ok.reshape(H, W)
print('scan chart %d x %d (%.0f x %.0f mm), hit %.1f%% | %.0f s' % (H, W, H / PX, W / PX, 100 * valid.mean(), time.time() - t0))
def samp(path):
    im = imread(path); h, ww = im.shape[:2]
    return cv2.remap(im, (uv[:, 0] * ww - 0.5).astype(np.float32).reshape(H, W), ((1 - uv[:, 1]) * h - 0.5).astype(np.float32).reshape(H, W), cv2.INTER_LINEAR)
col = samp(tex + 'Colour/8K JPG/1_Colour.jpg')[:, :, :3]
dsp = samp(tex + 'Displacement/1_Displacement.tif').astype(np.float32) / 65535.0
idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True); dsp = dsp[idx[0], idx[1]]     # misses: nearest hit
h = (dsp - cv2.GaussianBlur(dsp, (0, 0), HP_MM * PX)) * K_MM
geo = cv2.GaussianBlur(h, (0, 0), GEO_MM * PX); res = h - geo
rms = np.sqrt(cv2.GaussianBlur(geo * geo, (0, 0), 3.0 * PX)); bad = np.clip((rms - 1.2) / 0.8, 0, 1)
good = 1.0 - np.clip(cv2.GaussianBlur(np.maximum(bad, (~valid).astype(np.float32)), (0, 0), 2.0 * PX) * 2.5, 0, 1)
print('relief (mm): geo std %.3f, 1%%..99%% %+.2f..%+.2f, residual std %.3f | rejected %.1f%%'
      % (geo[valid].std(), *np.percentile(geo[valid], [1, 99]), res[valid].std(), 100 * (good < 0.5).mean()))

# ---------- our texels ----------
u_v = (pos - Oo) @ xo; v_v = (pos - Oo) @ ao
near = (u_v > -30) & (u_v < wrist_u + 45) & (VNo @ do > 0.05)
P = np.zeros((RES, RES, 3), np.float32); Nn = np.zeros((RES, RES, 3), np.float32); TID = np.full((RES, RES), -1, np.int32)
for ti in np.where(near[tris].any(1))[0]:
    pts = uvs[ti] * RES
    x0, y0 = np.maximum(np.floor(pts.min(0)).astype(int) - 1, 0); x1, y1 = np.minimum(np.ceil(pts.max(0)).astype(int) + 1, RES)
    if x1 <= x0 or y1 <= y0: continue
    gx_, gy_ = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    (ax, ay), (bx, by), (cx, cy) = pts; det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(det) < 1e-12: continue
    l0 = ((by - cy) * (gx_ - cx) + (cx - bx) * (gy_ - cy)) / det; l1 = ((cy - ay) * (gx_ - cx) + (ax - cx) * (gy_ - cy)) / det; l2 = 1 - l0 - l1
    ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6); i0, i1, i2 = tris[ti]
    P[y0:y1, x0:x1][ins] = (l0[..., None] * pos[i0] + l1[..., None] * pos[i1] + l2[..., None] * pos[i2])[ins]
    Nn[y0:y1, x0:x1][ins] = (l0[..., None] * VNo[i0] + l1[..., None] * VNo[i1] + l2[..., None] * VNo[i2])[ins]
    TID[y0:y1, x0:x1][ins] = ti
ys, xs = np.where(TID >= 0); Pq = P[ys, xs].astype(np.float64); Nq = unit(Nn[ys, xs].astype(np.float64))
uo = (Pq - Oo) @ xo; vo = (Pq - Wo) @ wo; us, vs = to_scan(uo, vo)
row = ((us - U0) * PX - 0.5).astype(np.float32); colx = ((vs - V0) * PX - 0.5).astype(np.float32)
def lookup(img):
    n = len(row); CH = 30000; m = (n + CH - 1) // CH * CH
    cx = np.zeros(m, np.float32); cy = np.zeros(m, np.float32); cx[:n] = colx; cy[:n] = row
    r = cv2.remap(img, cx.reshape(-1, CH), cy.reshape(-1, CH), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return r.reshape((m,) + r.shape[2:])[:n]
face = ss(Nq @ do, 0.30, 0.60) * (1 - ss(uo, wrist_u + 18, wrist_u + 30)) * lookup(good.astype(np.float32))
if SIDE == 'ulnar':      # the edge of the hand below the little finger, down to the wrist (the finger itself has its own chart)
    mask = face * ss(uo - muo[K], -12, -4)
elif SIDE == 'radial':   # the thumb hides this side of the scan above the wrist: wrist only
    mask = face * ss(uo, wrist_u - 14, wrist_u - 4)
else:
    rel = uo - np.interp(vo, mvo, muo)                                   # mm behind the MCP row
    # radial edge: tight on the back (the scan's thumb web overlaps the chart) and on the palm (thenar: the scan's
    # thumb base does not sit where ours does, its ridges landed on our thumb-root fold)
    RAD = (-9, -1) if SIDE == 'dorsum' else (-14, -6)
    mask = face * ss(rel, -25, -15) * ss(vo, mvo[0] + RAD[0], mvo[0] + RAD[1]) * (1 - ss(vo, mvo[3] + 6, mvo[3] + 14))
mask = mask.astype(np.float32)
C = lookup(col); Hg = (lookup(geo * good) * 0.1).astype(np.float32); Hr = (lookup(res * good) * 0.1).astype(np.float32)
np.savez(sdir + '/finger_%s.npz' % SIDE, ys=ys.astype(np.int32), xs=xs.astype(np.int32), tid=TID[ys, xs], mask=mask, C1=C, C5=C, Hg1=Hg, Hg5=Hg, Hr1=Hr, Hr5=Hr)
# preview: the scan chart (colour | relief) with the MCP joints, and where OUR joints land in it
pv = np.hstack([col, np.repeat(np.clip(128 + geo * good / 1.0 * 127, 0, 255).astype(np.uint8)[:, :, None], 3, 2)])
if not LAT:
  for k in range(4):
    for off in (0, W):
        cv2.circle(pv, (int((mvs[k] - V0) * PX) + off, int((mus[k] - U0) * PX)), 12, (0, 0, 255), 3)
cv2.imwrite(sdir + '/strip_%s.jpg' % SIDE, cv2.resize(pv, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 85])
print('%s: %d texels, covered (mask > 0.5) %d | %.0f s' % (SIDE, len(ys), int((mask > 0.5).sum()), time.time() - t0))
