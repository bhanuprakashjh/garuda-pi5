# Chennai integration and test plan · evaluation 1.1

[Download the kit](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.25-chennai-bench.1/GARUDA-Chennai-Bench-1.1.zip) · [SHA-256 file](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.25-chennai-bench.1/GARUDA-Chennai-Bench-1.1.zip.sha256) · [Release](https://github.com/bhanuprakashjh/garuda-pi5/releases/tag/v2026.12.25-chennai-bench.1)

**Start on a laptop.** Extract the entire named ZIP and open `START-HERE.html`. It contains both guides, the recorded missions, a browser lab, Pi tools and a local results viewer. GitHub's automatic source downloads lack the packaged layout, PDFs and simulator evidence. No Git account or clone is needed for the team.

**Scope** — desktop simulation and isolated Pi measurements. Keep the aircraft installation unchanged. No firmware update, service installation, vehicle connection, arming, flight or live navigation is part of this release.

## 1. Confirm the download

The SHA-256 of `GARUDA-Chennai-Bench-1.1.zip` is `740adc3b5700f5bfb19595f9c7ce202f78621ef0b79ca0cbd446fe3f1c4430a0`. On Windows use `Get-FileHash .\GARUDA-Chennai-Bench-1.1.zip -Algorithm SHA256` in PowerShell. Compare the full value before extracting. On Linux, download both the ZIP and its checksum to the same new directory and run

```sh
sha256sum -c GARUDA-Chennai-Bench-1.1.zip.sha256 &&
unzip -q GARUDA-Chennai-Bench-1.1.zip &&
cd GARUDA-Chennai-Bench-1.1 &&
sha256sum --quiet -c SHA256SUMS
```

If a check fails, preserve the message and obtain a fresh copy. Keep original files intact. Use a separate directory for your own results.

## 2. Desktop exercises

| Task | Open from the extracted folder | Check and record |
|---|---|---|
| Watch the six recorded missions | `Desktop/Indoor-review.mp4` and `Desktop/Chennai-guide.pdf` | Two routes returned home. Four encountered a wall, unknown space, a blocked return or stale pose data. Each has one recorded run. |
| Check the browser lab | `Desktop/START.html` | Use **Replay JSON** with `examples/C01-EXAMPLE.json` under Desktop. Expect UNSCANNED. C02 should end at HOME. Then follow cards C01–C15 with your own site code and attempt IDs. Save JSON before each change. |
| Suggest a test path | `Desktop/ROUTE.html` | Mark up to two stops on the supplied survey. Export a request for a fresh simulation. It cannot drive a vehicle. |
| Document an unfamiliar room | `Desktop/FIELD.html` | Use a site code and record lighting, textures, reflective areas, obstructions and uncertainties. Keep any real map, names and photographs private. Never reuse the sample map as a survey of the new venue. |
| Inspect a result | `Desktop/ENGINEERING.md` | The included examples exercise the browser model. The separate Gazebo results have scored logs and PX4 ULogs under `Desktop/evidence`. |

The browser uses ideal motion and synthetic sensing. A browser pass says nothing about localization in an actual room. Record anything unexpected, including a refusal, an unexplained return, missing evidence or an outcome that changes on replay.

## 3. Pi integration

Use **BENCH.html** or **Pi-bench-guide.pdf** from the extracted kit at the bench. Follow its numbered procedure, including the service checks and restoration. The table below is for planning.

| Group | Required before starting | Workload |
|---|---|---|
| 1A–1C | Existing 64-bit Pi 5 booth with cooling, working camera, Hailo runtime, OpenCV, NumPy and approved detector HEF | Research camera with ReID off |
| 2A–2C | Group 1 plus `~/garuda-sdk-deploy/models/osnet_x1_0.hef` | Same camera with four OSNet crops |
| 3A–3C | Group 2 plus OAK Python environment, compatible Basalt ARM build, configuration and a complete local stereo/IMU recording of at least 200 seconds | Group 2 plus paced VIO replay and a separate laptop timing probe |

- **Isolate the bench first.** Remove propellers, disconnect the flight battery, flight controller and all vehicle data links. Use separate bench power. Keep the bridge and all command senders stopped. Stop if isolation is uncertain.
- Use the existing `garuda` account. Copy the **contents** of the extracted `Pi` folder into a fresh `~/garuda-bench-1.1` so that `~/garuda-bench-1.1/session.py` exists. Leave `~/garuda-sdk-deploy`, `~/booth` and `~/chennai-oak` intact. The tool reads vehicle camera settings from `~/booth/garuda-mono.env` and uses the installed detector model, by default `~/garuda-sdk-deploy/models/yolo26m.hef`.
- Record initial camera service states. From the new Pi directory run `python3 session.py check 1` and then `python3 session.py check 2`. Group 3 has its own preparation in section 02 of BENCH.html. The build scripts and recorder are included. A fresh Basalt build needs dependencies, network, space and extra time. [OAK environment reference](https://github.com/bhanuprakashjh/garuda-pi5/releases/tag/v2026.11.26-oak.3). Defer any group with missing prerequisites and record why.
- Complete the three 180-second attempts per available workload. Keep one consenting person visible in one open demo tab and confirm the selection. Use the same framing and settings for every run. During each group 3 measurement start the matching laptop probe about 15 seconds in. Keep failed attempts and use fresh IDs for retries.
- Stop the foreground process, restore only services that were active on arrival and verify the original picture. Record any discrepancy and keep the bench isolated for the local maintainer.

The baseline uses the same research camera as groups 2 and 3. Repeated crops measure workload. They cannot establish identity accuracy in crowds. The VIO test processes recorded data alongside a live detector. Live shared-camera VIO, room mapping, sustained Pi performance and autonomous flight remain unverified.

### Separate identity check outside the timed runs

With the same isolated setup, select one consenting participant. Have them disappear for two seconds and return. The page must hold until a fresh click, even with the same track ID. Confirm the visible person and retry after a camera restart. Record each outcome. If a second consenting participant is available, check a crossing and a departure with the other person still visible. Observe whether the selected box changes people. A swap during a brief gap can still occur. Record the sequence and approximate time. Stop the test if a wrong selection persists or a sender appears. Keep images local.

## 4. Return feedback privately

From the Pi bench directory run `python3 session.py collect pi "$HOME/Pi-summary.json"`. Copy that file to the laptop. If the laptop probes ran, use `python3 Pi/session.py collect laptop Laptop-summary.json` from the extracted kit root. Select both summaries together in `START-HERE.html`. Review every flag. Missing observations, timeouts, thermal or power flags, selection losses and short VIO replays all need a note. An empty row is inconclusive.

Use the [feedback template](FEEDBACK.md) for the accompanying notes. Send the project owner a single private results ZIP via your agreed channel. Review each file first. No automatic upload occurs. This GitHub repository is public. Exclude raw footage, room maps, personal information, credentials, calibration data, addresses, shell output, full logs, example reports and the kit itself.

## Engineering reference

The combined source follows `booth-oak` at `dd504a0`. Desktop is based on `a38dfac`, the Pi code on `425b738` including operator confirmation through `f177081`, and the VIO subset on `65d276a`. [Original packaging notes](RELEASE.md) describe local assembly **before publication**. The ZIP has been preserved byte for byte. Use tag `v2026.12.25-chennai-bench.1` for this snapshot.

- [Yaw guard review](https://github.com/bhanuprakashjh/garuda-pi5/compare/dd504a0682e968e1b66c9a14de3550fc1a646000...35ca4b5f9afdd25db720ed85dbc5864ffc426d99) isolates the bridge changes against the booth base. The combined branch already includes equivalent bridge code. Do not apply it twice. Flight launchers are excluded from the kit.
- [Simulator engineering](../../bench/follow_vio/gazebo/README.md), [walking](../../bench/follow_vio/gazebo/SPEEDS.md), [booth yaw](../../bench/follow_vio/gazebo/BOOTH.md) and [optional comparison movies](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.25-chennai-bench.1/GARUDA-Gazebo-Comparisons-1.1.zip) cover separate experiments. Their settings are specific to simulation.
- [Operator confirmation tests](../../hosts/pi5/test_operator_confirmation.py) and [ReID scenes](../../bench/reid_scenes.py) exercise synthetic cases. Never apply an earlier click patch over this release.
- The `overlay` directory contains just the Pi files added or changed for the distribution. The remaining Pi files come from matching paths in the tagged repository. Keep the ZIP layout intact. The test runner reconstructs this subset in a temporary directory and compares the archive, internal manifest and every Pi file. The VIO test fixture comes from the OAK source release.

From a clean Linux checkout of this tag with LF line endings, pass the path to your download. Verification uses only Python 3. The optional offline test run adds pytest, NumPy, OpenCV and the camera test dependencies. Use Node 20 or newer for browser tests.

```sh
python3 release/chennai-1.1/check.py /path/to/GARUDA-Chennai-Bench-1.1.zip
python3 release/chennai-1.1/check.py /path/to/GARUDA-Chennai-Bench-1.1.zip --offline-tests
node --test hosts/pi5/demo/*.test.js bench/indoor_handover/*.test.js
```

To rescore the six saved flights without a running simulator, work on copies as shown in `Desktop/ENGINEERING.md`. That document also lists the software and revisions for a new simulation.
