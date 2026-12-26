# Indoor mission engineering notes

The handover targets a local simulator. The bench recorder is an optional independent camera tool. No launcher or production service imports the mission code. The research branch descends from Rathi's booth-oak dd504a0 through 0f19e63. The camera capture module and writer tests come from GARUDASDK 65d276a under the same BSD licence with adjusted instructions for a separate host. No target device is needed for the checks below.

## Triage an incoming batch

Keep original files and prior releases. Extract the reports to a separate flat folder containing JSON only. Run these commands from the top of the handover on a PC with Node 20 or newer. Use a new destination outside the inbox for the result.

```sh
node --test lab.test.js
node review.js examples
node review.js "$INBOX" > "$REVIEW_OUTPUT"
```

The last command expects INBOX to name the extracted report directory and REVIEW_OUTPUT to be a new file. The reader accepts regular JSON files up to 8 MB and rejects conflicting contents with the same report ID. It only lists JSON files at the specified directory level. No scripts from the batch are run. Keep notes private. Review the original notes in a text editor.

|Status|Action|
|---|---|
|MATCH|The saved simulation trace and summary replay exactly. The operator's expected state matches. Read the reason and notes separately.|
|REVIEW|The trace replayed but the human prediction differs or was unsure. Check the expected event, map and coordinates.|
|INVALID|Preserve the original and inspect the parser message. Try the matching release if different. A changed trace can also reflect browser numerical differences.|
|MANUAL|Read the venue or bench record. Reconcile related IDs and missing measurements.|
|REQUEST|A proposed short route passes the recorded grid check. Queue for a fresh simulator run after manual review.|
|DUPLICATE|Identical report ID and bytes already included. Count only once.|

Exit 2 means an invalid file or empty batch. Exit 1 means at least one REVIEW and no invalid file. Exit 0 still requires manual triage. Replay checks consistency only. It cannot authenticate the submitter. In simulation files trace rows are [elapsed seconds, x cell, y cell, phase]. Home is [12,28] and east/north in metres are (x-12)/4 and (28-y)/4. Field logs contain human observations. A route request uses a different grid in 0.20 m east/north offsets from Home. It carries only one or two stops in the loop-v1 room. Keep the map identifiers separate.

## Rescore the recordings

From the extracted kit root set KIT to the absolute path. Use Linux Python 3.12 with NumPy, OpenCV, pyulog, pymavlink, Pillow and pytest. No simulator process is required for postflight scoring. Work on copies as the scorer writes two output files per trial. The supplied evidence includes the sensor estimates, telemetry and simulator ULog. It omits raw camera sequences. The video was derived from the originals.

```sh
KIT="$PWD"
WORK=$(mktemp -d)
cp -R "$KIT/evidence" "$WORK/recheck"
cd "$KIT/engineering/bench/follow_vio/gazebo"
python3 -B -m pytest -q -p no:cacheprovider test_survey.py
python3 -B survey_score.py "$WORK/recheck/"*
```

Review mission-result.json and scored-mission.json. The score aligns the initial translation at the first overlapping VIO sample, without scale or yaw fitting. Peak error covers the common 3D trajectory. Home distances are horizontal. The mission end is the last logged sample before the landing request. The post-landing metric uses the last truth position. Stop excursion measures maximum horizontal displacement from the first stop sample until the mission ends. The peak frame gap is separate from the injected consumer age.

For the six reference cases, require expected outcome, external vision fusion, no logged GPS position or velocity fusion, offboard operation, landed and disarmed, no failsafe, wall centre distance above 0.60 m, peak VIO error below 0.25 m, positive free-space evidence and stop excursion below 0.55 m. Returning runs must visit the points within 0.25 m, enter return, finish within 0.25 m and land within 0.30 m. The wall and unknown trials cannot begin horizontal travel. A changed corridor must leave the vehicle at the far end. A stale mission observation must interrupt the outbound leg. These are regression criteria for the synthetic world only.

## Reproduce on an equipped Linux simulator host

Use one instance at a time and an isolated workstation without hardware links. This source-only subset supports the survey scenarios below. It does not bundle a PX4 toolchain or Basalt binaries. The original run used Gazebo Harmonic 8.10, Python gz.transport13 and gz.msgs10, PX4 47ce421a88ca870eb8d55eccac5f80fc9b368948 with build/px4_sitl_default and Gazebo X500 assets, Basalt 0.1.7 and the desktop GVIO1 reader. GStreamer with x264 and DejaVu Sans is needed to render footage.

Set PX4 to your absolute local simulator checkout and LIVE to the matching executable. To build that reader locally, inspect build_live.sh first. Set BASALT_SRC to revision 0f3b2b5, BASALT_HEADERS to aa441ba3, BASALT_RELEASE to the compatible release prefix, plus SOPHUS, CEREAL and CLI11 include roots. Use matching Eigen, fmt, TBB and clang++ as in that script. Run the build once with a new LIVE filename. An existing ABI-compatible reader also works.

