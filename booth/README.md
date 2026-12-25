# Garuda booth bridge: yaw-only person tracking on a real PX4 drone

Add-on for [bhanuprakashjh/garuda-pi5](https://github.com/bhanuprakashjh/garuda-pi5) (tested with commit `6103e65`)
on a Raspberry Pi 5 + Hailo-10H. The drone hovers in place (position and altitude held where the pilot
switches to OFFBOARD) and only turns to face the person selected on the camera page.
This research branch also changes the identity checks and optional recording. Keep the tested Pi installation separate.

## Research status

The 300 ms position age and clock skew bounds are provisional. Measure the actual message intervals and validate lockout and recovery in simulation before using a changed bridge. In the launcher mode, losing track holds the last heading setpoint and the original position while telemetry remains valid. There is no active search. Telemetry loss stops setpoint output. See [MAVLink position timestamps](https://mavlink.io/en/messages/common.html#LOCAL_POSITION_NED) and [PX4 Offboard mode](https://docs.px4.io/main/en/flight_modes/offboard).

## What it does
- `booth_yaw_bridge.py`: MAVLink/UDP bridge between Bhanu's on-drone command and the PX4 FC.
  - Sends `SET_POSITION_TARGET_LOCAL_NED` at 20 Hz, mask `504`: x, y, z locked at the OFFBOARD entry point,
    heading target integrated from the camera's yaw command, plus yaw-rate feed-forward (`--no-yaw-ff` = mask 2552).
  - No forward motion. Optional `--yaw-limit-deg` with return to the start heading; `--no-yaw-limit` follows all the way round.
  - Heading target never more than 15 deg ahead of the real heading; holds the heading when the command is invalid.
  - Reuses Bhanu's `fc_bridge.PiState` and `live_onboard.validate` (all of his command checks).
  - Guard rails like Bhanu's `fc_gate`: FC pinned by IP + port, independently advancing ATTITUDE and LOCAL_POSITION_NED (0.3 s each, maximum boot timestamp difference 0.3 s) and HEARTBEAT (1.5 s)
    freshness, FC reboot detection, and LOCKOUT (sends nothing) after FC loss / disarm / bridge stall in OFFBOARD
    until the pilot leaves OFFBOARD.
  - Never arms, disarms, changes mode or writes parameters. Requires `GARUDA_FC_BRIDGE=1 --real-flight-controller`
    (or `GARUDA_SIM=1 --simulator` for loopback SITL). `--dry-run` sends nothing.
  - Keeps one local `/api/events` viewer open, because `garuda_mono.py` only detects while a viewer is connected.
  - CSV log per run in `~/booth_yaw_logs` (state, heading vs target, setpoint vs actual position, Pi command, reason, position age and position boot timestamp).
- After a loss the camera waits for the operator (`hosts/pi5/mono_identity.py`): with or without re-ID, a person who was out of view
  for more than 0.3 s, or who came back under a new track number, gets no yaw command until someone clicks them on the page. The page
  highlights the likely person, or everyone who looks alike, and never selects by itself. `GARUDA_MONO_RECOVERY=auto` restores automatic
  recovery for simulation with a fixed camera; it is ignored with `GARUDA_MONO_MOUNT=vehicle`. Not covered: a swap with no gap, when
  someone crosses in front and takes over the track. Watch the box when people cross.
- A click counts for the camera frame it was made on. If that person was missed in any frame before the click arrives, if the camera
  stalled for more than 0.3 s, or if the click took more than 0.7 s, the page says `CLICK NOT ACCEPTED` and nobody new is followed:
  click again. On a vehicle only `/demo` can select. The plain page at `/`, the portal and a raised hand cannot.
- `test_booth_yaw.py`: offline tests (`python3 -m pytest -q test_booth_yaw.py`).
- `booth_setup_once.sh`: one-time Pi setup (systemd camera service with `garuda-mono.env`, hotspot + Ethernet at boot,
  bridge copy, stream patch).
- `booth_fly.sh dry|live|stop`: requires one explicit mode. Missing or unknown arguments stop before any service calls. Checks power/heat, camera, FC ping + data, finds the FC system ID, starts the bridge in tmux.
- `patch_stream_lowbw.py`: optional local tweak to `garuda_mono.py`: smaller browser stream (`GARUDA_MONO_STREAM_W/_Q/_NEW_ONLY`),
  only when set; detection uses the full frame. Original saved as `garuda_mono.py.bhanu`.
- `windows/`: one-click launcher (`GARUDA_DEMO.bat`: dry / live / stop / watch) and one-time SSH key setup.
- `fc_sdcard/etc/extras.txt`: PX4 SD-card startup file for the onboard MAVLink link over Ethernet (UDP 14540 to the Pi).
- `BENCH_STEPS.txt`, `FLY_STEPS.txt`: step-by-step bench and flight procedures.

## Setup used
Pi 5 8 GB, AI HAT+ 2 (Hailo-10H, HailoRT 5.3.0), Arducam AR0234 on CSI (`GARUDA_MONO_CAM=csi`, depth off),
Microchip SAMV71-based FC running PX4 1.17-alpha, Ethernet MAVLink (FC 192.168.100.3, Pi 192.168.100.12),
Holybro H-Flow (optical flow + rangefinder over DroneCAN), indoor, no GPS.

## Status (honest)
- Bench and loopback tests pass; flights: heading followed the target within 1-2 deg, position held to about 4 cm.
- Altitude: held the real height within about +/-2.5 cm in a 12 s OFFBOARD segment with the rangefinder fused.
  In one FC session the EKF stopped fusing the rangefinder (height from barometer) and the real height wandered
  0.5-0.7 m. Check before every takeoff: `listener estimator_aid_src_rng_hgt` must show `fused: True`.
- Not airborne-qualified. Fly props-off checks first, then tethered, pilot on RC with mode switch and kill switch.

## Safety
The pilot is always in charge: switch to Position to leave OFFBOARD at any time (`COM_RC_OVERRIDE=3` allows stick
takeover). Recommended PX4 settings: `COM_OF_LOSS_T=1`, `COM_OBL_RC_ACT=0`. Use at your own risk.
