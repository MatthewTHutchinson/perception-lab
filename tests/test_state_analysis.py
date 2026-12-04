import numpy as np
from scipy.spatial.transform import Rotation
from perception_lab.state_analysis import analyze


def row(t, camera=(0,0,0), obj=(0,0,-2), rotation=None, segment='a'):
    pose = np.eye(4)
    pose[:3,3] = camera
    if rotation is not None: pose[:3,:3] = rotation
    value = dict(t=t, segment=segment, world_from_camera=pose.tolist())
    if obj is not None: value['raw_position'] = obj
    return value


def test_stationary_object_moving_phone_separates_world_and_relative_motion():
    result = analyze([row(0), row(.1, camera=(.1,0,0))])
    np.testing.assert_allclose(result['object_world_mps'][1], [0,0,0])
    np.testing.assert_allclose(result['camera_world_mps'][1], [1,0,0])
    np.testing.assert_allclose(result['relative_world_mps'][1], [-1,0,0])
    np.testing.assert_allclose(result['object_camera_m'][1], [-.1,0,-2])


def test_phone_rotation_changes_camera_coordinates_without_world_translation():
    rotation = Rotation.from_euler('y', 10, degrees=True).as_matrix()
    result = analyze([row(0), row(.1, rotation=rotation)])
    np.testing.assert_allclose(result['relative_world_mps'][1], 0)
    assert np.linalg.norm(result['camera_coordinate_rate_mps'][1]) > 0
    assert np.isclose(result['camera_turn_deg'][1], 10)
    assert result['object_orientation_available'] is False


def test_missing_tracking_resets_gaps_and_reselection_break_derivatives():
    rows = [row(0), row(.1,obj=None), row(.2), row(.3,segment='b'),
            row(1,segment='b'), row(1.1,segment='b')]
    result = analyze(rows, break_times=[1.05])
    assert np.isnan(result['object_world_mps']).all()
    limited = [row(0), dict(row(.1),tracking='limited'), row(.2)]
    assert np.isnan(analyze(limited)['camera_world_mps']).all()
