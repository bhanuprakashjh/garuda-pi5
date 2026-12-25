# Chennai walking and turning trials

25 December 2026 · Gazebo Harmonic, PX4 SITL X500 and live Basalt stereo VIO · desktop simulation only

The 1.2 m/s walk outran the original follower. Increasing the setpoint limits alone produced the closest approach of all the straight trials, 1.71 m. The next controller to test is speed matching with extra braking room and damped yaw. It still undershoots the desired 3 m gap after a sudden stop.

## Method

- Straight trials start with the walker at 3.35 m, moving for four seconds and then stopping abruptly. Controller warmup starts around two seconds before motion. Corners use 3 m straight ahead, a 90° bend of radius 1.5 m, then another 3 m straight. They have no obstacle task. The follower points at the person and can cut the corner.
- The yaw trials hold position while the walker circles at 3 m radius for six seconds. Active search is disabled for these trials to measure loss independently of recovery. A miss means no detection of the selected jersey. The yaw setting limits the rate of change of the commanded heading. PX4 can exceed it while catching up.
- Scoring uses PX4 ground-truth velocity and attitude, the logged actor positions and the true horizontal gap at camera frames. Peak yaw uses 200 ms windows. Final heading span is the range over the last three seconds. VIO error uses the relative 3D displacement from the first aligned sample throughout the flight, including takeoff and landing.
- The simulator provides synthetic torso detections by color. Both stereo views use expanded boxes for every detected person and soft-fill them only on the VIO input. This tests the masking interface with synthetic detections. Missed or imprecise real OAK detections, Pi compute load and real people remain untested. Earlier masked experiments used a different mask. No paired comparison here isolates its effect.

## Controllers

The original limits are 0.90 m/s setpoint advance and 0.48 m maximum horizontal lead. The raised variant uses 1.50 m/s and 1.50 m. The earlier review did not specify both settings, so its raised-limit run is a separate comparison.

Speed matching estimates radial walking velocity from up to 460 ms of stereo world points using the current VIO position and camera bearing. The position command leads by at most 1.50 m. Braking can command up to 0.30 m of reverse lead in this clear simulated aisle. The braking-room variant reduces forward lead while walking by allowing for 0.6 seconds of motion and adjusts feed-forward gain. All matched trials use yaw gain 2.0, increased from 1.35. Damping accounts for 65% of the outstanding turn in the heading controller. The actor path and simulator truth are excluded from control.

## Findings

Each row represents one complete flight. See [the measurements](speeds.csv) and [reproduction instructions](README.md#walking-speed-experiments). All 14 completed trials fused external vision, used offboard mode, logged no GPS fusion or failsafe and landed. Two more attempts stopped on stale VIO, one during the braking-room test at 11.356 s with a 192 ms old estimate, the other 0.568 s before walking in the damping-only test with a 320 ms old estimate. Both landed. The successful retries used the same 180 ms age guard. Some flights ran concurrently on separate local simulator instances. The cause of the timing spikes has not been isolated.

### Straight walk and stop

| Walker | Controller | Heading cap | Peak speed | Speed in last walking second¹ | Largest gap | Closest | Final |
|---|---|---:|---:|---:|---:|---:|---:|
| 0.55 m/s | Original | 0.25 rad/s | 0.44 m/s | 0.43 m/s | 3.80 m | 2.56 m | 2.63 m |
| 1.20 m/s | Original | 0.25 rad/s | 0.45 m/s | 0.43 m/s | 6.25 m | 2.87 m | 2.87 m |
| 1.20 m/s | Raised limits | 0.25 rad/s | 1.39 m/s | 1.23 m/s | 4.75 m | 1.71 m | 1.93 m |
| 1.20 m/s | Speed matching | 0.25 rad/s | 1.43 m/s | 1.40 m/s | 3.98 m | 2.29 m | 3.05 m |
| 1.20 m/s | Extra braking room | 0.25 rad/s | 1.42 m/s | 1.29 m/s | 4.10 m | 2.65 m | 3.03 m |
| 1.20 m/s | Braking room and damped yaw | 0.50 rad/s | 1.42 m/s | 1.24 m/s | 4.10 m | 2.64 m | 2.95 m |

¹ Mean actual horizontal speed between 3 and 4 s. The original controller closes the gap once the walker stops. Looking only at the final distance hides how far it fell behind.

### Lateral crossing

At 0.75 m/s the 0.25 rad/s cap kept the person visible, with 11.5° peak bearing error. At 1.2 m/s with that cap the first missed detection came at 4.00 s and the controller waited. At 0.50 rad/s every frame retained the walker and peak bearing error was 18.7°. Measured peak yaw was 29.4°/s in that run.

The separate ten-second virtual camera test runs the actual OnboardFollower and BoothYaw software with a first-order vehicle model and assumed 100 ms delay. At 1.2 m/s it lost the subject after 3.25 s at 0.25 rad/s and 7.20 s at 0.35 rad/s. Both 0.40 and 0.50 rad/s lasted ten seconds. At 1.43 and 1.50 m/s only 0.50 rad/s lasted ten seconds among these four caps. The model does not validate the installed camera or vehicle. The launcher remains at 0.25 rad/s.

### 1.2 m/s corner

| Controller | Cap (rad/s) | Largest gap | Closest | Final | Peak yaw | Final heading span |
|---|---:|---:|---:|---:|---:|---:|
| Speed matching | 0.25 | 4.96 m | 2.63 m | 2.97 m | 20.8°/s | 15.1° |
| Speed matching | 0.50 | 3.95 m | 2.26 m | 3.00 m | 43.5°/s | 31.9° |
| Damped yaw | 0.50 | 4.09 m | 2.48 m | 2.97 m | 25.4°/s | 0.7° |
| Damped yaw with braking room | 0.25 | 5.13 m | 2.60 m | 2.93 m | 16.3°/s | 1.3° |
| Damped yaw with braking room | 0.50 | 4.20 m | 2.58 m | 2.94 m | 21.8°/s | 1.0° |

All five kept the actor in view. The undamped 0.50 trial was still turning at the end. The final combination briefly paused translation during the bend and had the best observed minimum separation among the three 0.50 variants. It still came 42 cm inside the target distance. These short single trials do not establish a minimum clearance, speed rating or flight readiness. Longer walks, repeated stops, congested scenes, reverse clearance, loss of depth and load-induced latency remain open.

## Separate identity tests

The Gazebo follower uses jersey appearance. The Pi identity owner was tested separately. With 30 missing vectors in 300 frames at 15 Hz (seed 123), a single stable isolated box produced 54 confirmation transitions on 20d64fc and 6 on the research branch. Tests also exercise a low-confidence returning person with 5, 6 and 8 visible tracks and four crops per frame. These synthetic vectors cannot verify real identity or rule out an ID switch. The booth-only patch contains no identity changes.
