# Phone state, object state, and neural depth

## What the phone plots currently mean

| Plot | Subject | Frame / units |
| --- | --- | --- |
| Position | Selected visible surface point, raw and Kalman-filtered | ARKit local world XYZ, meters |
| Speed | Filtered velocity magnitude of that surface point | World frame, m/s |
| Acceleration | Phone accelerometer including gravity | Device sensor XYZ, m/s² |
| Rotation | Phone gyroscope angular rate, not orientation | Device sensor XYZ, rad/s |

Object orientation is not estimated. A tracked rectangle and sampled surface point
are not a rigid-body pose. ARKit provides camera position and orientation separately;
we save that pose with every captured frame. World coordinates are local to the
AR session and can change on reset; they are not geographic coordinates.

## Why the neural overlay was blank

Selecting Neural as the display source did not enable neural processing. Processing
is OFF by default. The user confirmed selecting only the display source. The new
UI opens Settings when Neural is selected while processing is off and offers
**Enable neural depth and apply**. During recording it asks you to save first,
rather than silently changing the experiment. No camera banner is added.

The two latest exported recordings already contained neural maps on every saved
frame (55/55 and 128/128). This proves inference ran in those captures; it is not
proof of a rendered live overlay or accurate metric depth. Once enabled, slow
processing can still make an old depth map lag the live camera during movement.
The preview currently normalizes relative brightness per frame, so brightness can
also shift when scene content changes. These are separate from the blank-source issue.

## Relative versus metric depth

The bundled Depth Anything V2 Small model returns relative inverse depth, not
meters. It estimates scene structure more finely than a list of object rankings,
but its output cannot be read as an absolute distance or a reliable distance ratio.
Our calibrated path fits `1 / z = a * prediction + b` against reference depth and
then uses `z = 1 / (a * prediction + b)`. Calibration needs held-out validation;
it may not transfer to a different scene. LiDAR supplies metric depth directly.

The upstream project also provides separately trained indoor/outdoor metric-depth
models, whose outputs are in meters. They are not the bundled relative model.
That is a useful future Mac-side comparison, with measured placements to assess
bias and generalization:
https://github.com/DepthAnything/Depth-Anything-V2/tree/main/metric_depth

## Offline state report

```sh
PYTHONPATH=lab /Volumes/Extreme-SSD-APFS/Development/PerceptionLab/venv/bin/python \
  -m perception_lab.state_analysis /absolute/path/to/run \
  --output /absolute/path/to/report
```

Outputs: `index.html`, `states.png`, `states.csv`, and `summary.json`. The report
compares phone world position, raw object world position, object position in the
phone's camera frame, interval-average velocities, and phone rotation change.
Camera orientation is also exported as an x/y/z/w quaternion. No object orientation
is fabricated. CSV coordinates use camera +X right, +Y up, -Z forward.

For the recorded camera-to-world pose `(R,t)`:

```
p_object_camera = R.T @ (p_object_world - t)
v_relative_world = v_object_world - v_phone_world
```

The derivative of `p_object_camera` is different from `v_relative_world`: the
camera frame rotates. Even with a stationary phone position and stationary object,
turning the phone changes the object's camera-frame coordinates. The report exports
both quantities with separate labels, rather than mixing their frames.

Velocities are finite differences over actual capture intervals, not independent
speed measurements. The default maximum interval is 0.5 s; world resets, missing
tracking, selection events and longer gaps suppress derivatives. A slow neural
recording can therefore show positions but no trustworthy short-interval velocity
series under that policy. `--max-gap` can change the analysis limit, but longer
intervals then represent coarser average motion, not recovered high-rate detail.

Tripod mode freezes the transform used to create the app's object-world points.
If the phone actually moved with Tripod ON, those points and the reconstructed
camera-relative results are compromised. The report warns about this assumption;
it cannot repair it without rebuilding measurements from images/depth.

For the next experiment, collect fixed-book/moving-phone data with Tripod OFF and
neural OFF. An ideal result is a moving camera trajectory with near-stationary
object-world coordinates, while object-camera coordinates change. This is the
clearest test of the distinction before adding model latency or object rotation.
