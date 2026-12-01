"""The object estimator: a full six-state constant-velocity Kalman filter.

Read predict() first: position advances by velocity * elapsed time. update()
then corrects that guess using a measured 3D surface point. This is not a
model of a book's center of mass, nor does it estimate orientation.
"""

import numpy as np


class CVFilter:
    def __init__(self, acceleration_sigma=1.0, measurement_sigma=0.03):
        self.x = None
        self.P = np.eye(6)
        self.q = acceleration_sigma**2
        self.R = np.eye(3) * measurement_sigma**2
        self.t = None
        self.rejections = 0

    def step(self, t, measurement=None):
        if not np.isfinite(t):
            raise ValueError("Timestamp must be finite")
        z = None if measurement is None else np.asarray(measurement, float)
        if z is not None and (z.shape != (3,) or not np.isfinite(z).all()):
            raise ValueError("Measurement must be a finite 3-vector")
        if self.x is None:
            if z is None:
                return None
            self.x = np.r_[z, np.zeros(3)]
            self.P = np.diag([0.01] * 3 + [1.0] * 3)
            self.t = t
            return self.x.copy()
        dt = t - self.t
        if dt <= 0:
            raise ValueError("Timestamps must increase")
        if dt > 1.0:
            # A long gap should not be mistaken for a confident continuation.
            self.x = None
            return self.step(t, z)
        F = np.eye(6)
        F[:3, 3:] = np.eye(3) * dt
        # Continuous white acceleration integrated over the actual time step.
        Q = self.q * np.block(
            [
                [np.eye(3) * dt**3 / 3, np.eye(3) * dt**2 / 2],
                [np.eye(3) * dt**2 / 2, np.eye(3) * dt],
            ]
        )
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q
        self.t = t
        if z is not None:
            H = np.c_[np.eye(3), np.zeros((3, 3))]
            residual = z - H @ self.x
            S = H @ self.P @ H.T + self.R
            # Mahalanobis gating rejects implausible jumps (e.g. depth on wall).
            if residual @ np.linalg.solve(S, residual) < 16.27:
                K = np.linalg.solve(S, H @ self.P).T
                self.x += K @ residual
                A = np.eye(6) - K @ H
                # Joseph form avoids losing positive covariance to roundoff.
                self.P = A @ self.P @ A.T + K @ self.R @ K.T
            else:
                self.rejections += 1
        return self.x.copy()


def unproject(uv, depth, K, world_from_camera):
    """Raw image pixels -> ARKit camera (right/up/back) -> world meters.

    OpenCV has right/down/forward axes. ARKit has right/up/back axes, so
    negate y and z exactly once. K must describe the raw, unrotated image.
    """
    if depth <= 0 or not np.isfinite(depth):
        raise ValueError("Invalid depth")
    ray = np.linalg.solve(np.asarray(K), [*uv, 1.0]) * depth
    return (np.asarray(world_from_camera) @ np.r_[ray * [1, -1, -1], 1])[:3]


def robust_depth(depth, confidence, box):
    """Median of the central half of a normalized top-left-origin rectangle.

    A robust statistic reduces edge/background contamination; it cannot know
    whether a hand covers the center. The UI must expose what was sampled.
    """
    h, w = depth.shape
    x, y, bw, bh = box
    x0, x1 = np.clip(np.array([x + bw * 0.25, x + bw * 0.75]) * w, 0, w).astype(int)
    y0, y1 = np.clip(np.array([y + bh * 0.25, y + bh * 0.75]) * h, 0, h).astype(int)
    d = depth[y0:y1, x0:x1]
    c = confidence[y0:y1, x0:x1]
    v = d[(c >= 1) & np.isfinite(d) & (d > 0.1) & (d < 8)]
    return float(np.median(v)) if len(v) >= 9 else None


def align_trajectory(estimated, reference, scale=False):
    """Umeyama alignment. Sim(3) for monocular VO; SE(3) for metric VIO.

    Alignment removes arbitrary origin/orientation. Fitting scale to a metric
    result would conceal scale error, so the default deliberately forbids it.
    """
    a, b = np.asarray(estimated), np.asarray(reference)
    if a.shape != b.shape or len(a) < 3:
        raise ValueError("Need >=3 paired positions")
    ac = a - a.mean(0)
    bc = b - b.mean(0)
    if np.sum(ac * ac) < 1e-12:
        raise ValueError("Trajectory has no translation")
    U, s, Vt = np.linalg.svd(bc.T @ ac / len(a))
    D = np.eye(3)
    D[2, 2] = np.linalg.det(U @ Vt)
    R = U @ D @ Vt
    k = (
        float(np.sum(s * np.diag(D)) / np.mean(np.sum(ac * ac, axis=1)))
        if scale
        else 1.0
    )
    aligned = k * ac @ R.T + b.mean(0)
    return aligned, float(np.sqrt(np.mean(np.sum((aligned - b) ** 2, axis=1)))), k
