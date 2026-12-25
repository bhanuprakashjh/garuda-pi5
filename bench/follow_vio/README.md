# Indoor follow and VIO experiments

See the [Gazebo flight experiment](gazebo/README.md) for the closed-loop PX4 SITL runs using camera and IMU estimates.

Local research based on RATHI16/garuda-pi5 booth-oak dd504a0. Keep the Bangalore setup separate. There is no new flight output, remote connection or service activation here. The booth launcher still commands yaw only. The person change in the demonstration was intentional.

See [Active search and indoor simulation](SIMULATION.md) for the offline yaw sweep, recovery benchmark, stereo map, route replay and reproduction steps.

## Fast exit and pilot controls

The launcher now requires exactly one mode, `dry`, `live` or `stop`. Windows still passes the chosen mode. The yaw cap remains 0.25 rad/s. An invalid, unconfirmed or coasting track stops advancement of the heading setpoint when the bridge sees the loss. A previously accepted camera frame can persist until the age or progress check expires (400 ms). Physical yaw may continue while catching up to the last setpoint. The original XYZ setpoint remains fixed with healthy telemetry. There is no sweep or translation to search for a person. ReID can only inspect candidates in view. The separate angle-limited mode can return to the original heading after loss.

## Fast tracking

The launcher removes the heading angle stop but caps heading setpoint motion at 0.25 rad/s (14.3 deg/s). The Python bridge accepts a positive max-yaw-rate up to 0.5 rad/s and limits setpoint lead to 15 degrees. The camera controller independently limits demand to 0.5 rad/s with a 1.5 rad/s² ramp. An actual aircraft can respond differently. The installed copies of the launcher and bridge can differ from Git.

At a 3 m radius, walking tangentially at 1 m/s requires 0.333 rad/s or 19.1 deg/s. In the 10 s simulation the person left view at 5.65 s with the launcher's cap. The 0.35 and 0.50 trials both kept the person visible with a 19.1 degree peak error. This comparison uses the real OnboardFollower and BoothYaw classes, a 15 Hz virtual camera sampled on the 20 Hz bridge clock, 100 ms queue delay, a 77.3 degree horizontal field of view, perfect detections, and an assumed first-order heading response. It omits physical feed-forward dynamics. Use actual bridge logs to separate rate saturation, dropped observations and vehicle lag.

Run from the checkout root with Python 3, NumPy, OpenCV and pytest.

```sh
python3 bench/follow_vio/demo.py
python3 bench/follow_vio/indoor.py
python3 bench/follow_vio/evidence.py "$BRIDGE_CSV"
python3 bench/follow_vio/evidence.py "$TRACKS_JSONL" --click 301:7 --click 801:12
```

The click values are examples of detector sequence and track ID from known operator selections. Supply the actual events. The log analysis counts sent TRACK rows with demand above the cap and the output matching that cap. Its heading rate estimate uses differences of rounded heading samples. Use only logs from the same configured version. The bridge CSV is normally in ~/booth_yaw_logs.

## Identity and following

Learned ReID is optional. Check whether the installed service sets GARUDA_MONO_REID_HEF and whether the recorded lock actually has embeddings. A missing vector can also mean a confidence, crop or inference problem. The evaluation model is outside this branch. The new offline check uses a fixed reference from the operator click. It rejects weak or missing appearance, overlap, near-equal candidates, coasting, time gaps and ID changes until another explicit selection. These provisional thresholds favour holds. A visually identical replacement alone in view can still pass. Measure false accepts and unnecessary holds with labelled, consented recordings before claiming an improvement. The branch also changes the Pi identity owner when learned ReID is enabled. A continuously detected box can keep its existing confirmation across one missing vector for up to 120 ms when the previous appearance was strong and box overlap is at least 65%. With other people present, each must be a previously excluded bystander, well separated from the target, with a fresh, distinct appearance. This exception never refreshes memory or learns a new appearance. Low-confidence people receive comparison crops but cannot win a bind or refresh a selection. A conflicting appearance or failed inference withholds confirmation. Missing initial evidence requires reselection. The four-crop scheduler gives the selected track and candidate priority, then takes the least recently measured tracks. A competitor skipped by the budget can contribute its previous vector to the margin for at most 200 ms with continuous box overlap. Only a fresh reading may win. Unknown competitors block recovery. A convincing lookalike or inherited ID remains a risk. Explicit selection starts a fresh identity. In new numeric recordings, selection_gen changes on operator selection or reset, while an automatic bind increments identity.binds within that generation.

