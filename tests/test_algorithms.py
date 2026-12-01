import json
import numpy as np
import pytest
import cv2
from scipy.spatial.transform import Rotation
from perception_lab.estimation import (
    CVFilter,
    unproject,
    robust_depth,
    align_trajectory,
)
from perception_lab.inertial import preintegrate, solve_metric_alignment
from perception_lab.depth import fit_inverse_depth, metric_from_relative, depth_metrics
from perception_lab.odometry import VisualOdometry
from perception_lab.book_pose import estimate_book_pose
from perception_lab.recording import paired_imu, read_run


def test_filter_recovers_velocity_and_rejects_outlier():
    f = CVFilter()
    rng = np.random.default_rng(4)
    for t in np.arange(0, 5, 0.02):
        x = f.step(t, np.array([0.3 * t, 1, 2]) + rng.normal(0, 0.01, 3))
    assert abs(x[3] - 0.3) < 0.05
    assert np.linalg.eigvalsh(f.P).min() > 0
    before = x[:3].copy()
    f.step(5.0, [100, 100, 100])
    assert f.rejections == 1
    assert np.linalg.norm(f.x[:3] - before) < 0.05


def test_filter_gap_resets_and_rejects_time_reversal():
    f = CVFilter()
    f.step(0, [1, 2, 3])
    f.step(2, [4, 5, 6])
    np.testing.assert_allclose(f.x, [4, 5, 6, 0, 0, 0])
    with pytest.raises(ValueError):
        f.step(1, [1, 2, 3])


def test_unproject_and_camera_motion_cancel():
    K = np.array([[500, 0, 320], [0, 500, 240], [0, 0, 1.0]])
    T = np.eye(4)
    T[0, 3] = 1
    # Camera moved +1 m right; stationary world point shifts left 250 pixels at 2m.
    a = unproject([320, 240], 2, K, np.eye(4))
    b = unproject([70, 240], 2, K, T)
    np.testing.assert_allclose(a, b, atol=1e-12)
    np.testing.assert_allclose(a, [0, 0, -2])


def test_depth_rejects_background_and_invalid():
    d = np.full((20, 20), 7.0)
    d[5:15, 5:15] = 2
    c = np.ones((20, 20), int)
    assert robust_depth(d, c, [0, 0, 1, 1]) == 2
    assert robust_depth(d, c * 0, [0, 0, 1, 1]) is None


def test_relative_depth_calibration_held_out():
    d = np.linspace(0.5, 5, 100).reshape(10, 10)
    r = (1 / d - 0.2) / 0.3
    mask = np.ones_like(d, bool)
    cal = fit_inverse_depth(r, d, mask)
    np.testing.assert_allclose(cal, [0.3, 0.2], atol=1e-10)
    other = np.linspace(1, 4, 100).reshape(10, 10)
    pred = metric_from_relative((1 / other - 0.2) / 0.3, cal)
    assert depth_metrics(pred, other, mask)["rmse_m"] < 1e-10


def test_trajectory_alignment_does_not_hide_metric_scale():
    a = np.random.default_rng(4).normal(size=(20, 3))
    b = 2 * a + [3, 2, 1]
    _, err, k = align_trajectory(a, b, True)
    assert err < 1e-10
    assert abs(k - 2) < 1e-10
    assert align_trajectory(a, b, False)[1] > 0.5


