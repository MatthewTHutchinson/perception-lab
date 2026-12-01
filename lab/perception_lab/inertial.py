"""Inspectable IMU preintegration and batch visual-inertial alignment.

This module is deliberately independent of ARKit. It solves metric scale,
initial velocities, and gravity from visual positions + calibrated IMU.
It is an initialization experiment, NOT a production VIO backend: fixed bias,
no online marginalization, no loop closure. Degenerate motion is rejected.
"""

import numpy as np
from scipy.spatial.transform import Rotation


def preintegrate(samples, start, end, gyro_bias=None, accel_bias=None):
    """samples columns: time, wx wy wz [rad/s], ax ay az [m/s^2].

    Acceleration is specific force INCLUDING gravity, in the IMU frame.
    All rotations map the current IMU frame to its frame at interval start.
    Midpoint integration is used; endpoints must be covered (no extrapolation).
    """
    s = np.asarray(samples, float)
    if len(s) < 2 or np.any(np.diff(s[:, 0]) <= 0):
        raise ValueError("Ordered IMU samples required")
    if end <= start or start < s[0, 0] or end > s[-1, 0]:
        raise ValueError("IMU must bracket frame interval")
    times = np.r_[start, s[(s[:, 0] > start) & (s[:, 0] < end), 0], end]
    values = np.column_stack([np.interp(times, s[:, 0], s[:, i]) for i in range(1, 7)])
    bg = np.zeros(3) if gyro_bias is None else np.asarray(gyro_bias)
    ba = np.zeros(3) if accel_bias is None else np.asarray(accel_bias)
    R = np.eye(3)
    v = np.zeros(3)
    p = np.zeros(3)
    for i, dt in enumerate(np.diff(times)):
        if dt > 0.05:
            raise ValueError("IMU gap exceeds 50 ms")
        w = (values[i, :3] + values[i + 1, :3]) / 2 - bg
        a = (values[i, 3:] + values[i + 1, 3:]) / 2 - ba
        half = Rotation.from_rotvec(w * dt / 2).as_matrix()
        acc = R @ half @ a
        p += v * dt + 0.5 * acc * dt**2
        v += acc * dt
        R = R @ Rotation.from_rotvec(w * dt).as_matrix()
    return R, v, p


def solve_metric_alignment(times, visual_positions, world_from_imu, increments):
    """Solve linear position/velocity constraints for scale, gravity, velocities.

    s*(p[j]-p[i]) = v[i]*dt + .5*g*dt^2 + R[i]*delta_p
    v[j]-v[i] = g*dt + R[i]*delta_v
    Input visual positions must have CONSISTENT arbitrary scale (e.g. SLAM),
    not the unit translations produced by the simple two-frame VO demo.
    Camera/IMU lever arm must already have been compensated.
    """
    t = np.asarray(times)
    p = np.asarray(visual_positions)
    n = len(t)
    if n < 5 or np.any(np.diff(t) <= 0):
        raise ValueError("Need >=5 ordered poses")
    rows = []
    rhs = []
    for i, dt in enumerate(np.diff(t)):
        _, dv, dp = increments[i]
        R = world_from_imu[i]
        A = np.zeros((3, 4 + 3 * n))
        A[:, 0] = p[i + 1] - p[i]
        A[:, 1:4] = -np.eye(3) * 0.5 * dt**2
        A[:, 4 + 3 * i : 7 + 3 * i] = -np.eye(3) * dt
        rows.append(A)
        rhs.append(R @ dp)
        B = np.zeros_like(A)
        B[:, 1:4] = -np.eye(3) * dt
        B[:, 4 + 3 * i : 7 + 3 * i] = -np.eye(3)
        B[:, 7 + 3 * i : 10 + 3 * i] = np.eye(3)
        rows.append(B)
        rhs.append(R @ dv)
    A = np.vstack(rows)
    b = np.concatenate(rhs)
    x, _, rank, s = np.linalg.lstsq(A, b, rcond=None)
    if rank < A.shape[1] or s[0] / s[-1] > 1e9:
        raise ValueError("Unobservable motion: vary acceleration/direction")
    if x[0] <= 0 or not 8 < np.linalg.norm(x[1:4]) < 11:
        raise ValueError(
            "Invalid scale/gravity: check calibration, excitation and time sync"
        )
    return dict(
        scale=float(x[0]),
        gravity=x[1:4],
        velocities=x[4:].reshape(n, 3),
        residual=float(np.sqrt(np.mean((A @ x - b) ** 2))),
    )
