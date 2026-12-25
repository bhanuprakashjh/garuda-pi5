# Gazebo indoor follow experiment

This is a desktop experiment on the Rathi booth-oak research branch. No launcher, service or deployed bridge imports this directory. The only target is a local PX4 simulator process. The runner creates a new output directory for each flight, copies startup files into it and launches Gazebo on a private partition. It uses a separate loopback MAVLink link with ephemeral ports and an emulated ground station heartbeat. It has no remote target argument.

## What drives the flight

- The indoor SDF contains textured walls, floor, ceiling, partitions, a corridor, and scripted humanoid models. The barrier cases add a 1.10 m wide obstacle. Bodies are rigid visual stand-ins, with no gait or contact model for people.
- The X500 carries two Gazebo RGB pinhole cameras at 640 × 400, 75 mm apart, at 15.625 Hz. The runner pairs exact timestamps and sends grayscale images and the simulated 250 Hz IMU to Basalt. This geometry approximates an OAK stereo pair. Real OAK optics, timing and compute cost need independent tests.
- The X500 uses no ideal odometry plugin. The runner converts Basalt poses and body velocity into Gazebo odometry messages. PX4 receives them through its simulation bridge with GPS input and fusion disabled. The bridge timestamps receipt. The covariance is assumed. Simulator truth is used for scoring and overlay only.
- The simulator uses color segmentation, a normalized jersey color vector, left/right blob disparity and the bench search state machine. The synthetic shirt match is a proxy for appearance. It cannot verify production Hailo detection or learned ReID. An initial single detection selects the subject. Approval after a search is a scripted event in positive cases. Multiple matching shirts or a nearby crossing trigger a hold.
- The barrier survey accumulates stereo disparity over ten starting views and chooses a short three-waypoint bypass using repeated surface hits and evidence beyond the obstacle. It assumes one fixed barrier and an open approach. It cannot certify an unseen path, rotor clearance or dynamic avoidance. The after-flight map uses additional frames for visualization.
- The combined case masks expanded simulated person boxes in the VIO input while keeping raw images for tracking, and limits forward setpoint lead by the excess measured range. Scenario times start when the walker starts moving. The camera and PX4 logs cover takeoff and landing too.

## Reproduction

The run used Gazebo Harmonic 8.10, PX4 SITL 47ce421a88ca870eb8d55eccac5f80fc9b368948, Python 3.12 with Gazebo transport13 and msgs10, NumPy, OpenCV, pymavlink, pyulog, matplotlib and Pillow. Video rendering uses GStreamer with x264 and DejaVu Sans. The pipe reader was adapted from GARUDASDK 65d276a, services/garuda-vio/basalt_live.cpp. The desktop library was Basalt 0.1.7. Its C++ ABI matters. Use the matching pinned headers and compile flags in build_live.sh. Do not mix other camera variant layouts with that binary.

Run these commands from this folder with a local PX4 tree that already contains build/px4_sitl_default and the Gazebo X500 assets. Use separate output directories and run one flight at a time. Scripts never install packages. The library prefix contains lib/libbasalt.so. The build script names the dependency paths it needs. A prebuilt matching GVIO1 reader also works.

```sh
./build_live.sh "$LIVE"
python3 -B -m pytest -q -p no:cacheprovider test_simulator.py
python3 -B run.py "$PX4" "$LIVE" "$OUT/combined" combined
python3 -B score.py "$OUT/combined"
python3 -B film.py "$OUT/flight.mp4" "$OUT/combined"
```

Scenario arguments include walk, passive, search, masked, cross, pair, twin, missing, barrier and combined. For the comparison plot, name the passive, search and barrier output folders passive, active and detour. Run score.py on each folder, then run assess.py from their parent with the run folder names as arguments. The output is in results. The recorded study also includes intermediate builds, reruns, and two interrupted trials. See the accompanying measurements for details.

## Interpreting the evidence

The scorer converts logged PX4 simulator truth to east, north, up, interpolates at camera timestamps, and aligns translation at the first comparable Basalt pose. It fits neither scale nor yaw. RMS is 3D position error over the overlapping log, including periods at rest. Gap is horizontal distance between the vehicle center and the Gazebo actor. Maximum hold movement is the largest displacement from the first detected loss or hold until recovery or trial end. Movement continues while the aircraft brakes. A fixed setpoint does not guarantee a stationary aircraft.

Review the ULog and event record together. Frame delay is measured in simulation time. On two concurrent test attempts a pose lag exceeded the 180 ms age guard, the exercise aborted, and the runner requested landing. Desktop processing under variable load gives no Pi throughput guarantee. Treat these as individual scenario observations. No flight-readiness, reliability or identity-accuracy claim follows from these runs.

## Walking speed experiments

See [the speed trials](SPEEDS.md) for measurements and limits. These cases run the Gazebo follower in this folder. They do not change the deployed booth bridge. Run sequentially with the same prerequisites listed above. Each directory must be new. Keep incomplete attempts separately if the stale pose guard stops a flight.

```sh
set -e
mkdir -p "$OUT"
set -- slow original raised matched buffer straight50 arc075 arc120 arcfast corner25 corner50 yawfix damped25 damped
for trial do
    python3 -B run.py "$PX4" "$LIVE" "$OUT/$trial" "$trial"
    python3 -B score.py "$OUT/$trial"
done
bench="$PWD"
(
    cd "$OUT"
    python3 -B "$bench/speed_score.py" "$@" > speeds.csv
    python3 -B "$bench/film.py" walking.mp4 slow original raised matched buffer arc075 arc120 arcfast
    python3 -B "$bench/film.py" corners.mp4 corner25 corner50 yawfix damped25 damped
    python3 -B "$bench/film.py" final-pair.mp4 straight50 damped
)
```

For the independent software-only yaw comparison, run from this directory with the same Python environment.

```sh
(cd .. && PYTHONPATH=..:../../interfaces python3 -B - <<'PY'
from demo import circle
for speed in (.55, .75, 1.2, 1.43, 1.5):
    for cap in (.25, .35, .4, .5):
        print(speed, circle(cap, speed))
PY
)
```

See [Rathi booth bridge trials](BOOTH.md) for the separate yaw-only comparison using upstream PX4 command and transport code.
