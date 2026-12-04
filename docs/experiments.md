# Capture and replay in three sessions

## Phone setup and first book trial

Use compatible Xcode, regenerate the project if needed, select a signing team,
and enable Developer Mode on the iPhone when Xcode requests it. Signing and
physical device permission prompts require the owner. The camera interface supports portrait and both landscape orientations.

1. Mount the iPhone on the tripod. Put a textured book cover in a well-lit room.
2. Start camera. Keep Tripod on and LiDAR on; draw a tight box around the cover.
3. Record 10–20 seconds: hold still, slide the book, stop, then briefly occlude it.
4. Stop recording. Copy the run folder from Files/Finder to the SSD recordings folder.
5. Run `scripts/lab validate RUN`, then `scripts/lab replay RUN --output results/book.csv`.

Signals shows camera position, tracking state, acceleration, rotation, speed,
latency and depth previews. Every reset/interruption produces a new segment;
never differentiate positions across a coordinate-system reset.

For the second trial turn Tripod OFF, keep the book still, and move the phone
around it. Look for false book velocity. Finally move both. Measure distances
with a ruler and record the setup; manual placements are simple independent
checks. Never call ARKit or LiDAR ground truth.

## Neural depth

Model on SSD: `models/depth-anything-v2-small/DepthAnythingV2SmallF16.mlpackage`.
The generated Xcode project references this SSD package and bundles it when built.
The app loads it automatically. Enable Neural depth + LiDAR. You can also import
another compatible model through Files; imported models compile on import. Keep short recordings:
full images/depth are intentionally expensive. Relative-depth preview is not
used as metric object position without calibration. After the offline comparison,
import its JSON report with Import depth calibration JSON and enable Position
from calibrated neural depth. Enable neural inference too; you may disable
LiDAR to test the calibrated neural estimator independently. Loading another
model clears the calibration. Scale may not transfer across scenes; retain
held-out validation and tune the measurement-uncertainty control separately.

Run `scripts/lab depth RUN --calibration-frames 20 --output results/depth.json`.
The first 20 paired frames fit inverse-depth scale/offset; only subsequent
frames are evaluated. Cover multiple depths during calibration. Compare masks
and raw output, not just a single RMSE. The current report contains whole-frame
and book-region errors; temporal performance must also be inspected in logs.

## Independent pipelines

Run `scripts/lab vo RUN --output results/vo.json` immediately. It uses the raw
images/intrinsics and optional moving-book exclusion, not ARKit pose.

For complete mono versus mono-IMU tracking, first run ORB-SLAM3 on public EuRoC
data with its supplied calibration. Phone IMU export is deliberately blocked
until measured calibration is supplied. `scripts/lab export-euroc --help` shows
the input contract. It does not invent an identity camera/IMU transform.

## Acceptance on actual hardware (not completed)

- Permission denial leaves a usable error/status; IMU and GPS off stop our streams.
- Controls match actual recording settings; relative depth never appears as meters.
- Selected box overlays the raw frame correctly in landscape-right.
- Ruler-measured static target is reasonably stable; report actual errors, no invented target accuracy.
- Moving phone/static book stays stationary within observed uncertainty.
- Occlusion, interruption and world reset hide stale markers and separate tracks.
- Ten-minute recording has no unbounded queue growth; disk errors surface clearly.
- Exported folder validates and replays; model output is aligned with LiDAR.

## Ejecting the SSD and rebuilding later

Stop native builds, scripts, exports and Xcode before ejecting. `scripts/lab`
fails with a readable message if its SSD environment is absent. The phone app
keeps running independently. Reconnect under the same volume name before building.

`bootstrap.py` recreates pinned Python, model and source dependencies on the SSD.
Host support tools installed in this session: XcodeGen, Boost (with ICU and an xz
dependency update), and GLEW through Homebrew. Large OpenCV/Eigen/Pangolin builds
and models live on the SSD; not every system support file can be moved there.

With compatible Xcode installed on the SSD, use its full `Contents/Developer`
path through `DEVELOPER_DIR` for a build, rather than changing the machine-wide
developer-tools setting unnecessarily. Select your own signing team in Xcode.
Do not assume an unsigned simulator build validates ARKit on the physical phone.

## Comparing an independent estimate with ARKit

Export `scripts/lab arkit-reference RUN --output results/arkit.tum` for one
uninterrupted recording segment. This converts the reference's ARKit camera axes
to optical camera axes. It does not feed ARKit into the independent estimator.
Convert ORB nanosecond output using `scripts/orb_to_tum.py`, then run `compare`.
Use Sim(3) for monocular SLAM and SE(3) for metric VIO. If VIO exports the IMU body
rather than camera pose, apply the measured extrinsics before comparing. Always
report retained-frame coverage, resets, and timestamp associations alongside ATE.

## Compare recorded raw and filtered measurements

The phone's optional Signals overlay compares raw and filtered positions for a selected world
axis. Blue is filtered, amber is raw. This comparison continues to show the
filter internally even when the displayed-position filter switch is off.
Capture settings are in the Settings sheet and require Apply capture settings.
Stop recording before changing settings. A moving camera requires Tripod OFF.

Generate an offline report from exported run folders (original recordings remain
untouched):

```sh
PYTHONPATH=lab /Volumes/Extreme-SSD-APFS/Development/PerceptionLab/venv/bin/python \
  -m perception_lab.run_analysis /absolute/path/to/run-one /absolute/path/to/run-two \
  --output /Volumes/Extreme-SSD-APFS/Development/PerceptionLab/build/recording-comparison
```

The report contains paired XYZ traces, raw-to-output differences, observation
availability, CSV exports and summary JSON. It breaks traces across missing frames,
long gaps and coordinate-system resets. Coverage includes time before selection;
it is not tracker success rate. Differences are not accuracy without an independent
reference. Recorded processing_ms excludes file writing and is not end-to-end latency.

December 3 first comparison: C07E0B53 had 318/649 estimates and 0.282 cm RMS
raw-to-output difference; 53B543BB had 349/386 and 0.426 cm. Camera excursion
was approximately 0.005 m and 0.691 m respectively. Both had Tripod enabled;
the user recalled moving the phone in the second run. Retake that trial with
Tripod off before interpreting object motion.

Next trials:
1. Fixed camera: hold object still 5 s, slide along a measured 20 cm line, hold
   still 5 s, return. Note stationary intervals for jitter and endpoint checks.
2. Fixed object: move the camera with Tripod OFF. Inspect spurious object motion.
3. Enable neural depth alongside LiDAR. Compare relative depth first, then fit
   metric calibration on a separate capture and evaluate on held-out data.

The current estimate follows the selected surface region, not a rigid object's
center of mass or orientation. Selection drift and occlusion can change that point.
