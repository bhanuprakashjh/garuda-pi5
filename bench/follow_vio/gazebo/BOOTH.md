# Rathi booth bridge in Gazebo

25 December 2026 · Five desktop yaw-only trials · [Raw measurements](booth-results.csv)

At 3 m radius the 0.25 rad/s setting lost the 1.2 m/s walker. The 0.40 and 0.50 rad/s settings kept the torso inside the frame. At 1.5 m/s, 0.40 rad/s clipped the torso on 29 frames. Only the brisk trial used the full 0.50 rad/s command. No trial showed sustained shaking after the stop. The earlier 32° oscillation was measured in a separate translating research controller. These measurements do not justify a change to the aircraft. Keep the current deployment unchanged pending actual timing and validation.

| Walk (m/s) | Limit (rad/s) | Peak sent (rad/s) | Peak measured (°/s) | Edge frames | Missing frames | Heading span in last 3 s |
|---:|---:|---:|---:|---:|---:|---:|
| 1.2 | 0.25 | 0.250 | 21.2 | 23 | 167 | 0.004° |
| 1.2 | 0.40 | 0.400 | 26.9 | 0 | 0 | 0.028° |
| 1.2 | 0.50 | 0.426 | 27.7 | 0 | 0 | 0.031° |
| 1.5 | 0.40 | 0.400 | 32.3 | 29 | 0 | 0.046° |
| 1.5 | 0.50 | 0.500 | 33.7 | 0 | 0 | 0.034° |

The small final span in the first row means the bridge held heading after losing the walker at 4.396 s. A visible target touching either horizontal image edge counts as an edge frame. The 1.5 m/s crossing at 0.40 rad/s peaked at 38.69° bearing error, compared with 26.86° at 0.50. The slower cap retained a partial detection through the end of this short walk. No conclusion about sustained walking follows from that result.

## What actually ran

- The upstream files are exported from Rathi's booth-oak revision dd504a0 and verified by SHA-256 before import. The runner calls OnboardFollower, live_onboard.validate, BoothYaw and FcLink directly. The link reads PX4 SITL heartbeat, attitude and local position and sends position, heading and yaw-rate feed-forward over a private loopback link. It holds position on entering OFFBOARD. The bridge uses unlimited heading with the normal lead bound. No additional damping was applied.
- The harness substitutes for the HTTP camera reader, pilot actions and command-line scheduler. A red jersey detection yields a simulated camera selection at fixed confidence 0.9, with no learned ReID. The synthetic camera uses 640 × 400 frames at 15.625 Hz with a 100 ms queue before validation. The target travels 7.2 m along the same arc, then stops at 6.0 or 4.8 seconds. Five separate 15-second scenarios ran sequentially with one sample per condition. The bridge scheduler targets 20 Hz in simulated time. The longest tick interval was 92 ms. Camera age reached 160 ms at a tick. Neither measure is Pi latency.
- All five trials landed, fused external vision, ran offboard and logged no GPS fusion or PX4 failsafe. Peak VIO displacement error was below 3.8 cm. The measured yaw rate comes from simulator ground-truth heading over 200 ms. It can exceed the command cap. In the four successful trials the heading moved by at most 2.75° from three seconds after the stop to the end.
- The guarded BoothYaw controller reproduced all 1,806 logged ticks, including pre-stream, within 1e-6 for position, yaw and yaw rate, with matching state and send flags. This replays decoded controller inputs. It does not exercise packet freshness or failure injection. Those guards have separate offline tests.
- Desktop results leave the combined Pi detector, ReID, stereo and VIO load unmeasured. The current booth checkout has no onboard live VIO process connected to the detector. A single-person near/far identity recording is available. Labelled, consented crowd crossings and dropout recordings are still needed.

## Reproduce

Use the [Gazebo setup](README.md) with an absolute, fresh OUT directory and a checkout containing dd504a0. Run from this folder.

```sh
set -e
mkdir -p "$OUT"
git -C ../../.. archive dd504a0 booth/booth_yaw_bridge.py services/garuda-follow/onboard_command.py services/garuda-follow/onboard_source.py services/garuda-follow/live_onboard.py | tar -x -C "$OUT"
set -- booth25 booth40 booth50 brisk40 brisk50
for trial do
    python3 -B run.py "$PX4" "$LIVE" "$OUT/$trial" "$trial"
    python3 -B score.py "$OUT/$trial"
done
bench="$PWD"
(
    cd "$OUT"
    python3 -B "$bench/booth_score.py" "$@" > booth-results.csv
    python3 -B "$bench/film.py" booth-comparison.mp4 "$@"
)
```
