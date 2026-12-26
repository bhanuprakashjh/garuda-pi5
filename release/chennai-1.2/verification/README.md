# What ran on the Pi and the PC

26 December 2026 · [Team checklist](../README.md) · [Download the offline report with replays](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/Garuda-Pi5-Hailo-2026-12-26.html) · [Events, methods and results](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/Garuda-Pi5-Hailo-2026-12-26.zip)

## Real Pi compute, generated camera input

The tested revision was [8556394](https://github.com/bhanuprakashjh/garuda-pi5/commit/8556394631445ef5ee1d297197d1e18e32b134d3). A Pi 5 Rev 1.1 with 8 GB, Hailo-10H and HailoRT 5.3.0 ran the kit's detector and tracker on generated 1280 × 720 frames at 15 Hz. YOLO26m and OSNet ran on the accelerator. Basalt ran on the Pi with a **separate** recorded OAK stereo/IMU stream. The harness hid every tenth detection after inference. The recorder excludes the first second. Each configuration completed one timed 180 s run.

| OSNet workload | FPS | Skipped inputs | First delivery p95 | Extra identity checks after a miss | VIO delay p95 | VIO poses |
|---|---:|---:|---:|---:|---:|---:|
| One crop | 14.95 | 9 / 2,686 | 98 ms | 1 / 268 | 19.63 ms | 5,342 |
| Four copies of the same crop | 12.85 | 386 / 2,686 | 145 ms | 22 / 230 | 19.84 ms | 5,340 |

- Both completed runs retained the selection and logged zero VIO runner drops. Two stereo frames were unpaired in each run. [Seven completed workloads](load-comparison.csv) include shorter detector and moving-target comparisons. The moving silhouette was detected on all 359 processed frames. Three other drawings failed in the preliminary probe. A single suitable drawing measures throughput and cannot estimate real detection accuracy.
- With four crops, 22 misses left more than 200 ms between visible captures. That triggered another identity check. The gap between confirmed captures was 533–601 ms. Selection retained does not mean uninterrupted tracking. Fewer crops could hide a competing person. Keep operator confirmation and assess crossings separately.
- The one-crop repeat is an engineering comparison. The kit expects four crops in group 3, so its ReID and crop warnings are expected here. The out-of-view warning reflects 268 deliberately hidden detections out of 2,677 results after warm-up.
- An initial one-crop attempt stopped after 95 temperature samples at 78.2 °C under a separate 78 °C monitor. After cooling, the repeat completed. The runs started at different temperatures. The recorded peaks of 62.0 and 74.7 °C do not isolate crop cost. No throttling flag was observed.
- The local OAK replay was 179.9 s. The formal Chennai protocol requires a recording of at least 200 s and three attempts per group. Live depth, camera sharing, video streaming, the operator's network and physical flight remain unmeasured. The final reporting changes below were checked separately on the PC.

## Software simulations

The Pi and PC reproduced the same aggregate counts. In the circular walking model with 10% misses and 10% late results, each row used 20 seeds at a radius of 3 m. [All 200 yaw trials by condition](arc.jsonl) include a second set without added delay. The simplified yaw dynamics and the [Gazebo bridge tests](../../../bench/follow_vio/gazebo/BOOTH.md) are separate experiments. No aircraft settings changed.

| Speed | Simulated rate cap | Stayed in view with delay |
|---|---:|---:|
| 0.7 m/s | 0.25 rad/s | 20/20 |
| 1.2 m/s | 0.25 rad/s | 0/20 |
| 1.2 m/s | 0.40 rad/s | 18/20 |
| 1.2 m/s | 0.50 rad/s | 20/20 |
| 1.5 m/s | 0.50 rad/s | 6/20 |

- [Search](search.json) settled on the selected person in 31 of 40 varied scenarios with scripted confirmation. Passive tracking recovered in 0 of 40. In 20 negative cases there were two incorrect suggestions and no automatic resumes. The simulation recorded no translation while lost. The full benchmark comprised 370 trials.
- [Synthetic identity tests](identity.txt) used 4,500 scenes. A lone lookalike returning on the old track after a long loss produced 173 wrong suggestions and zero automatic wrong locks out of 300. A very short gap with track ID inheritance still caused **128 wrong locks in 300** adversarial trials. These are scripted cases, not field error rates.
- The stereo/IMU lab used a static generated room and a planned 4.25 m outbound route with a separately planned return. Basalt estimated a known ideal trajectory. It returned 540/540 poses with 2.02 cm RMS error and 4.24 cm endpoint error. An unknown strip prevented a route. A late pose triggered a hold 0.70 m into a separate return test. These are estimates against generated ground truth, not measured landing precision.

## What changed after the Pi run

1. **Recorder integrity.** The camera assigns each completed result a number in the same snapshot as its tracks. [Before](bench-before.json) and [after](bench-after.json) fixtures hide 270 missed results from the monitor. The old summary reported zero misses. The updated collector marks the stream incomplete and leaves the rate blank. A run with less than 90% target coverage also withholds miss statistics. The coverage threshold is a reporting choice to validate in the field.
2. **Camera-stop scoring.** The Pi and PC rescored six existing PX4/Gazebo logs. [Original](score-before.jsonl) and [revised](score-after.jsonl) results show why the distinction matters. Both camera outages landed early. The earlier controller trace moved 56.17 cm from the last frame with no logged hold and now fails. The revised trace showed a hold after 288 ms and a peak displacement of 31.71 cm. The first logged failsafe in both came after touchdown. Two short-interruption runs held twice and returned, with peak drift of 24.17 and 24.21 cm. Slow pose drift and simultaneous loss of camera and IMU timing remain open. See [mission criteria](../../../bench/indoor_handover/ENGINEERING.md). No Gazebo physics ran on the Pi.

## Reproduce offline

From the tagged source root, set KIT to the extracted kit directory. Use the existing project Python environment with NumPy, OpenCV, pymavlink and pyulog. The two compact JSON fixtures contain simulator telemetry only. The evidence ZIP also includes the timing events, a script to recompute confirmation intervals and historical harness snapshots. No model weights or camera footage are distributed.

```sh
V=release/chennai-1.2/verification
python3 "$V/check_metrics.py" "$KIT"
python3 "$V/check_dark_slices.py" .
python3 "$V/arc.py"
```

For the generated room, set BASALT_BIN to the directory containing a working basalt_vio executable. If your installation uses a sibling lib directory, add it to LD_LIBRARY_PATH for this shell. Use a new output directory. These commands create generated stereo data locally.

```sh
LAB=bench/follow_vio
OUT=$(mktemp -d)
python3 "$LAB/synthetic_room.py" "$OUT/room" --config "$LAB/simulation_config.json" --bin-dir "$BASALT_BIN"
python3 "$LAB/mapped_route.py" "$OUT/room" --replay-route --bin-dir "$BASALT_BIN"
python3 "$V/roundtrip.py" "$OUT/room" "$BASALT_BIN"
python3 "$LAB/search_trial.py" --benchmark "$OUT/trials.json"
```

With local copies of the original six simulator log directories, run `python3 "$V/check_flights.py" . "$LOGS"/{dark4,dark5,loop4,outage4,stall4,stall5}` in Bash. It scores temporary copies. The two dark fixtures above allow the braking comparison without those full logs.
