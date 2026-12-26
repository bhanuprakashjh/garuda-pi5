"""Private, local Gazebo Harmonic and PX4 SITL run. No hardware targets."""

import os
import re
import shutil
import signal
import socket
import subprocess as sp
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import cv2
from pymavlink.dialects.v20 import common as mav

from room import generate
from speeds import CASES, trajectory


def run(src, live, out, scenario, request=None):
    if scenario.startswith("survey-"):
        from survey import TARGETS, validate_request

        if not (Path(__file__).resolve().parents[1] / "simulation_config.json").is_file():
            raise FileNotFoundError("Missing bench/follow_vio/simulation_config.json. Extract the whole kit.")
        if scenario == "survey-plan":
            validate_request(request)
        elif scenario not in TARGETS or request is not None:
            raise ValueError("unknown survey")
    instance = (
        "45"
        if scenario
        in (
            "barrier",
            "cross",
            "walk",
            "combined",
            "matched",
            "corner25",
            "corner50",
            "damped25",
            "buffer",
            "slow",
        )
        else "43"
    )
    build = src / "build/px4_sitl_default"
    out.mkdir()
    os.chdir(out)
    Path("scenario.txt").write_text(scenario)
    etc = out / "etc"
    shutil.copytree(build / "etc", etc)
    rc = etc / "init.d-posix/rcS"
    rc.write_text(
        re.sub(
            r"^(uxrce_dds_client start .*|\. px4-rc.mavlink|mavlink boot_complete|\s*zenoh start)$",
            ":",
            rc.read_text(),
            flags=re.MULTILINE,
        )
    )
    models = generate(src, out, scenario)
    config = out / "server.config"
    config.write_text(
        "\n".join(
            l
            for l in (src / "src/modules/simulation/gz_bridge/server.config").read_text().splitlines()
            if "NavSat" not in l
        )
    )
    env = {
        "HOME": str(out),
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "GZ_PARTITION": "garuda_" + str(os.getpid()),
        "GZ_IP": "127.0.0.1",
        "GZ_SIM_SERVER_CONFIG_PATH": str(config),
        "PX4_SIM_MODEL": "gz_x500",
        "PX4_GZ_WORLD": "default",
        "PX4_GZ_STANDALONE": "1",
        "PX4_GZ_NO_FOLLOW": "1",
        "HEADLESS": "1",
        "__NV_PRIME_RENDER_OFFLOAD": "1",
        "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
    }
    for key, value in {
        "SIM_GZ_EN_GPS": 0,
        "SIM_GZ_EN_ODOM": 1,
        "SYS_HAS_GPS": 0,
        "EKF2_GPS_CTRL": 0,
        "EKF2_EV_CTRL": 15,
        "EKF2_HGT_REF": 3,
        "MIS_TAKEOFF_ALT": 1.35,
    }.items():
        env["PX4_PARAM_" + key] = str(value)
    env["PX4_GZ_MODELS"] = env["GZ_SIM_RESOURCE_PATH"] = str(models)
    env["GZ_SIM_SYSTEM_PLUGIN_PATH"] = str(build / "src/modules/simulation/gz_plugins")
    os.environ.update({k: v for k, v in env.items() if k.startswith("GZ_")})
    from gz.transport13 import Node

    node = Node()
    procs = []
    resources = ExitStack()

    def spawn(name, cmd):
        p = sp.Popen(
            cmd,
            env=env,
            stdout=resources.enter_context(open(name + ".log", "w")),  # noqa: SIM115 - ExitStack owns the stream
            stderr=sp.STDOUT,
            start_new_session=True,
            stdin=sp.DEVNULL,
        )
        procs.append(p)
        return p

    def px(cmd):
        if sitl.poll() is not None or gz.poll() is not None:
            raise RuntimeError("simulator exited")
        exe, *args = cmd.split()
        r = sp.run(
            [build / "bin" / ("px4-" + exe), "--instance", instance, *args],
            env=env,
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            timeout=5,
            check=False,
            text=True,
        )
        with open("samples.txt", "a") as f:
            print(cmd, r.stdout, file=f)
        return r.stdout

    try:
        gz = spawn(
            "gazebo",
            ["gz", "sim", "-s", "-r", "--headless-rendering", "-v", "2", str(out / "indoor.sdf")],
        )
        sitl = spawn("px4", [build / "bin/px4", "-d", "-i", instance, "-w", out, etc])
        from perception import Pipeline

        vio = Pipeline(
            node, live, instance, mask=scenario in CASES or scenario in ("masked", "combined")
        )
        for count in range(40):
            time.sleep(1)
            if "Startup script returned successfully" in Path("px4.log").read_text():
                break
            if sitl.poll() != None:
                raise RuntimeError("SITL boot failed")
        booth = scenario in CASES and CASES[scenario].policy == "booth"
        if booth:
            from booth_trial import trial, upstream

            modules = upstream(out.parent, CASES[scenario].code)
            link = modules[0].FcLink("127.0.0.1:0", "127.0.0.1", int(instance) + 1)
            rx = link.sock
            resources.callback(rx.close)
        else:
            rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            rx.bind(("127.0.0.1", 0))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tmp:
            tmp.bind(("127.0.0.1", 0))
            port = tmp.getsockname()[1]
        px(f"mavlink start -u {port} -o {rx.getsockname()[1]} -t 127.0.0.1 -m minimal")
        px("mavlink boot_complete")
        if booth:
            for stream in ("ATTITUDE", "LOCAL_POSITION_NED"):
                px(f"mavlink stream -u {port} -s {stream} -r 30")

        def heartbeat():
            encoder = mav.MAVLink(None, srcSystem=255, srcComponent=190)
            while sitl.poll() is None:
                data = encoder.heartbeat_encode(
                    mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 0, 0, mav.MAV_STATE_ACTIVE
                )
                rx.sendto(data.pack(encoder), ("127.0.0.1", port))
                time.sleep(0.5)

        threading.Thread(target=heartbeat, daemon=True).start()

        def wait(dt):
            t = vio.tick
            deadline = time.monotonic() + dt * 3 + 8
            while (vio.tick - t) * 1e-9 < dt:
                if time.monotonic() > deadline or vio.proc.poll() != None:
                    raise RuntimeError("sensor feed stopped")
                time.sleep(0.05)

        # Keep blocking Gazebo service calls outside the sensor callback process.
        mover = sp.Popen(
            [sys.executable, "-B", Path(__file__).with_name("scenario.py")],
            env=env,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            text=True,
            start_new_session=True,
        )
        procs.append(mover)

        def move(name, pose):
            mover.stdin.write(json.dumps([name, pose]) + "\n")
            mover.stdin.flush()
            reply = mover.stdout.readline()
            if reply.strip() != "ok":
                raise RuntimeError(reply)

        import json

        from gz.msgs10.pose_v_pb2 import Pose_V

        from perception import stamp

        truth = resources.enter_context(open("actors.jsonl", "w", buffering=1))  # noqa: SIM115 - ExitStack owns the stream

        def capture(m):
            actors = {
                j.name: [j.position.x, j.position.y, j.position.z]
                for j in m.pose
                if j.name in ("walker", "other")
            }
            if "walker" in actors:
                truth.write(json.dumps(dict(n=stamp(m), **actors)) + "\n")

        node.subscribe(Pose_V, "/world/default/pose/info", capture)
        wait(2)
        for tries in range(3):
            try:
                move(
                    "walker",
                    (8.0, 0.0, 0.0)
                    if scenario.startswith("survey-")
                    else trajectory(CASES[scenario], 0)
                    if scenario in CASES
                    else (3.35, 0.0, 0.0),
                )
                break
            except RuntimeError as e:
                print(e)
                if tries == 2:
                    print([k for k in node.service_list() if "pose" in k])
                    raise
        wait(6)
        print(vio.counts, vio.latest)
        px("commander mode auto:takeoff")
        wait(1)
        for topic in (
            "vehicle_visual_odometry",
            "vehicle_local_position",
            "sensor_gps",
            "estimator_status_flags",
            "vehicle_status",
        ):
            raw = px("listener " + topic)
            print(
                topic,
                [
                    x.strip()
                    for x in raw.splitlines()
                    if any(
                        k in x
                        for k in ("never", "cs_ev_", "cs_gnss_pos", "pre_flight_checks_pass", "xy_valid")
                    )
                ],
            )
        if "pre_flight_checks_pass: True" not in raw or vio.latest is None:
            raise RuntimeError("simulator preflight incomplete")
        px("commander takeoff")
        for j in range(5):
            wait(2)
            print(vio.counts, vio.latest)
        try:
            if scenario.startswith("survey-"):
                from survey import fly

                fly(vio, move, px, rx, port, scenario, int(instance) + 1, request)
            elif booth:
                trial(vio, move, px, link, port, scenario, modules)
            else:
                from exercise import exercise

                exercise(vio, move, px, rx, port, scenario, int(instance) + 1)
            Path("complete.txt").write_text("scenario ended")
        except Exception as failure:
            Path("aborted.txt").write_text(repr(failure))
            raise
        finally:
            px("listener vehicle_status")
            px("listener vehicle_local_position")
            px("commander land")
            wait(9)
        px("listener vehicle_status")
        px("shutdown")
        sitl.wait(timeout=6)
    finally:
        if "capture" in locals():
            node.unsubscribe("/world/default/pose/info")
        if "vio" in locals():
            vio.close()
        for p in reversed(procs):
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                p.wait(timeout=4)
            except sp.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
        resources.close()


if __name__ == "__main__":
    cv2.setNumThreads(2)
    run(*[Path(p).resolve() for p in sys.argv[1:4]], sys.argv[4] if len(sys.argv) > 4 else "walk")
