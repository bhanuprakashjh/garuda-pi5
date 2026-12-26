# Chennai evaluation 1.2

A local build for the desktop and an already provisioned lab Pi. It replaces 1.1 for new measurements. Use START-HERE.html, and BENCH.html for the Pi tests. Do not mix summaries of 1.1 and 1.2 in one table.

| Component | Source | Changed since 1.1 |
|---|---|---|
| Desktop | The published 1.1 ZIP, itself from a38dfac | No |
| Pi | The commit in Pi/REVISION.txt | Camera page, person selection, follow rules, load logger |
| Pi/VIO | 65d276a, as in 1.1 | No |
| Session tool and pages | release/chennai-1.2 | Yes |

## Fixed since 1.1

- **A click could be shown as accepted although it was refused.** This happened for the first click, on a person the camera had only highlighted by itself. The page now says CLICK NOT ACCEPTED.
- **A run did not start at 60 °C or above**, which some benches reach with the camera alone. The limit is now 75 °C. Runs that start above 60 °C are marked.
- **The reason for an early end of the VIO replay was missing.** Heat and program errors are now separate flags.
- **The CSI camera was reported as "unknown".** It is now "csi (cm3)".
- **The four-crop warning came on almost every run.** It now compares with the frames that show a person.

## New

- The camera keeps the last turn command through one or two frames in which the detector missed the person, for at most 150 ms after the last command that saw them. In this kit the command is only computed and shown.
- The question who to follow no longer blinks when a frame misses the person. The picture comes before the settings.
- Every run reports how often the detector missed the selected person, how often twice or more in a row, the longest miss, losses, and the age of each result. The simulations assumed 10% misses and 100 ms. **These two numbers from a real camera are what we need most.**

## Limits

This kit cannot fly. The camera refuses the request to send commands, and no bridge or sender is included. No Pi, real camera or aircraft was used to check it. The checks used simulated frames and stand-ins for the camera, the Hailo accelerator and the VIO program on a PC. The monitor can miss results between two updates. Four crops of one person measure load, not the quality of recognition in a crowd.

Keep operator notes and venue information private, as described in FEEDBACK.md.