The walking test uses RATHI's torso estimator on synthetic depth, a known clear starting segment, perfect virtual poses with 54 ms arrival delay, and a 90 ms decision budget. It projects the torso through a calibrated pinhole model, builds a horizontal trail and follows 3 m back along it. The virtual vehicle travels 14.01 m around a gentle bend, reaches a maximum 3.17 m gap and stops 2.99 m away. These are model assumptions and results. The moving point has no airframe inertia. No vertical following or obstacle sensing is simulated in this walk. Unknown geometry, mismatched depth, stale poses and uncertain identity discard the trail. The host box-depth path in this checkout marks measurements as preview-only even when the UI tape comparison passes. Preserve those flags.

The trail averages each consecutive pair of accepted world points and replaces the provisional endpoint until the walker has moved more than 20 cm from the last retained point. These are experimental settings. The raw observation still controls jump checks. Alternating ±5 cm simulated noise previously triggered a false reversal at 0.467 s. Tests now cover ±2.5 to ±10 cm for ten seconds, true reversal, and clearing delayed movement on invalid observations. Real noise and braking distance remain unmeasured.

The separate indoor test uses perfect local poses and a supplied synthetic floor plan at 25 cm per cell. It finds a 5.5 m route around a wall, holds when a pose is late, and refuses a passage through unknown space. It cannot navigate from the sparse room returns.

## Single-camera bench recording and replay

The OAK owner can now combine --host-stereo with --imu. Optional --vio-record NEW_DIR also requests the IMU and records 30 seconds of raw stereo, RGB timestamps only, device-clock IMU and calibration in that process. No second camera owner is required. The standard launch files opt into neither feature. Verify on a separate handheld bench. This code has only been exercised with mocked sensor input. Use a private, new directory outside Git. The owner continues after recording. The recorder flushes in the background. Review session.json for completion, stream discontinuities and shared sensor coverage. A short capture or a gap in the stereo sequence invalidates the session. Stop on any issue with camera health or throughput.

The installed service may use a separate ~/chennai-oak tree. Its calibration identity includes hashes of Python source files. Changing this tree can invalidate a previous tape-validation badge. Preserve the working deployment, compare source hashes, and repeat validation for the exact build. Numeric identity recordings can contain sensitive embeddings. Keep them and room images local.

The optional identity recorder preserves exact OAK frame keys separately from detector sequence. With the recorder active during the same capture, alignment.py matches camera epoch, calibration ID, sequence and host timestamp before matching device time. Offline analysis checks bracketing poses and interpolates translation and rotation across at most 1.5 nominal periods. A recent prior sample at the end of the run is counted separately. The causal simulation uses only past poses available by the decision deadline, with an age limit at image capture of 50 ms or one nominal frame period, whichever is greater, capped at 66.67 ms. At 15 Hz the old fixed 50 ms gate missed all 60 test frames when RGB led stereo by 10 ms. Offsets of −10, 0 and +10 ms now all match 60/60 on synthetic timestamps. Preview depth is counted separately. This is an audit of associations only. Do not infer real-time latency from a desktop replay.

```sh
python3 bench/oak_vio_convert.py "$RAW" "$DATASET"
python3 bench/oak_vio_replay.py "$DATASET" "$RUN" --config "$CONFIG" --bin-dir "$BASALT_BIN"
python3 bench/follow_vio/room_map.py "$DATASET" "$RUN"
python3 bench/follow_vio/alignment.py "$RUN" --raw "$RAW" --tracks "$TRACKS_JSONL"
python3 bench/follow_vio/alignment.py "$PI_HANDHELD_RUN"
```

DATASET and RUN must be new directories. Use a local Basalt installation and matching config. The diagnostic renderer expects undistorted pinhole inputs and time-aligned poses. It rectifies the pair, calculates stereo disparity and projects the resulting samples through the left camera pose. It writes room.png and returns.csv under RUN. A 5 cm cell requires observations in three sampled frames in a height band of ±65 cm around the initial IMU. Empty cells mean unknown. The result can include people, blur and mismatches. It has no free-space certification or loop closure.

