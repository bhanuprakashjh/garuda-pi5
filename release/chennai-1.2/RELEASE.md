# Chennai evaluation 1.2

Use this kit for new bench measurements. Keep the installed aircraft software and yaw settings unchanged. Extract the entire named ZIP on the laptop. Start with `START-HERE.html`. Follow `BENCH.html` for the Pi. Keep earlier test folders and summaries separate.

| Component | Version and scope |
|---|---|
| Desktop | The 1.1 laptop exercises, survey, route editor, film and six recorded examples from a38dfac are unchanged. |
| Pi | See Pi/REVISION.txt for the source commit. The builder uses the bundled tracker, adds the kit identifier and a result counter, and disables transmission. There is no bridge or flight launcher in the kit. |
| Pi/VIO | The replay subset remains at 65d276a. |
| Test tools | New session collector and offline results viewer for 1.2. |
| Research source | The newer Gazebo yaw, position interruption and camera outage experiments are in the tagged source. Download the two new films separately from the release page. |

## Changes for the operator

- A click on a missed person is refused immediately. Check the visible box and click again. The page no longer accepts that click on a later frame or reports a refused first click as successful.
- The confirmation question can stay visible through a brief miss of up to 0.2 seconds. After a loss the operator still has to confirm. A similar person inheriting a track number during a very short crossing can still be followed. Watch the box.
- The camera picture comes before the settings. The page highlights the correct next step.
- The follower can compute a yaw-only continuation for up to 150 ms after the last visible command. It requests zero forward speed during the miss. The research bridge checks the remaining time again on use. The packaged camera only displays computed output.

## Changes for the bench

- Starts are allowed below 75 °C. A warm start above 60 °C is marked. The report distinguishes a VIO heat stop from a program error. It identifies the CSI camera and checks the four-crop load against frames containing a person.
- The collector measures individual and consecutive misses, time between sightings, loss of selection and result age. Keep one consenting participant visible during timed measurements.
- The monitor checks a counter for each new detector result. A camera can skip captures before inference. A gap in the result counter indicates a different problem. If continuity is unknown or broken, the exported summary withholds miss, loss and first-delivery age statistics. Below 90% target coverage, it withholds miss and loss statistics. Keep the flagged attempt and repeat with a fresh ID. This cannot recover missing data or detect omissions outside the observed interval.
- Use the two JSON summaries together on the start page. Send feedback privately as described in FEEDBACK.md.

## What the Pi measurements cover

An earlier 1.2 build (8556394) ran on a Pi 5 with Hailo-10H. YOLO26m and OSNet processed generated images while Basalt replayed a separate OAK recording. Four repeats of one crop measure computational load. That setup cannot establish identity accuracy, live depth, simultaneous camera sharing, network delay or physical flight performance. An initial run stopped on heat. The repeat completed after cooling.

The final recorder and simulator scoring updates were checked on the desktop against synthetic events and recorded logs. Repeat the documented bench procedure on the provisioned Pi. The published kit and the engineering notes are at [Chennai 1.2 on GitHub](https://github.com/bhanuprakashjh/garuda-pi5/releases/tag/v2026.12.26-chennai-bench.2).
