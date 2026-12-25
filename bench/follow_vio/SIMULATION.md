# Active search and indoor simulation

This experiment runs on a desktop. It leaves the booth launcher, flight bridge, Pi services and handover unchanged. The Bangalore demonstration included an intentional change of person. None of its video frames are used as ground truth here.

## What happens after a fast exit

The virtual follower stops translating on detected loss, clears the walking trail and pauses for 0.2 s. If the last sighting was at least 27° off centre, it turns toward that edge. For a central occlusion it waits in place. The search uses the booth's 0.25 rad/s heading setpoint cap (14.3°/s). After a nominal 90° outward turn it reverses once if time and travel remain. It stops at 12 s or a cumulative yaw budget of 140° with a 0.5 s allowance for sampling and lag. This budget can expire before the camera returns to its starting heading.

The simulator checks appearance and overlap before steering on every tracked frame. During search it compares detections against the frozen initial selection. A candidate needs a cosine score of at least 0.80, a lead of 0.10 over other candidates and at least 0.30 s of consistent detections. A gap revokes any pending proposal. A brief dropout can restart verification. Stale poses, missing scores, ambiguous matches and loss during centering lead to a hold.

**Only an explicit simulated operator choice can restart following.** In positive scenes a script selects the known returning ID after at least 0.5 s. In challenge scenes it gives no approval. The camera must then centre the person within 7° and receive fresh tracking evidence. A second loss ends the trial. These scores include a scripted operator who knows the ground truth. They cannot measure unattended ReID accuracy or model a mistaken approval.

## Results from 370 synthetic trials

| Trial set | Heading hold | 65° sweep | 90° sweep |
| --- | ---: | ---: | ---: |
| Fixed side exits, confirmed and centred | 0/90 | 54/90 | 90/90 |
| Varied exits, confirmed and centred | 0/40 | — | 31/40 |
| Varied exits, ended within 15 cm of the 3 m target gap | 0/40 | — | 31/40 |

The nine remaining varied searches hit a time or travel limit. Median loss to first proposal was 4.87 s for the fixed 90° set. Maximum measured yaw travel during the search episode was 138.32°. Translation after detection of loss and before recovery was zero. This point model has no braking distance.

All 20 challenge trials ended in a hold. Two indistinguishable lookalikes produced wrong suggestions. Other challenges included sustained circling, absence, a handoff of the original track ID, overlapping people, missing appearance, no confirmation and a delayed pose. An identical replacement that keeps the same ID with no observed gap may still pass appearance checks. The appearance inputs are generated vectors. No learned model was trained or evaluated.

- The fixed set pairs both exit directions, five speeds from 1.1 to 1.5 m/s, three delays and three paths. The walker moves around a 3 m radius for 4.8 s, then stops, restarts later or walks 5 m outwards immediately.
- The varied set changes speed (1.05–1.70 m/s), arc duration (4–6 s) and delay (83–150 ms) before the outward walk. Each pair uses the same path parameters. The passive baseline can still detect a person who comes back into view.
- The camera runs at 15 Hz and the heading controller at 20 Hz. The simulator uses BoothYaw and OnboardFollower with a first-order heading response. It injects 8% missed detections during sweep and verification. The torso estimator receives synthetic depth with up to 2.5 cm of added range noise. Walking uses ideal poses delayed by 54 ms and assumes a clear initial corridor.
- In the separate 10 s fast tracking test in demo.py, a walker at 1 m/s on a 3 m circle left view after 5.65 s at 0.25 rad/s. Simulated caps of 0.35 and 0.50 rad/s kept the walker visible. The active search trials use the original cap throughout.

## GPS-free route and visual-inertial odometry

A separate experiment generates textured planes, 640 × 400 stereo images at 15 Hz with a 75 mm baseline and noisy 400 Hz IMU measurements. Desktop Basalt estimates poses for the initial survey. StereoSGBM returns within 30 cm of the starting height populate a 25 cm grid. Three views must support a clear cell. Any conflicting obstacle evidence blocks it. The planner also excludes cells adjacent to unknown space or obstacles. Ground truth is reserved for scoring.

The point vehicle took a 4.25 m path around the barrier. The nearest waypoint was 0.559 m from a simulated surface. With a late pose it held after 0.70 m. With an unknown strip across the map the planner found no route. A second sensor sequence follows a smoothed version of the planned path at fixed camera orientation.

| Desktop Basalt replay | Estimated poses / pairs | RMS position error | Endpoint error |
| --- | ---: | ---: | ---: |
| Survey | 270/270 | 2.1 mm | 2.2 mm |
| Planned path | 270/270 | 4.5 mm | 8.6 mm |

Errors are relative to the first IMU frame without scale fitting. This controlled scene has exact calibration, static texture and synchronized timestamps. The route controller uses ideal positions. Basalt runs separately on the generated path afterward. The walking and mapping experiments do not share a live estimator or controller. These tests cover neither PX4 closed-loop flight nor real-world clearance, drift or dynamic obstacles.

## Reproduce locally

Use Python 3.10 or newer with NumPy, OpenCV and pytest. Run from the repository root. Point BASALT_BIN at the directory containing the desktop basalt_vio executable, with its libraries on the loader path. Each run needs a fresh output directory. The search benchmark and unit tests also run independently without Basalt.

```sh
LAB=bench/follow_vio
OUT=$(mktemp -d)
python3 -B "$LAB/demo.py"
python3 -B -m pytest -q -p no:cacheprovider "$LAB/test_search.py"
python3 -B "$LAB/search_trial.py" --benchmark "$OUT/trials.json"
python3 -B "$LAB/synthetic_room.py" "$OUT" --config "$LAB/simulation_config.json" --bin-dir "$BASALT_BIN"
python3 -B "$LAB/mapped_route.py" "$OUT" --replay-route --bin-dir "$BASALT_BIN"
python3 -B "$LAB/report.py" "$OUT" "$OUT/trials.json"
echo "$OUT/replay.html"
```

Open replay.html locally to compare the same walk with and without search. Use the scene selector, Play and the time slider. The per-trial events are in trials.json. The survey score, map and mission results are in run/score.json, route.txt and mission.json. Basalt estimates may vary slightly between runs.