def test_preintegration_stationary_specific_force():
    t = np.arange(0, 1.001, 0.01)
    s = np.c_[t, np.zeros((len(t), 5)), np.ones(len(t)) * 9.81]
    R, v, p = preintegrate(s, 0, 1)
    np.testing.assert_allclose(R, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(v, [0, 0, 9.81], atol=1e-10)
    np.testing.assert_allclose(p, [0, 0, 4.905], atol=1e-10)
    with pytest.raises(ValueError):
        preintegrate(s, -0.1, 1)


def test_preintegration_constant_rotation():
    t = np.arange(0, 1.001, 0.01)
    s = np.zeros((len(t), 7))
    s[:, 0] = t
    s[:, 3] = 0.5
    R, _, _ = preintegrate(s, 0, 1)
    np.testing.assert_allclose(
        R, Rotation.from_rotvec([0, 0, 0.5]).as_matrix(), atol=1e-10
    )


def test_vio_metric_alignment_recovers_scale_gravity_velocity():
    # Construct exact inertial factors from accelerated metric trajectory.
    t = np.arange(12) * 0.2
    p = np.c_[np.sin(t), np.cos(1.3 * t), 0.2 * np.sin(2 * t)]
    v = np.c_[np.cos(t), -1.3 * np.sin(1.3 * t), 0.4 * np.cos(2 * t)]
    g = np.array([0, 0, -9.81])
    increments = []
    for i, dt in enumerate(np.diff(t)):
        increments.append(
            (
                np.eye(3),
                v[i + 1] - v[i] - g * dt,
                p[i + 1] - p[i] - v[i] * dt - 0.5 * g * dt * dt,
            )
        )
    result = solve_metric_alignment(t, p / 2.5, [np.eye(3)] * len(t), increments)
    assert abs(result["scale"] - 2.5) < 1e-8
    np.testing.assert_allclose(result["gravity"], g, atol=1e-8)
    np.testing.assert_allclose(result["velocities"], v, atol=1e-8)


def test_vio_rejects_unobservable_stationary_sequence():
    with pytest.raises(ValueError, match="Unobservable"):
        solve_metric_alignment(
            np.arange(6),
            np.zeros((6, 3)),
            [np.eye(3)] * 6,
            [(np.eye(3), np.zeros(3), np.zeros(3))] * 5,
        )


def test_blank_vo_does_not_invent_motion():
    vo = VisualOdometry(np.eye(3))
    image = np.zeros((100, 100), np.uint8)
    vo.step(image)
    pose, info = vo.step(image)
    assert info is None
    np.testing.assert_allclose(pose, np.eye(4))


def test_book_pose_projects_known_cover():
    K = np.array([[500.0, 0, 320], [0, 500, 240], [0, 0, 1]])
    xyz = np.array([[0, 0, 0], [0.2, 0, 0], [0.2, 0.3, 0], [0, 0.3, 0]], float)
    uv, _ = cv2.projectPoints(
        xyz, np.array([0.1, 0.2, 0.05]), np.array([0.0, 0.0, 1.5]), K, None
    )
    solutions = estimate_book_pose(uv.reshape(4, 2), 0.2, 0.3, K)
    assert solutions[0]["reprojection_px"] < 1e-4
    np.testing.assert_allclose(solutions[0]["translation"], [0, 0, 1.5], atol=1e-5)


def test_imu_uses_timestamp_interpolation_not_callback_order(tmp_path):
    samples = []
    for t in [0, 0.01, 0.02, 0.03]:
        samples.append(dict(type="accel", t=t, value=[t, 0, 9.81]))
    for t in [0.005, 0.015, 0.025]:
        samples.append(dict(type="gyro", t=t, value=[0, 0, 1]))
    (tmp_path / "sensors.jsonl").write_text("\n".join(json.dumps(r) for r in samples))
    a = paired_imu(tmp_path)
    np.testing.assert_allclose(a[:, 4], a[:, 0])


def test_bad_recording_time_rejected(tmp_path):
    (tmp_path / "manifest.json").write_text('{"schema":1}')
    (tmp_path / "frames.jsonl").write_text('{"t":2}\n{"t":1}')
    with pytest.raises(ValueError, match="increasing"):
        read_run(tmp_path)


def test_textured_vo_recovers_rotation_direction():
    rng = np.random.default_rng(12)
    K = np.array([[450.0, 0, 320], [0, 450, 240], [0, 0, 1]])
    points = np.c_[
        rng.uniform(-2, 2, 350), rng.uniform(-1.4, 1.4, 350), rng.uniform(4, 8, 350)
    ]
    R = Rotation.from_rotvec([0, 0.02, 0]).as_matrix()
    t = np.array([0.15, 0, 0])

    def render(xyz):
        image = np.zeros((480, 640), np.uint8)
        q = xyz @ K.T
        uv = q[:, :2] / q[:, 2:]
        for x, y in uv:
            if 8 < x < 632 and 8 < y < 472:
                cv2.rectangle(
                    image, (int(x) - 2, int(y) - 2), (int(x) + 2, int(y) + 2), 255, -1
                )
        return image

    vo = VisualOdometry(K)
    vo.step(render(points))
    _, info = vo.step(render(points @ R.T + t))
    assert info is not None
    assert info["inliers"] >= 20
    assert abs(info["direction"][0]) > 0.8


def test_replay_preserves_segment_boundaries(tmp_path):
    from perception_lab.cli import replay

    (tmp_path / "manifest.json").write_text('{"schema":1}')
    image = tmp_path / "image.jpg"
    cv2.imwrite(str(image), np.zeros((16, 16), np.uint8))
    rows = []
    for i in range(10):
        rows.append(
            dict(
                t=i * 0.1,
                segment="a" if i < 5 else "b",
                image="image.jpg",
                K=np.eye(3).tolist(),
                world_from_camera=np.eye(4).tolist(),
                raw_position=[0 if i < 5 else 100, 0, 1],
            )
        )
    (tmp_path / "frames.jsonl").write_text("\n".join(json.dumps(row) for row in rows))
    output = tmp_path / "replay.csv"
    replay(tmp_path, output, 1)
    result = np.loadtxt(output, delimiter=",", skiprows=1)
    assert result[5, 1] == 100
    assert result[5, 4] == 0


def test_arkit_reference_has_optical_axes(tmp_path):
    from perception_lab.cli import export_arkit

    (tmp_path / "manifest.json").write_text('{"schema":1}')
    cv2.imwrite(str(tmp_path / "image.jpg"), np.zeros((16, 16), np.uint8))
    T = np.diag([1.0, -1.0, -1.0, 1.0])
    T[:3, 3] = [1, 2, 3]
    row = dict(
        t=1,
        segment="a",
        image="image.jpg",
        K=np.eye(3).tolist(),
        world_from_camera=T.tolist(),
    )
    (tmp_path / "frames.jsonl").write_text(json.dumps(row))
    export_arkit(tmp_path, tmp_path / "reference.tum")
    np.testing.assert_allclose(
        np.loadtxt(tmp_path / "reference.tum"), [1, 1, 2, 3, 0, 0, 0, 1]
    )
