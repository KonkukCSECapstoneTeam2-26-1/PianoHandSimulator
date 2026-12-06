"""Finger parametrisation shared by both hands: (segment, t along the phalanx, angle around it), anatomical frames.
A point on one hand's finger maps to the point with the same coordinates on the other hand's finger, so joints land on
joints whatever the two fingers' lengths, thickness and pose."""
import numpy as np

def unit(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)

class Finger:
    TIP_FRAC = 0.30          # the last 30 % of the distal piece is a spherical cap around a centre on the axis

    def __init__(self, J, tip, dorsal_hint, radial_hint):
        """J: (3,3) MCP, PIP, DIP centres; tip: fingertip; dorsal_hint: any vector on the back-of-finger side;
        radial_hint: any vector towards the thumb side."""
        self.P = np.vstack([J, tip[None]])                    # 4 points
        self.e = unit(self.P[1:] - self.P[:-1])               # 3 segment axes
        self.L = np.linalg.norm(self.P[1:] - self.P[:-1], axis=1)
        self.d = []; self.r = []
        for k in range(3):
            d = dorsal_hint - (dorsal_hint @ self.e[k]) * self.e[k]; d = unit(d)
            r = radial_hint - (radial_hint @ self.e[k]) * self.e[k] - (radial_hint @ d) * d; r = unit(r)
            self.d.append(d); self.r.append(r)
        self.d = np.array(self.d); self.r = np.array(self.r)
        # bisector planes at PIP and DIP (unit normals), plus flat end planes at MCP and at the cap centre
        self.nb = [self.e[0], unit(self.e[0] + self.e[1]), unit(self.e[1] + self.e[2]), self.e[2]]
        self.cap = self.P[3] - self.TIP_FRAC * self.L[2] * self.e[2]          # cap centre
        self.pb = [self.P[0], self.P[1], self.P[2], self.cap]                # a point on each plane

    def _limits(self, k, q):
        """Axial coordinate (from P[k] along e[k]) of the lower / upper plane of segment k on the line with offset q."""
        out = []
        for j in (k, k + 1):
            n = self.nb[j]; p0 = self.pb[j]
            # (P[k] + s e + q - p0) . n = 0
            out.append(-(((self.P[k] - p0) + q) @ n) / (self.e[k] @ n))
        return out[0], out[1]

    def encode(self, p):
        """p (n,3) -> seg (n,) in 0..3 (3 = cap), t (n,), th (n,) angle from dorsal towards radial, plus for the cap the
        polar angle phi from the axis in t (0 at the junction plane .. 1 at the pole)."""
        n = len(p); seg = np.zeros(n, int)
        s1 = (p - self.pb[1]) @ self.nb[1]; s2 = (p - self.pb[2]) @ self.nb[2]; s3 = (p - self.pb[3]) @ self.nb[3]
        seg[s1 > 0] = 1; seg[(s1 > 0) & (s2 > 0)] = 2; seg[(s1 > 0) & (s2 > 0) & (s3 > 0)] = 3
        t = np.zeros(n); th = np.zeros(n)
        for k in range(3):
            m = seg == k
            if not m.any(): continue
            x = p[m] - self.P[k]; s = x @ self.e[k]; q = x - s[:, None] * self.e[k]
            lo, hi = self._limits(k, q)
            t[m] = (s - lo) / (hi - lo); th[m] = np.arctan2(q @ self.r[k], q @ self.d[k])
        m = seg == 3
        if m.any():
            x = unit(p[m] - self.cap); a = x @ self.e[2]
            th[m] = np.arctan2(x @ self.r[2], x @ self.d[2]); t[m] = np.arcsin(np.clip(a, 0, 1)) / (np.pi / 2)
        return seg, t, th

    def rays(self, seg, t, th, rho=None):
        """Ray origin / direction whose first hit with this finger's surface is the point with those coordinates.
        rho: current estimate of the surface distance from the axis (for the bisector correction); None = on the axis."""
        n = len(seg); o = np.zeros((n, 3)); dirs = np.zeros((n, 3))
        for k in range(3):
            m = seg == k
            if not m.any(): continue
            dv = np.cos(th[m])[:, None] * self.d[k] + np.sin(th[m])[:, None] * self.r[k]
            q = dv * (0.0 if rho is None else rho[m][:, None])
            lo, hi = self._limits(k, q)
            s = lo + t[m] * (hi - lo)
            o[m] = self.P[k] + s[:, None] * self.e[k]; dirs[m] = dv
        m = seg == 3
        if m.any():
            phi = t[m] * np.pi / 2
            dv = np.cos(th[m])[:, None] * self.d[2] + np.sin(th[m])[:, None] * self.r[2]
            dirs[m] = np.cos(phi)[:, None] * dv + np.sin(phi)[:, None] * self.e[2]; o[m] = self.cap
        return o, dirs

def ray_mesh(o, d, V, tris, chunk=4000):
    """First hit of each ray with the triangle mesh (Moller-Trumbore, vectorised). Returns dist (inf = miss), tri, (b1, b2)."""
    A = V[tris[:, 0]]; E1 = V[tris[:, 1]] - A; E2 = V[tris[:, 2]] - A
    N = len(o); dist = np.full(N, np.inf); tri = np.full(N, -1); b1 = np.zeros(N); b2 = np.zeros(N)
    for i in range(0, N, chunk):
        oo = o[i:i + chunk][:, None, :]; dd = d[i:i + chunk][:, None, :]
        P = np.cross(dd, E2[None]); det = (E1[None] * P).sum(-1)
        ok = np.abs(det) > 1e-14; inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        Tv = oo - A[None]; uu = (Tv * P).sum(-1) * inv
        Q = np.cross(Tv, E1[None]); vv = (dd * Q).sum(-1) * inv; tt = (E2[None] * Q).sum(-1) * inv
        hit = ok & (uu >= -1e-6) & (vv >= -1e-6) & (uu + vv <= 1 + 1e-6) & (tt > 1e-9)
        tt = np.where(hit, tt, np.inf); j = tt.argmin(1); r = np.arange(len(j))
        dist[i:i + chunk] = tt[r, j]; tri[i:i + chunk] = np.where(np.isfinite(tt[r, j]), j, -1); b1[i:i + chunk] = uu[r, j]; b2[i:i + chunk] = vv[r, j]
    return dist, tri, b1, b2
