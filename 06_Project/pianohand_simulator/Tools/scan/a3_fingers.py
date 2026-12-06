"""Fingertips and finger regions of the scan (open hand), from mesh geodesics only."""
import sys; sys.path.insert(0, sys.argv[1])
from scanlib import *
import cv2
out = sys.argv[2]
V, VT, F = load_obj(fist(1)); tv, tt = triangulate(F)
z = V[:, 2]
# wrist ring: vertices in a thin slab ~21 cm below the highest fingertip
src = np.where(np.abs(z - (z.max() - 0.21)) < 0.006)[0]
g = geodesic(V, F, src)
hand = z > z.max() - 0.21
# local maxima of geodesic distance = fingertips
I, J = edges_from_faces(F, len(V))
nb = [[] for _ in range(len(V))]
for a, b in zip(I, J): nb[a].append(b)
def ring(v, k):
    seen = {v}; fr = [v]
    for _ in range(k):
        nx = []
        for a in fr:
            for b in nb[a]:
                if b not in seen: seen.add(b); nx.append(b)
        fr = nx
    return seen
tips = [v for v in np.where(hand)[0] if g[v] >= max(g[list(ring(v, 4))])]
tips = sorted(tips, key=lambda v: -g[v])
# keep well separated ones
keep = []
for v in tips:
    if all(np.linalg.norm(V[v] - V[u]) > 0.02 for u in keep): keep.append(v)
keep = keep[:5]
print('tips', keep, [round(float(g[v]), 3) for v in keep]); print(V[keep].round(3))
# order: thumb = tip with the smallest z (lowest); the rest sorted by x
thumb = min(keep, key=lambda v: V[v, 2]); rest = [v for v in keep if v != thumb]
rest = sorted(rest, key=lambda v: abs(V[v, 0] - V[thumb, 0]))        # index is nearest to the thumb, pinky farthest
order = [thumb] + rest; names = ['thumb', 'index', 'middle', 'ring', 'pinky']
gt = np.stack([geodesic(V, F, [v]) for v in order], 1)               # geodesic distance from each tip
np.savez(out + '/fingers.npz', tips=np.array(order), gt=gt, gwrist=g)
c = V[hand].mean(0)
col = np.full((len(V), 3), 0.75); own = gt.argmin(1); pal = np.array([[1, .3, .3], [.3, 1, .3], [.3, .5, 1], [1, 1, .3], [1, .3, 1]])
m = gt.min(1) < 0.085
col[m] = pal[own[m]] * 0.7 + 0.3 * (1 - (gt.min(1)[m] / 0.085))[:, None]
ims = [render(V, tv, v, u, 640, colors=col, zoom=(c, 0.12), pts=[(V[t], (255, 255, 255)) for t in order], labels=names) for v, u in [((0, -1, 0), (0, 0, 1)), ((0, 1, 0), (0, 0, 1))]]
cv2.imwrite(out + '/scan_fingers.jpg', np.hstack(ims), [cv2.IMWRITE_JPEG_QUALITY, 85])
