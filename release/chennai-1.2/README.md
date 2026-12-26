# Chennai handover · 1.2

**[Download the bench kit](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/GARUDA-Chennai-Bench-1.2.zip)** · [Checksum](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/GARUDA-Chennai-Bench-1.2.zip.sha256) · [All files](https://github.com/bhanuprakashjh/garuda-pi5/releases/tag/v2026.12.26-chennai-bench.2) · [Private feedback form](FEEDBACK.md)

Use this version for new **laptop and isolated Pi 5 tests**. Keep the working aircraft installation, flight controller and yaw settings unchanged. The named ZIP contains the complete desk lab and Pi bench subset. You do not need the GitHub source archive, the earlier 1.1 kit or a separate bridge patch to run it.

## What changed

| Area | What the team should see |
|---|---|
| Tracking | On a brief miss the follower can retain yaw for up to 150 ms after the last visible command. Forward speed is zero during the miss. The research bridge checks expiry again when consuming the command. The kit cannot transmit it. |
| Selection | A missed click is refused visibly. It cannot transfer to a later person. The confirmation prompt survives a brief gap. Once a person is lost, confirm the correct visible person before tracking resumes. |
| Operator page | The picture fits above the settings on a laptop. The next numbered step follows the actual selection. Scroll down for configuration. |
| Indoor simulation | Short interruptions cause a hold until pose data settles. A long outage, missing camera stream or implausible position jump ends the simulated mission. The scorer now checks PX4 records through touchdown. |
| Pi reporting | View missed detections, consecutive misses, result age, coverage, heat, camera type and VIO stop reasons. The summary leaves unreliable values blank and flags the attempt. |

**Evidence to review.** [Walking comparison, 22 s](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/1-walking-old-vs-new.mp4) · [Indoor interruptions, 33 s](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/2-indoor-mission-with-interruptions.mp4) · [Pi offline report with replays](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/Garuda-Pi5-Hailo-2026-12-26.html) · [Measurements and scripts](verification/README.md)

A Pi 5 with a real Hailo-10H ran detection and ReID while Basalt processed a separate OAK recording. One crop delivered 14.95 FPS at 98 ms p95 result age. Four repeated crops delivered 12.85 FPS at 145 ms. Both kept the selected synthetic target. Four crops produced 22 longer identity checks and one crop produced one. An earlier attempt stopped at 78.2 °C and completed on retry after cooling. The live camera, people crossing, simultaneous live depth and VIO, and sustained thermal performance still need local measurements.

## 1. Start on the laptop

1. Download the named ZIP and its checksum into a fresh folder. On Linux use the commands below. On Windows compare `Get-FileHash .\GARUDA-Chennai-Bench-1.2.zip -Algorithm SHA256` with the checksum file and extract the entire ZIP. If they differ, stop and obtain a new copy.
2. Open **START-HERE.html**. Watch the six recorded missions and use the [indoor guide](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/Chennai-guide.pdf). In the browser lab replay C01 and C02. Expect UNSCANNED and HOME respectively. Work through C01–C15 with your own attempt IDs. Save the JSON before each change.
3. Use `Desktop/ROUTE.html` to suggest up to two stops on the example survey. The export is a request for simulation. At an unfamiliar venue, use `Desktop/FIELD.html` with a site code. Note poor texture, reflective surfaces, moving obstacles and unknown space. The sample map describes only the synthetic room. Keep real layouts private.

```sh
sha256sum -c GARUDA-Chennai-Bench-1.2.zip.sha256 &&
unzip -q GARUDA-Chennai-Bench-1.2.zip &&
cd GARUDA-Chennai-Bench-1.2 &&
sha256sum --quiet -c SHA256SUMS
```

## 2. Use a provisioned bench Pi

Follow **BENCH.html** or the [print guide](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.26-chennai-bench.2/Pi-bench-guide.pdf) for setup, commands, checks and restoration. Use separate bench power and cooling. Remove the propellers and disconnect the vehicle battery, flight controller and every flight data link. Keep the bridge and senders stopped. Copy the Pi folder to a fresh `~/garuda-bench-1.2` so that it contains `session.py` directly. Preserve the installed booth and record the original service states.

| Attempts | Workload | Preparation |
|---|---|---|
| 1A–1C | Detector, ReID off | Working camera, 64-bit Pi 5 setup, Hailo runtime and approved detector model |
| 2A–2C | Detector and four OSNet crops | Group 1 plus the compatible ReID model |
| 3A–3C | Group 2 plus Basalt replay and laptop timing probe | OAK environment, ARM Basalt build and a complete local stereo/IMU session of at least 200 seconds |

Run each available group three times for 180 seconds per attempt, 27 minutes total plus setup and cooling. Keep **one consenting participant visible** throughout each measurement. In group 3, start the laptop probe about 15 seconds after each Pi measurement begins. Preserve unsuccessful runs. Use a new letter for a retry. If a prerequisite is missing, report the skipped group and the reason.

**Separate identity check outside the timed runs.** With the same bench isolation, select A, let A leave for two seconds, then return. Expect a hold until a new click. If consenting participants are available, try a crossing with similar clothing and a return with another person present. Watch whether the selected box changes people. A very short track handoff remains a known failure. Record the approximate time, labels A/B and the page message. Stop on persistent wrong selection, heat or loss of isolation. Restore only the original camera services and verify normal preview before leaving.

## 3. Send the results privately

Use section 04 of the bench guide to collect `Pi-summary.json` and, where available, `Laptop-summary.json`. Load both together on the start page. A dash means unavailable. Save flagged attempts even after a successful repeat. Return one private ZIP with the two summaries, your browser JSON reports, redacted observations and [FEEDBACK.md](FEEDBACK.md). Include cooling, starting temperature, camera and software versions, the status of the restored preview and any skipped cases. Keep raw logs, faces, maps, network details and credentials off public GitHub.

## Source and validation

The source retains Rathi's `booth-oak` history through the [1.1 baseline](https://github.com/bhanuprakashjh/garuda-pi5/releases/tag/v2026.12.25-chennai-bench.1). [Changes since 1.1](https://github.com/bhanuprakashjh/garuda-pi5/compare/v2026.12.25-chennai-bench.1...v2026.12.26-chennai-bench.2) include the missed-frame, selection, GUI, VIO and packaging work through 8556394, the independent camera-stop and recorder fixes, and the verification scripts. [Release contents](RELEASE.md) explain the boundaries. The 1.1 Desktop exercises and Pi VIO replay component are unchanged. See the newer [Gazebo experiments](../../bench/follow_vio/gazebo/BOOTH.md) and [indoor mission engineering guide](../../bench/indoor_handover/ENGINEERING.md) in the tagged source.

Desktop validation passed 1,854 Python tests, 246 JavaScript tests and 10 separate regression checks. On the Pi, 143 Python and 246 JavaScript tests passed on the earlier measured revision. The [verification notes](verification/README.md) distinguish actual Pi computation, synthetic inputs and rescored desktop flights.

### Rebuild from the source tag

Only maintainers rebuilding the kit need the [previous Desktop source ZIP](https://github.com/bhanuprakashjh/garuda-pi5/releases/download/v2026.12.25-chennai-bench.1/GARUDA-Chennai-Bench-1.1.zip). From a clean checkout of this tag run the following commands. The builder verifies the unchanged Desktop files against the published manifest.

```sh
OUT=$(mktemp -d)
python3 release/chennai-1.2/build.py build "$OUT" --desktop GARUDA-Chennai-Bench-1.1.zip
python3 release/chennai-1.2/build.py check "$OUT/GARUDA-Chennai-Bench-1.2.zip" --desktop GARUDA-Chennai-Bench-1.1.zip
python3 -m pytest tests/release/test_chennai_kit.py bench/test_pi_load.py
```

The print guide comes from BENCH.html using Chrome print styles, A4, with backgrounds enabled and browser headers and footers off.
