# Portfolio experiment capture checklist

Use the same textured book, room, lighting and camera orientation for comparisons.
Start with the five core trials below. Three repetitions per trial give us a way
to distinguish repeatable behavior from one good take; 20–30 seconds per run is enough.
Keep the original run folders intact. Screen recordings explain the behavior;
exported sensor/frame logs are what we analyze.

## Baseline settings

| Setting | Value | Why |
| --- | --- | --- |
| Camera fixed on tripod | ON only when the phone is physically fixed | Freezes the camera transform used for object position |
| LiDAR depth | ON | Supplies metric distance to the selected surface |
| Neural depth processing | OFF | Keeps the first comparisons free of neural processing slowdown |
| Use calibrated neural position | OFF | Use LiDAR for baseline object position |
| Filter displayed position | ON | Raw and filtered values are both retained for comparison |
| Measurement uncertainty | 0.030 m, or closest slider value; record exact value | Keep this identical across baseline runs |
| IMU logging | ON | Capture acceleration and angular rate for replay |
| GPS logging | OFF | Indoor location is not used in object estimation |
| Feature points | OFF | Uncluttered display; does not disable ARKit tracking |
| Depth source / display | LiDAR / Overlay, opacity about 85% | Near surfaces bright; far surfaces dark |
| Signals | Position / Together | See all three world coordinates simultaneously |

Press **Apply capture settings** before each trial, then check the settings again.
Stop recording before changing capture settings. Start the camera, allow tracking
to settle, select a tight rectangle on the book cover, and then record. Keep the
cover facing the camera so the sampled surface region stays as consistent as possible.
For a fresh world origin, use Reset world before the trial, then reselect the book.
Do not reset the world halfway through a baseline recording.

## Five core trials

| ID | Setup and action | Settings change | What we can measure |
| --- | --- | --- | --- |
| A — stationary | Phone on tripod, book secured, roughly 0.7–1 m away. Record 25 s without touching either. Repeat 3 times. | Tripod ON; baseline otherwise | Raw versus filtered XYZ jitter, drift, measurement availability and update intervals |
| B — measured translation | Phone on tripod. Mark two book positions 20 cm apart on a table. Hold at A for 5 s, slide to B over about 5 s, hold 5 s, return over about 5 s, hold 5 s. Repeat 3 times. | Tripod ON | Endpoint displacement against 20 cm, stationary jitter, lag and overshoot around starts/stops |
| C — moving camera, fixed book | Secure the book. Move the phone slowly about 30 cm sideways, pause, return, then rotate gently while keeping the cover visible. Record 25–30 s; repeat 3 times. | **Tripod OFF** | Spurious book displacement/velocity while only the camera moves; camera-motion compensation |
| D — both moving | Repeat B's marked book motion while a second person moves the phone slowly. Keep both endpoints and book in frame. Repeat 3 times. | **Tripod OFF** | Tracking coverage and endpoint behavior under simultaneous motion; qualitative demonstration unless reference motion is independently measured |
| E — occlusion and recovery | Phone and book fixed. Record 5 s clear view, cover the book for 2–3 s, uncover, pause, and reselect if tracking is lost. Continue another 5–10 s. Repeat 3 times. | Tripod ON | Confidence loss, missing estimates, line breaks and manual recovery; the app does not promise automatic reacquisition |

For B/D, measure the same point on the book at both endpoints and keep the cover
orientation fixed. World X may not align with your tabletop ruler: compare the
3D displacement magnitude, not just X. Our estimate follows a visible surface
region, not the book's center of mass. Endpoint placement provides a distance
check; hand timing and screen video do not establish true instantaneous velocity.
For C, rotate slowly and avoid reflective surfaces or a blank background.

## Depth comparison: separate from the baseline

Keep LiDAR ON, turn Neural depth processing ON, and leave Use calibrated neural
position OFF. Keep the camera fixed (Tripod ON), IMU ON, GPS OFF, filtering ON,
and the same measurement uncertainty. Apply settings. Set Depth to Split and
switch the preview source between LiDAR and Neural during a screen recording.
Both depth sources are saved regardless of which preview is visible.

1. **F-cal — calibration capture:** move the facing book between measured distances
   around 0.5, 0.8 and 1.2 m; hold each for 5–8 s. Keep the phone fixed and the
   selected region visible. Save a 25–30 s run.
2. **F-test — held-out capture:** a separate run at distances such as 0.6, 1.0 and
   1.4 m in the same scene. Repeat 3 times. Keep calibration parameters frozen.
3. **F-transfer — optional:** repeat the held-out capture with changed lighting or
   a different background, to see whether the same calibration transfers.

Neural output is relative inverse depth. Similar-looking grayscale maps do not
prove equal metric depth. We will fit scale/offset using only F-cal and evaluate
F-test separately, including book-region error and frame timing. The current CLI
splits calibration/evaluation within one run; separate-run evaluation needs an
explicit frozen-calibration analysis step before reporting results. Do not import
a calibration and enable neural metric position until that step is complete.

LiDAR is a comparison sensor, not ground truth. Ruler placements are approximate
physical checks; note the measurement reference (phone rear camera plane to cover)
and its uncertainty. The current neural mode can leave gaps over 0.5 s, resetting
the object filter. Use these runs to study depth and latency, not to claim reliable
neural-mode velocity or smoothing.

## Screen recording and run notes

- Use Do Not Disturb, a clear background, and one orientation throughout each take.
- Begin screen recording before the trial. Show Settings briefly, close it, select
  the book, then tap Record. Tap Save before ending the screen recording.
- For analysis takes, keep Position / Together visible. For a portfolio hero clip,
  use Together or hide Signals, then briefly show LiDAR Overlay and Split. Display
  changes do not require changing the capture source.
- Record one extra stationary trial with screen recording OFF, using A's settings,
  to check whether screen recording affects update intervals on this device.
- Capture a short external view or photo showing the tripod, ruler/tape marks and
  book. This gives viewers context that the screen capture alone cannot show.
- Record every attempt, including failures. Keep all runs for analysis; choose
  a representative clip for the website after reviewing the results.

Keep a small note beside each original export:

```text
Trial: B, repetition 1
Run folder: run-<original UUID>
Screen recording filename:
Phone fixed/moving:
Book fixed/moving:
Settings changed from baseline (and exact measurement uncertainty):
Measured endpoints/distances and reference point:
Lighting/background:
Approximate event times (hold / move / stop / occlusion / reselection):
Anything unexpected:
```

Export the entire run folder (manifest.json, frames.jsonl, sensors.jsonl, images/
and depth/), plus its matching screen recording. Put copies under the SSD's
recordings folder, grouped by trial, without renaming files inside each run.
Keep raw captures local; only selected, reviewed clips and aggregate charts go
on the public portfolio. GPS OFF avoids collecting unnecessary location logs.

## Analysis and claims

First compare coverage, update intervals, stationary jitter, endpoint displacement,
and recovery. Replay the **same raw run** with different filter settings for fair
filter comparisons; changing settings while repeating hand motion adds a confound.
Report both smoothing and lag. Do not present raw-versus-filtered difference as
accuracy or infer physical accuracy from a smooth plot.

The IMU toggle controls our logging; ARKit still uses its internal motion sensors.
These phone runs are not a camera-only versus camera-plus-IMU estimator ablation.
That comparison belongs to the independent calibrated VO/VIO pipeline.
