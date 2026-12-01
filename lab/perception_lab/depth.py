"""Relative inverse-depth calibration must be separate from evaluation."""

import numpy as np


def fit_inverse_depth(relative, metric, mask):
    r = np.asarray(relative)
    d = np.asarray(metric)
    valid = mask & np.isfinite(r) & np.isfinite(d) & (d > 0.1) & (d < 8)
    if valid.sum() < 50:
        raise ValueError("Need 50 calibration pixels")
    A = np.c_[r[valid], np.ones(valid.sum())]
    if np.std(A[:, 0]) < 1e-6:
        raise ValueError("Need depth variation for scale/offset")
    a, b = np.linalg.lstsq(A, 1 / d[valid], rcond=None)[0]
    if a <= 0:
        raise ValueError("Model output is not positively related to inverse depth")
    return float(a), float(b)


def metric_from_relative(relative, calibration):
    inv = np.asarray(relative) * calibration[0] + calibration[1]
    return np.divide(
        1.0, inv, out=np.full_like(inv, np.nan, dtype=float), where=inv > 0
    )


def depth_metrics(predicted, reference, mask):
    valid = (
        mask
        & np.isfinite(predicted)
        & np.isfinite(reference)
        & (reference > 0.1)
        & (predicted > 0)
    )
    if not valid.any():
        raise ValueError("No valid evaluation pixels")
    e = predicted[valid] - reference[valid]
    return dict(
        pixels=int(valid.sum()),
        rmse_m=float(np.sqrt(np.mean(e**2))),
        abs_relative=float(np.mean(abs(e) / reference[valid])),
    )
