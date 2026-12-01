# Read the algorithm, change it, measure the result

## 1. Object tracking and estimation

**Physical picture:** walking around a stationary book moves its image. That
image movement is not evidence that the book moved in the room.

Vision's selected-object tracker follows a rectangle through successive images.
It does not recognize a book semantically, estimate a rigid body center, or
prove it has retained the same object after occlusion. We stop on low confidence
and require a new selection. Yellow inset bounds show where depth was sampled.
The median resists isolated bad readings but a hand covering the middle remains
a real failure mode. Test it deliberately.

For raw image pixel `(u,v)` and measured forward depth `z`, the pinhole inverse is
`[(u-cx)z/fx, (v-cy)z/fy, z]`. OpenCV axes are right/down/forward. ARKit axes are
right/up/back, so negate y and z. Multiplication by the frame's 4x4 camera pose
maps this point into world coordinates. Using the *latest* pose after inference
instead of the capture pose produces motion-correlated error.

**Open:** `estimation.py:unproject`, then `LabSession.swift:process`.
The tripod setting freezes the camera transform; it is an experimental
assumption, not a tripod detector. Turn it off before moving the phone.

The state is `x=[px,py,pz,vx,vy,vz]`. The constant-velocity model is:

```
x_predict = F x,  F = [[I, dt I], [0, I]]
P_predict = F P F^T + Q
innovation = measurement - H x_predict, H=[I,0]
S = H P_predict H^T + R
K = P_predict H^T S^-1
x = x_predict + K innovation
```

`Q` integrates uncertainty in acceleration. `R` describes position measurement
noise. Increasing Q makes the estimate follow maneuvers faster but usually
increases jitter. Increasing R trusts observations less. The innovation gate
rejects a large normalized discrepancy; it can also reject genuine sudden
motion when tuned badly. Python uses full 6x6 covariance and Joseph updates;
the Swift implementation uses three independent 2x2 filters for readability.
They have different joint-versus-per-axis gating, intentionally documented.

**Try:** halve/double acceleration noise; introduce a 2 m outlier; hide six
samples. Report tracking error and lag separately. A smoother line is not
necessarily a better estimate. Position is a sampled visible surface point;
changing visible surfaces can create apparent velocity on a rotating book.

`book_pose.py` adds a measured planar cover with four ordered corners. IPPE can
return two plausible poses; inspect both reprojection errors. This is an
offline orientation experiment, not automatic orientation tracking in the app.

## 2. Independent camera-only odometry

**Open:** `odometry.py`. It never reads ARKit poses or depth.

Shi-Tomasi selects pixels whose local image gradient has strength in two
independent directions: corners constrain 2D motion better than a flat edge.
Pyramidal Lucas-Kanade searches coarse-to-fine for displacement that best
preserves local appearance. Forward-backward disagreement rejects bad tracks.
RANSAC fits essential geometry from subsets and counts consistent observations.
For calibrated rays, `x2^T E x1=0`, with `E=[t]_x R`.

Decomposition gives relative rotation and translation *direction*. Absolute
scale is not observable from a single monocular pair. The teaching implementation
uses unit steps, so even relative scale across pairs is not recovered. It is
useful for inspecting matches and rotation, not for metric trajectory claims.
A real monocular SLAM system triangulates/reuses landmarks and maintains a
consistent arbitrary scale. Mask the moving book: camera motion should be
estimated from the static room. Pure rotation, low parallax, repeated texture
and moving backgrounds can invalidate translation recovery.

**Try:** change forward-backward threshold; log RANSAC inlier counts; compare
textured and blank walls. Then inspect ORB-SLAM3's Tracking.cc and LocalMapping.cc.

## 3. Independent camera + IMU

**Open:** `inertial.py`. The gyro measures angular rate; the accelerometer
measures specific force, which includes the apparent effect of gravity.
A stationary upright sensor does not report zero acceleration.

Preintegration accumulates relative rotation, velocity and displacement between
camera frames. Subtract biases, rotate each accelerometer sample into the
integration frame, and integrate using its real dt. The sample loop uses midpoint
rotation. Gravity is added when converting preintegrated increments to world motion.
The implementation deliberately rejects gaps and endpoint extrapolation.

Visual-inertial initialization uses consistently scaled visual positions and
calibrated IMU increments to solve:

```
s (p[j]-p[i]) = v[i] dt + 0.5 g dt² + R[i] delta_p
v[j]-v[i] = g dt + R[i] delta_v
```

Unknowns are scale s, gravity g and velocities. With stationary or constant-
velocity motion these can be unobservable; exciting multiple directions helps.
The linear solve rejects rank deficiency, extreme conditioning, negative scale
and implausible gravity. It assumes fixed known biases and compensated sensor
extrinsics. It is a useful initialization algorithm, not a full online VIO
system. It must NOT consume unit-step two-frame VO as though its scale were
consistent.

**Try:** change accelerometer bias in `vio_demo.py` and observe the recovered
scale/gravity. Compare moving and stationary initialization. Then inspect
ORB-SLAM3 `ImuTypes.cc` (preintegration), `Optimizer.cc` (inertial factors), and
`LocalMapping.cc` (initialization and map updates). A full system jointly refines
poses, velocities, biases and landmarks with repeated observations.

Core Motion sensor streams are timestamped separately. Interpolation aligns
their clocks but does not calibrate camera/IMU axes, lever arm, time offset,
rolling shutter or sensor noise. Apple's ARKit internals and Core Motion's
processed attitude are not inputs to the independent backend.

## Depth network versus LiDAR

The downloaded Depth Anything V2 model outputs relative inverse depth. We fit
`1/z = a * relative + b` on explicitly selected calibration frames, freeze a/b,
and report error on later frames. Scene-dependent relative depth can still
change between frames. LiDAR is a noisy reference, not perfect truth. Include
measured placements for an independent accuracy check. The default global fit
is least squares and is sensitive to outliers; improving it is a useful exercise.

Inference, recording and display have different latencies. The app allows one
frame in flight and records processing time and skipped frames. Recorded
comparisons operate on the same capture timestamps. No extrapolated render pose
is silently treated as a sensor measurement.
