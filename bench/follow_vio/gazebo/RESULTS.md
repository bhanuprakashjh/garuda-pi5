# Chennai simulation record · 25 December 2026

**Two combined flights completed the same indoor task with GPS off.** Each X500 used live Basalt poses to fly around a barrier, follow a simulated person, search after a fast exit, wait for scripted confirmation, resume following, land and disarm. The intended following distance was 3 m.

| Measure | Combined | Rebuilt runner |
| --- | ---: | ---: |
| Horizontal path during exercise | 9.22 m | 9.10 m |
| Gap at end of exercise | 2.88 m | 2.90 m |
| Range of gap over exercise | 2.80–4.75 m | 2.82–4.80 m |
| Loss to first suggestion | 2.37 s | 2.37 s |
| Loss to first resumed follow frame | 5.50 s | 5.50 s |
| Largest displacement during search | 2.04 cm | 2.03 cm |
| Nearest vehicle center to barrier footprint | 0.61 m | 0.63 m |
| Basalt RMS position error / peak | 2.75 / 6.47 cm | 1.87 / 4.60 cm |
| Poses scored / estimated | 1,013 / 1,052 | 1,015 / 1,054 |

The position error uses 3D simulator truth at matching timestamps over the available log, including rest. Gap is horizontal center to actor distance. The closest approaches exclude airframe dimensions. The machine was running other workloads during some trials. Each number describes a specific run.

## Other outcomes

- The heading-hold baseline ended 5.14 m away. Active search recovered and ended 2.66 m away. The original active search moved 0.67 m during loss despite a fixed horizontal position command. A later run that suppressed the shirt region in VIO moved 0.027 m. Its simulation speed was also lower. These observations do not isolate the cause.
- Straight walking ended 2.70 m away. In that run the filtered stereo gap had 4.4 cm mean absolute error. The follower can overshoot its requested distance even with accurate range. The combined variant limits the remaining commanded distance using the current measured gap.
- A crossing triggered a hold. The original controller moved up to 0.56 m beyond the hold location. The revised run requested the current estimated position and moved up to 0.26 m. The latter ran at lower simulation speed. Two matching jerseys in view caused a hold. A separate no-confirmation run saw only one matching shirt at a time. When the walker disappeared, the search turned back once and stopped at its travel limit.
- A left-only survey found no verified route and held. The two-sided survey selected a right bypass. The standalone bypass ended 2.63 m from the walker.
- Two additional concurrent trials stopped early when the latest accepted estimate lagged the camera frame by 448 ms and 512 ms. The runner requested landing in both cases. The subsequent crossing and disappearance trials completed. The first unscored integration attempts also exposed Gazebo service timeouts and a truncated actor log. The corrected harness isolates blocking calls and rejects incomplete actor coverage.
- All 16 scored records, including the hover check, intermediate versions and interrupted exercises, showed external vision fusion, no GPS fusion, no logged PX4 failsafe activation and landing followed by disarm. The exercise guard runs separately from PX4 failsafes. The records span different conditions and builds and should not be pooled as a success rate.

## Limits

The people are scripted rigid models. Tracking and stereo association use jersey color and image geometry. A scripted operator approves reacquisition in successful search trials. Production detection, learned ReID, unassisted identity recovery, actual camera behavior and Pi performance remain untested here. The single-barrier experiment does not demonstrate general collision avoidance or clearance for a physical aircraft.

The offline regression suite passed 488 Python and 197 JavaScript tests. See [the simulator guide](README.md) for the exact setup and measurement conventions.