```sh
# From engineering/bench/follow_vio/gazebo with KIT, PX4 and LIVE set
set -e
export OPENBLAS_NUM_THREADS=1
RUNS=$(mktemp -d)
python3 -B -c 'import gz.transport13, gz.msgs10, cv2, numpy, pymavlink, pyulog'
for name in loop wall unknown change stale stall outage dark
do
  python3 -B run.py "$PX4" "$LIVE" "$RUNS/$name" "survey-$name"
  python3 -B survey_score.py "$RUNS/$name"
done
python3 -B run_plan.py "$PX4" "$LIVE" "$RUNS/plan" "$KIT/evidence/plan/input-plan.json"
python3 -B survey_score.py "$RUNS/plan"
python3 -B survey_film.py "$RUNS/review.mp4" "$RUNS/loop" "$RUNS/wall" "$RUNS/unknown" "$RUNS/change" "$RUNS/stale" "$RUNS/plan"
```

For a new editor request use a new output directory and substitute its JSON for input-plan.json. A request has no authority over simulator ports or map clearance. Only a fresh survey governs the run. If the runner times out, an age guard triggers or a route is refused, preserve the directory and count the attempt. The plan score assumes a successful return, so a conservative refusal will need separate review. Run time and timing guards depend on host load. The runner uses a private Gazebo partition and loopback control.

## What the controller can observe

The simulated X500 has 640 × 400 stereo at 15.625 Hz, a 75 mm baseline, and a 250 Hz IMU. Basalt provides odometry to PX4 and the survey. The planner starts over on every run. It assumes a clear start zone, turns in hover and projects stereo disparity in a horizontal height band from 0.77 to 1.68 m. It accumulates 0.20 m cells. At least six points in a cell are needed for a frame vote. Three occupied votes override free-space evidence. Three ray observations are needed for free space, ending short of a hit. Unknown cells block a route. The map stores north in increasing rows and east in increasing columns, origin index 40. A 3-cell radius and samples spaced at most 0.08 m check the path, including end caps. The vehicle faces each leg, advances position targets at up to 0.48 m/s and checks again as it moves. That rate limits target motion, not measured vehicle speed. Observations can persist for this short run and there is no general expiry or obstacle prediction.

The example loop travels to (2.4, 0) then (2.4, 1.4) m. The editor example travels to (1.8, 0) then (1.8, -1.2) m. Both reverse their points. The unknown test deliberately deletes the clear votes at east 1.2 m before validation. The change case inserts a visual actor at east 1.05 m after reaching the far point. The stale trial offsets one mission-consumer timestamp by 350 ms while keeping the underlying pose and the PX4 feed current. It exercises a timing decision only. Real estimator failure is untested.

The solver sometimes answers late, or camera frames go missing, and both catch up by themselves. When the pose is older than 180 ms, or the last frame is, the mission holds its last good position and heading. It repeats that command while it waits for frames. It goes on after poses have arrived without a gap for 0.5 s. It ends and lands when there is no good pose for 1 s, when it is not steady again within 2 s, at the fourth interruption, or when no camera frame arrives for 1 s.

The mission also ends, at any time and not only after an interruption, when the pose moves farther than the vehicle can have. The limit is 0.15 m plus 0.5 m/s and 0.10 rad plus 0.5 rad/s, from one frame to the next and since the interruption began. In 15 recorded missions normal motion used at most 71% of it. An error that grows more slowly than that is not noticed. Nothing here can tell it from real movement.

The stall trial delays the solver output by 0.45 s during the scan and again on the way out, for PX4 as well as for the mission. The outage trial delays it by 2.5 s. In the dark trial both cameras deliver nothing for 2.5 s while the gyro goes on. The last two must end in an early landing. `test_recovery.py` replays a recorded stall with a jump or missing frames added. The mission code never reads simulator truth. The world builder controls the actor and the independent scorer reads truth later.

## Optional camera data after a separate approved transfer

Only for a trusted, consented detached-camera session. Review capture metadata and paired timestamps first. Use the calibration for that specific device and stream mode. From engineering, inspect the help for bench/oak_vio_convert.py and bench/oak_vio_replay.py. Example offline commands with absolute paths and new outputs follow.

```sh
python3 -B bench/oak_vio_convert.py "$SESSION" "$DATASET" --basalt-calib "$VERIFIED_CALIB"
python3 -B bench/oak_vio_replay.py "$DATASET" "$REPLAY" --bin-dir "$BASALT_BIN" --config "$CONFIG"
```

The optional mapper requires its own validation. Record frame pairing, time offset, exposure, lost tracks, known-length error and final displacement at the same physical mark. Do not infer timing accuracy from matching counts. This release has no verified physical-map import or aircraft output.

## Scoring a camera outage on the research branch

For `survey-dark`, the last camera row supplies the reference time and the last accepted XY position. The scorer follows the PX4 log past that frame through touchdown. It checks the logged hold target, horizontal displacement from the stop point and any airborne failsafe. Missing ground truth or landing evidence prevents a pass. This check needs the original simulator topics, including `trajectory_setpoint`. It does not change the controller.

For this fixture, a logged hold must be within 2 cm of the reference by 0.5 s. The logged targets must stay there through at least 0.7 s in the first second. Peak simulated horizontal displacement must stay under 35 cm. These are criteria for comparing recorded simulations. They do not establish a stopping distance for an aircraft. See the [recorded trials and reproduction notes](../../release/chennai-1.2/verification/README.md).
