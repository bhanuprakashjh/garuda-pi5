"""Generate known-motion stereo/IMU inputs, run desktop Basalt and score its poses."""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

from trail import Poses

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oak_vio_convert import basalt_calibration
from oak_vio_replay import replay

SIZE = (640, 400)
K = np.array([[400.0, 0, 320], [0, 400.0, 200], [0, 0, 1.0]])
CAM = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])
BASE = 0.075
FPS = 15
SECONDS = 18


def motion(t):
    """Smooth loop in right, forward, up coordinates. Rest at each end."""
    u = np.clip((t - 1) / 16, 0.0, 1.0)
    a = 2 * math.pi * (10 * u**3 - 15 * u**4 + 6 * u**5)
    p = np.array([1.45 * math.sin(a), 0.40 * (1 - math.cos(a)), 0.0])
    yaw = -0.12 * math.sin(2 * a)
    c, s = math.cos(yaw), math.sin(yaw)
    return p, yaw, np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def planes(rng):
    # Textured rear wall, a narrow barrier and a side panel. All face the camera.
    for near, far, y in [(-8.0, 8.0, 4.8), (-0.45, 0.45, 2.6), (2.0, 4.0, 2.1)]:
        width = round((far - near) * 110)
        texture = rng.integers(20, 236, (880, width), dtype=np.uint8)
        texture = cv2.GaussianBlur(texture, (5, 5), 0.85)
        for _ in range(width // 2):
            x, z = rng.integers([0, 0], [width, 880])
            cv2.rectangle(texture, (x, z), (x + 10, z + 12), int(rng.integers(10, 246)), -1)
        # Pixel coordinates on the texture -> world coordinates.
        yield texture, np.array([[1 / 110, 0, near], [0, 0, y], [0, -1 / 110, 4.0]])


def render(scene, t, baseline, rng, trajectory=motion):
    position, _, R = trajectory(t)
    eye = position + R[:, 0] * baseline
    image = np.zeros(SIZE[::-1], np.uint8)
    for texture, world in scene:
        local = world.copy()
        local[:, 2] -= eye
        H = K @ CAM.T @ R.T @ local
        # The route may pass the front panels. Never project behind the camera.
        if H[2, 2] <= 0.01:
            continue
        cv2.warpPerspective(texture, H, SIZE, dst=image, borderMode=cv2.BORDER_TRANSPARENT)
    return np.clip(image.astype(float) + rng.normal(0, 1, image.shape), 0, 255).astype(np.uint8)


def generate(dataset, seed, trajectory=motion):
    dataset.mkdir(parents=True, exist_ok=False)
    imu_to_left, lr = np.eye(4), np.eye(4)
    imu_to_left[:3, :3] = CAM.T
    lr[0, 3] = -BASE
    rig = {
        "width": SIZE[0],
        "height": SIZE[1],
        "left_to_right_m": lr.tolist(),
        "imu_to_left": imu_to_left.tolist(),
        "imu_to_left_unit": "m",
        "left_k": K.tolist(),
        "right_k": K.tolist(),
    }
    (dataset / "basalt_calib.json").write_text(json.dumps(basalt_calibration(rig, 400)))
    pairs = SECONDS * FPS
    (dataset / "conversion.json").write_text(
        json.dumps({"pairs": pairs, "seed": seed, "synthetic": True})
    )
    rng = np.random.default_rng(seed)
    scene = list(planes(rng))
    for cam in (0, 1):
        path = dataset / "mav0" / f"cam{cam}"
        (path / "data").mkdir(parents=True)
        with (path / "data.csv").open("w") as f:
            f.write("#timestamp [ns],filename\n")
            for frame in range(pairs):
                t = frame / FPS
                stamp = round((1 + t) * 1e9)
                image = render(scene, t, BASE * cam, rng, trajectory)
                if not cv2.imwrite(
                    str(path / "data" / f"{stamp}.png"), image, [cv2.IMWRITE_PNG_COMPRESSION, 1]
                ):
                    raise OSError("failed image write")
                f.write(f"{stamp},{stamp}.png\n")
    path = dataset / "mav0" / "imu0"
    path.mkdir()
    with (path / "data.csv").open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["#timestamp", "wx", "wy", "wz", "ax", "ay", "az"])
        dt = 1 / 400
        for tick in range(-80, SECONDS * 400 + 80):
            t = tick * dt
            p, _, R = trajectory(t)
            a, y1, _ = trajectory(t - dt)
            b, y2, _ = trajectory(t + dt)
            gyro = np.array([0.0, 0.0, (y2 - y1) / (2 * dt)]) + rng.normal(0, 0.0007, 3)
            accel = R.T @ ((a + b - 2 * p) / dt**2 + [0, 0, 9.81]) + rng.normal(0, 0.009, 3)
            writer.writerow([round((1 + t) * 1e9), *gyro, *accel])


def score(run, trajectory=motion):
    poses, n, _ = Poses.read(run)
    # Express both trajectories in the initial IMU frame. No fitted scale or loop correction.
    first = np.linalg.inv(poses.matrices[0])
    start, _, initial = trajectory(poses.times[0] / 1e9 - 1)
    errors, angles = [], []
    for stamp, estimate in zip(poses.times, poses.matrices):
        pos, _, R = trajectory(stamp / 1e9 - 1)
        local = first @ estimate
        errors.append(np.linalg.norm(local[:3, 3] - initial.T @ (pos - start)))
        angles.append(
            math.degrees(math.acos(np.clip((np.trace(local[:3, :3].T @ initial.T @ R) - 1) / 2, -1, 1)))
        )
    return {
        "pairs": n,
        "poses": len(errors),
        "rmse_m": round(float(np.sqrt(np.mean(np.square(errors)))), 4),
        "endpoint_error_m": round(float(errors[-1]), 4),
        "peak_error_m": round(float(max(errors)), 4),
        "peak_rotation_error_deg": round(max(angles), 3),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--bin-dir", type=Path)
    parser.add_argument("--seed", type=int, default=25)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    dataset, run = args.out / "dataset", args.out / "run"
    generate(dataset, args.seed)
    replay(dataset, run, args.config, args.bin_dir)
    result = score(run)
    (run / "score.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
