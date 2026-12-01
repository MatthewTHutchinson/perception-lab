"""Optional book orientation from measured cover dimensions and four corners."""

import cv2
import numpy as np


def estimate_book_pose(corners, width_m, height_m, K):
    """Corners: top-left, top-right, bottom-right, bottom-left, raw image pixels.

    A planar cover has pose ambiguities. Return both IPPE solutions and their
    reprojection errors, rather than silently claiming a unique orientation.
    Occluded/incorrect corners should not be passed as if they were observed.
    """
    if width_m <= 0 or height_m <= 0:
        raise ValueError("Measure positive cover dimensions")
    xyz = np.array(
        [[0, 0, 0], [width_m, 0, 0], [width_m, height_m, 0], [0, height_m, 0]],
        np.float64,
    )
    uv = np.asarray(corners, np.float64)
    if uv.shape != (4, 2):
        raise ValueError("Exactly four ordered corners required")
    ok, rs, ts, errors = cv2.solvePnPGeneric(
        xyz, uv, np.asarray(K, float), None, flags=cv2.SOLVEPNP_IPPE
    )
    if not ok:
        raise ValueError("Pose could not be estimated")
    return [
        dict(
            rotation=cv2.Rodrigues(rv)[0].tolist(),
            translation=tv.ravel().tolist(),
            reprojection_px=float(e[0]),
        )
        for rv, tv, e in zip(rs, ts, errors)
        if tv[2, 0] > 0
    ]
