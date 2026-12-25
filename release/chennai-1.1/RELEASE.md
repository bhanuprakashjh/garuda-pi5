# Chennai evaluation 1.1

This is a local distribution for the desktop and an already provisioned lab Pi. The original archives and Git branches remain intact. Use START-HERE.html for this release. Desktop/READ-FIRST.txt describes the original nested indoor package. Follow BENCH.html for the Pi tests. The individual kit versions intentionally differ.

| Component | Provenance | Scope |
|---|---|---|
| Desktop | a38dfac | Extracted indoor kit 1.0 unchanged. The six recordings, evidence and 15 training reports retain their version IDs. |
| Pi | 425b738 on research/chennai-combined | Bench subset with the operator confirmation changes through f177081. |
| Pi/VIO | 65d276a | OAK recorder, replay, calibration, feeder, ARM build and session scripts. |
| Evaluation 1.1 | Local packaging changes | Combined start page, Pi procedure, measurement checks, privacy-filtered exports, local report table and integrity manifest. |

The Pi source descends from booth-oak dd504a0. The separate bridge branch is excluded. There is no flight launcher, installer, firmware image, downloaded HEF, Basalt binary or raw room recording here. Do not use the old separate click patch with this kit. The combined source already includes its reviewed successor. Do not add a second copy of the camera modules to the Python path.

## Differences from the source archives

- The packaged camera imports its local timing and tracking code. It reports the kit and crop setting, and refuses the transmit request endpoint. It can still compute shadow commands. The evaluation requires physical isolation and no sender running. Process checks are supplemental.
- The included session.py selects an explicit profile, checks models and selected-person status, and uses distinct result names. The booth environment is read as assignments, without executing shell commands. The default model directory and OAK owner still belong to the installed booth. Use a separate direct copy of the Pi folder. No code is copied over that installation.
- The workload logger prefers the camera's capture clock for gap calculations. It records counts of observations with a person, a confirmed selection and four crops. It adds coverage and timing sample counts. Desktop reports are a separate schema.
- The recording wrapper includes garuda-oak among the possible active camera owners. Only the raw recording step temporarily takes the camera. The comparison uses oak-shipped, with a replay for case 3. Reproduction requires the model files, existing camera environment, OAK Python environment and a compatible ARM solver or access to its build dependencies.
- The combined kit has local adaptations and is not a byte-for-byte checkout of the source commit. No changes were pushed. Use the ZIP and checksum together when sharing it.

## Read the measurements carefully

The desktop scenarios were run once per recorded condition. No Pi hardware or real camera was tested in this release check. The CPU cost of reading images from disk differs from a live stereo stream. Neither map accuracy nor real person identification can be inferred from this load comparison. The off, four-crop and replay profiles share the same research camera code. The original installed booth binary is not a measured control.

A subscriber can miss intermediate camera events. A measured long gap warrants review and does not count actual operator clicks. The laptop probe uses state age, event intervals and the median network round trip. It measures a timing estimate, excluding the display and the operator's own response. The camera checks the original click against its 700 ms limit, loss of visibility and a separate 300 ms interruption rule.

The report flags missing data and short measurement windows, including under 175 seconds of Pi observation or replay and under 55 seconds of laptop coverage. These are screening choices for this kit, not a flight threshold. Review the counts and the duration for every attempt. The original detailed log may contain command arguments, host information and file paths. Keep it private. Use only the structured summaries for routine transfer.

## Version checks

The original Pi ZIP matched 267 tracked files at 425b738. Both source ZIP checksums and the indoor and OAK internal manifests were checked. The combined source passed 1,334 Python and 231 JavaScript tests in the selected suites. The packaged subset passed 59 offline tests with desktop fixtures for the camera loop, load logger and VIO feeder. Fake hardware and short synthetic workloads also exercised the combined reporter. A stubbed systemd command check verified the requested service lists. Service restoration and performance on the real Pi remain unverified.

## Feedback layout

Keep operator notes and venue information private. Use separate subfolders in the returned ZIP. Put the Pi and laptop summaries in Bench, the individual simulation reports in Desktop, and the field logs and optional simulator requests in Observations. Include the site code and attempt IDs. Desktop/review.js can review a flat directory of desktop reports using Node 20 or newer. Use the top-level report table for Bench. No report is automatically sent or stored online.