## Evidence and release limits

- Existing handheld room capture replayed on desktop. 2,817 states from 2,817 pairs in 93.867 s, 33.334 ms maximum state gap. The renderer sampled 188 pairs and retained 5,751 cells. The 0.724 m endpoint displacement has no ground truth. A separate Basalt mapper run built 2,918 tracks but repeatedly rejected optimization steps. The displayed map uses the odometry trajectory only.
- Earlier Pi handheld walk, separate from the room run and from the tracking video. 1,798 states from 1,800 pairs, p95 exposure-to-pose delay 54.0 ms. At a hypothetical 90 ms deadline 1,784 states passed, 11 were late, two tripped jump checks and one lacked history. The combined Pi workload remains unmeasured.
- Before flight integration, verify camera timing, IMU noise and intrinsics, camera-to-IMU and airframe transforms, scale, drift, resets and performance under concurrent tracking. Verify target depth across range and motion. Require independent clearance sensing, fresh position data, estimator failure handling and pilot override. The branch rejects stale position and requires advancing timestamps. Its provisional 300 ms age and clock skew bounds still need verification against aircraft logs. Check the installed PX4 version and validate fusion and loss cases in simulation independently of person following. See [PX4 external position estimation](https://docs.px4.io/main/en/ros/external_position_estimation) and [Offboard mode](https://docs.px4.io/main/en/flight_modes/offboard).
- The converter, converter tests, calibration helpers and replay driver started from local GARUDASDK revision 65d276a. No Basalt binary, room data, model weights or calibration secrets are included.

## Offline tests

```sh
PYTHONPATH=interfaces:services/garuda-camera:bench:bench/follow_vio:hosts/pi5:hosts/pi5/oak:booth:services/garuda-follow python3 -B -m pytest -p no:cacheprovider -q bench/follow_vio bench/test_oak_vio_convert.py booth/test_booth_yaw.py booth/test_launcher.py hosts/pi5/oak/test_*.py hosts/pi5/test_mono_identity.py hosts/pi5/test_oak_stereo_state.py services/garuda-follow/tests/test_onboard_command.py hosts/pi5/test_mono_record.py hosts/pi5/test_oak_box.py hosts/pi5/test_oak_distance.py hosts/pi5/test_oak_capture.py hosts/pi5/test_oak_pair.py hosts/pi5/test_mono_state.py services/garuda-follow/tests/test_live_onboard.py
node --test hosts/pi5/demo/*.test.js
```

## Booth identity stress test

Run `python3 -B bench/reid_booth.py` from the repository root. To include the numeric replay, append the path to a single-selection identity JSONL. This replay assumes a single initial click and uses the recorded embeddings. It cannot infer why a reading is absent, so it disables the one-frame exception on legacy recordings. For the synthetic tests, the scheduler uses up to four crops per frame.

On 252668e, a newly visible 42% confidence bystander was included in the comparison but received no crop. That blocked all 150 return frames. The updated code acquired the 90% confidence target after 0.333 s with a dissimilar bystander and stayed unconfirmed with an identical competitor. The weak detection may veto an ambiguous match. It cannot become the selected person. Unreadable competitors can still block a return.

For 20 seeds, each with 30 missing target readings in 300 frames at 15 Hz, a known separated bystander raised the old mean count of confirmation transitions from 5.3 to 53.75. With this change, the mean is 5.3 in both conditions. A drop and a recovery count as two transitions. The isolated box must overlap its previous box by at least 65% IoU. Competing boxes must have a clear gap of over 25% of the larger width or height on at least one axis, plus a current appearance score below the rejection threshold. Those provisional values need labelled crossing data.

The local 74.93 s near/far capture had 1,039 frames and at most one visible person. Both versions produced 969 confirmed frames, eight confirmation transitions and two automatic binds. No correctness labels were available. The Bangalore GUI recording shows an intentional operator switch and contains no frame-aligned ReID vectors. Neither recording validates crowd identity.
