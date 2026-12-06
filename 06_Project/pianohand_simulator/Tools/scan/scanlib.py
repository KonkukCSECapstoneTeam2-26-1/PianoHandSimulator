"""Shared helpers for the scan-pack transfer experiments (read-only use of the pack)."""
import os, json
import numpy as np
PACK = '/Users/nunsori/Downloads/Ultimate_Male_Hand_Pack'
PROJ = '/Users/nunsori/Git/PianoHandSimulator/06_Project/pianohand_simulator'
SUB1 = 'OBJ/Sub Division Level 1'

def load_obj(path):
    """-> V (n,3), VT (m,2), faces as list of polygons [(vi, ti), ...] (0-based)."""
    V = []; VT = []; F = []
    for line in open(path, errors='replace'):
        if line.startswith('v '):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('vt '):
            VT.append([float(x) for x in line.split()[1:3]])
        elif line.startswith('f '):
            poly = []
            for tok in line.split()[1:]:
                p = tok.split('/')
                poly.append((int(p[0]) - 1, int(p[1]) - 1 if len(p) > 1 and p[1] else -1))
            F.append(poly)
    return np.array(V), np.array(VT), F

def triangulate(F):
    tv = []; tt = []
    for poly in F:
        for k in range(1, len(poly) - 1):
            tv.append([poly[0][0], poly[k][0], poly[k + 1][0]])
            tt.append([poly[0][1], poly[k][1], poly[k + 1][1]])
    return np.array(tv), np.array(tt)

def fist(i):
    return os.path.join(PACK, '01_Fist Sequence', SUB1, '%d.OBJ' % i)

def kabsch(A, B):
    """Rigid (R, t) minimising |R A + t - B|."""
    ca = A.mean(0); cb = B.mean(0)
    H = (A - ca).T @ (B - cb)
    U, S, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    R = Vt.T @ np.diag([1, 1, d]) @ U.T
    return R, cb - R @ ca

def ours():
    d = json.load(open(os.path.join(PROJ, 'Scripts', 'skin_bake_data.json')))
    names = [b['name'] for b in d['bones']]
    return d, names

def render(V, tris, view, up, size=700, colors=None, pts=None, zoom=None, labels=None):
    """Orthographic flat-shaded render looking ALONG `view` (camera at -view*inf). colors: per-vertex RGB 0..1.
    pts: list of (xyz, bgr) markers. zoom: (centre xyz, half extent). Returns BGR uint8 image."""
    import cv2
    view = np.asarray(view, float); view /= np.linalg.norm(view)
    up = np.asarray(up, float); right = np.cross(view, up); right /= np.linalg.norm(right); up2 = np.cross(right, view)
    P = np.stack([V @ right, V @ up2, V @ view], 1)
    if zoom is None:
        c = (P[:, :2].min(0) + P[:, :2].max(0)) / 2; h = (P[:, :2].max(0) - P[:, :2].min(0)).max() / 2 * 1.05
    else:
        zc = np.asarray(zoom[0], float); c = np.array([zc @ right, zc @ up2]); h = zoom[1]
    def px(p):
        return np.stack([(p[..., 0] - c[0]) / h * size / 2 + size / 2, size / 2 - (p[..., 1] - c[1]) / h * size / 2], -1)
    img = np.full((size, size, 3), 40, np.uint8)
    T3 = P[tris]; depth = T3[:, :, 2].mean(1); order = np.argsort(-depth)      # far first (larger along view = farther)
    n = np.cross(V[tris[:, 1]] - V[tris[:, 0]], V[tris[:, 2]] - V[tris[:, 0]]); n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    L = np.array([0.3, 0.5, -0.8]); Lw = L[0] * right + L[1] * up2 + L[2] * view; Lw /= np.linalg.norm(Lw)
    sh = np.clip(np.abs(n @ Lw), 0, 1) * 0.75 + 0.25
    P2 = px(T3[:, :, :2])
    for i in order:
        col = np.array([0.8, 0.7, 0.65]) if colors is None else colors[tris[i]].mean(0)
        c8 = tuple(int(x) for x in (col[::-1] * sh[i] * 255))
        cv2.fillConvexPoly(img, P2[i].astype(np.int32), c8, lineType=cv2.LINE_AA)
    if pts is not None:
        for k, (p, bgr) in enumerate(pts):
            q = px(np.array([np.asarray(p) @ right, np.asarray(p) @ up2])); cv2.circle(img, (int(q[0]), int(q[1])), 5, bgr, -1)
            if labels: cv2.putText(img, labels[k], (int(q[0]) + 6, int(q[1]) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, bgr, 1, cv2.LINE_AA)
    return img

def edges_from_faces(F, n):
    import scipy.sparse as sp
    I = []; J = []
    for poly in F:
        m = len(poly)
        for k in range(m):
            a = poly[k][0]; b = poly[(k + 1) % m][0]; I += [a, b]; J += [b, a]
    return I, J

def geodesic(V, F, sources):
    """Edge-graph shortest path distance from a set of source vertices."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import dijkstra
    I, J = edges_from_faces(F, len(V))
    # quads: add diagonals so distances are less grid-biased
    for poly in F:
        if len(poly) == 4:
            for a, b in ((poly[0][0], poly[2][0]), (poly[1][0], poly[3][0])):
                I += [a, b]; J += [b, a]
    W = np.linalg.norm(V[I] - V[J], axis=1)
    G = sp.coo_matrix((W, (I, J)), shape=(len(V), len(V))).tocsr()
    return dijkstra(G, directed=False, indices=list(sources), min_only=True)

def pose_files():
    out = [('fist%d' % i, fist(i)) for i in range(1, 6)]
    out.append(('claw', os.path.join(PACK, '03_Claw Pose', SUB1, 'Claw.OBJ')))
    out.append(('gun', os.path.join(PACK, '04_Gun Hold Pose', SUB1, 'Gun_Hold.OBJ')))
    return out

def imread(path):
    """BGR / grey numpy image; TGA through Pillow (OpenCV has no TGA reader)."""
    import cv2
    if path.lower().endswith('.tga'):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        a = np.asarray(Image.open(path).convert('RGB'))
        return a[:, :, ::-1].copy()
    return cv2.imread(path, cv2.IMREAD_UNCHANGED)
