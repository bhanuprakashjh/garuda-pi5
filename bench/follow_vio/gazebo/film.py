"""Make an annotated recording from saved Gazebo camera frames and logged telemetry."""

import json
import math
import subprocess as sp
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from room import WALLS
from speeds import CASES

TITLE = {
    "brisk40": "Rathi booth bridge   /   0.40 rad/s   /   brisk",
    "brisk50": "Rathi booth bridge   /   0.50 rad/s   /   brisk",
    "booth25": "Rathi booth bridge   /   0.25 rad/s",
    "booth40": "Rathi booth bridge   /   0.40 rad/s",
    "booth50": "Rathi booth bridge   /   0.50 rad/s",
    "straight50": "1.20 m/s walk   /   Damped yaw + braking room",
    "yawfix": "1.20 m/s corner   /   Damped yaw, 0.50 rad/s",
    "damped": "1.20 m/s corner   /   Braking room, 0.50 rad/s",
    "damped25": "1.20 m/s corner   /   Braking room, 0.25 rad/s",
    "slow": "0.55 m/s walk   /   Original",
    "original": "1.20 m/s walk   /   Original",
    "raised": "1.20 m/s walk   /   Higher limits",
    "matched": "1.20 m/s walk   /   Speed matching",
    "buffer": "1.20 m/s walk   /   Extra braking room",
    "arc075": "0.75 m/s crossing   /   0.25 rad/s",
    "arc120": "1.20 m/s crossing   /   0.25 rad/s",
    "arcfast": "1.20 m/s crossing   /   0.50 rad/s",
    "corner25": "1.20 m/s corner   /   0.25 rad/s",
    "corner50": "1.20 m/s corner   /   0.50 rad/s",
    "combined": "Barrier bypass and fast exit",
    "active": "Find the walker after a fast exit",
    "passive": "Same exit with heading held",
    "twin": "No confirmation after loss",
    "absent": "Walker stays out of sight",
    "missing": "Stale estimate during search",
    "pair": "Matching jerseys in view",
    "masked": "Fast exit with VIO masking",
    "crossfinal": "A bystander crosses",
    "crosscheck": "Pose delay interrupted the run",
    "walk": "Walking at 0.55 m/s",
    "detour": "Stereo obstacle bypass",
    "barrier1": "No evidence for a left bypass",
    "cross": "Initial crossing test",
}
LIGHT = "#EDF5FC"
MUTED = "#9FB4C8"
TEAL = "#4BE2C8"
ORANGE = "#FF9C61"
BLUE = "#70B6FF"


@lru_cache(None)
def font(size, bold):
    return ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans" + ("-Bold" if bold else "") + ".ttf", size
    )


def draw(root, rows, i):
    key = root.name
    r = rows[i]
    n = r["n"]
    frame = Image.new("RGB", (1280, 720), "#0C1723")
    d = ImageDraw.Draw(frame)

    def write(x, y, s, size=17, color=LIGHT, b=False):
        d.text((x, y), s, font=font(size, b), fill=color, anchor="lt")

    write(28, 18, "GARUDA     /     GAZEBO  +  PX4 SITL     /     GPS OFF", 15, TEAL, True)
    write(28, 49, TITLE.get(key, key), 29, LIGHT, True)
    write(865, 34, "SIM TIME", 14, MUTED, True)
    write(865, 58, f"{r['t']:+.2f} s", 21, LIGHT, True)
    d.rounded_rectangle((1022, 26, 1250, 81), 10, "#14374A")
    d.text(
        (1136, 54),
        r["mode"].upper(),
        font=font(21, True),
        fill=TEAL if r["mode"] in ("follow", "recovered", "bypass") else ORANGE,
        anchor="mm",
    )
    im = Image.open(root / "stereo" / f"{n}.png").crop((0, 0, 640, 400))
    frame.paste(im.resize((816, 510), Image.Resampling.BILINEAR), (28, 102))
    for p in r["people"]:
        x, y, w, h = p["box"]
        x, y, w, h = 28 + 1.275 * x, 102 + 1.275 * y, w * 1.275, h * 1.275
        d.rectangle((x, y, x + w, y + h), outline=ORANGE if p["kind"] == 0 else BLUE, width=2)
    d.rounded_rectangle((42, 116, 199, 146), 6, "#0C1723")
    write(54, 124, "LEFT CAMERA", 14, LIGHT, True)
    d.rounded_rectangle((863, 102, 1252, 612), 13, "#122535")
    write(884, 123, "TOP VIEW    /    1 m grid", 15, MUTED, True)

    def xy(p):
        return (round(959 + p[0] * 27), round(382 - p[1] * 27))

    for j in range(-4, 8):
        d.line([xy((-3, j)), xy((10.9, j))], fill="#20394B")
    for j in range(-2, 11):
        d.line([xy((j, -5)), xy((j, 8))], fill="#20394B")
    for a, b, c, e in WALLS + (
        [(2.66, -0.55, 3.04, 0.55)] if (root / "waypoints.json").exists() else []
    ):
        d.rectangle((xy((a, e)), xy((c, b))), fill="#668296")
    path = [xy(v["truth"]) for v in rows[: i + 1]]
    d.line([xy(v["walker"]) for v in rows[: i + 1]], fill=ORANGE, width=2)
    d.line(path, fill=TEAL, width=3)
    x, y = path[-1]
    theta = -r["yaw"]

    def point(a, radius):
        return (x + math.cos(a) * radius, y + math.sin(a) * radius)

    d.polygon([(x, y), point(theta - 0.675, 76), point(theta + 0.675, 76)], outline=TEAL, width=1)
    for (x, y), color in [
        (xy(r["walker"]), ORANGE),
        (path[-1], TEAL),
        (xy(r["other"]), ORANGE if key in ("twin", "pair") else BLUE),
    ]:
        d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color, outline="white")
    write(882, 542, "●  X500", 16, TEAL, True)
    write(996, 542, "●  Walker", 16, ORANGE, True)
    write(1120, 542, "●  Other", 16, ORANGE if key in ("twin", "pair") else BLUE, True)
    write(882, 576, "Paths from simulator ground truth", 15, MUTED)
    third = ("BASALT HEIGHT", f"{r['pos'][2]:.2f} m")
    if key in CASES:
        prev, nxt = rows[max(0, i - 2)], rows[min(len(rows) - 1, i + 2)]
        delta = np.subtract(nxt["truth"][:2], prev["truth"][:2])
        speed = np.linalg.norm(delta) / max(0.001, nxt["t"] - prev["t"])
        third = ("DRONE SPEED", f"{speed:.2f} m/s")
    second = ("STEREO GAP", "—" if r["gap"] is None or r["mode"] == "hold" else f"{r['gap']:.2f} m")
    booth = key in CASES and CASES[key].policy == "booth"
    if booth:
        p = next((p for p in r["people"] if p["kind"] == 0), None)
        second = ("IMAGE OFFSET", "Out of view" if p is None else f"{math.degrees(p['offset']):+.1f}°")
        third = (
            "WALKER SPEED",
            f"{CASES[key].speed:.2f} m/s" if 0 <= r["t"] < 7.2 / CASES[key].speed else "Stopped",
        )
    for j, (name, value) in enumerate(
        [
            ("TRUE GAP", f"{r['actual_gap']:.2f} m"),
            second,
            third,
        ]
    ):
        write(28 + 182 * j, 634, name, 13, MUTED, True)
        write(28 + 182 * j, 657, value, 22, LIGHT, True)
    note = {
        "follow": "Following the selected shirt",
        "turn": "Turning to keep the walker in view",
        "wait": "Heading held after loss",
        "grace": "Target lost. Braking.",
        "sweep": "Searching toward the last exit",
        "ask": "Awaiting a scripted confirmation",
        "verify": "Verifying shirt appearance",
        "center": "Scripted approval received. Centering.",
        "bypass": "Passing the barrier using stereo waypoints",
        "hold": "Holding position",
    }.get(r["mode"], r["mode"])
    if key in CASES and CASES[key].policy in ("yaw", "booth") and r["mode"] in ("follow", "turn"):
        note = "Yaw only. Holding position."
    if r["reason"]:
        note += "  /  " + r["reason"]
    write(593, 634, "TRACKING LOG     •     SIMULATED SUBJECTS", 13, MUTED, True)
    write(593, 658, note, 18, LIGHT)
    d.rectangle((28, 700, 1252, 704), fill="#23394B")
    d.rectangle((28, 700, 28 + 1224 * i / max(1, len(rows) - 1), 704), fill=TEAL)
    return frame


def encoder(file, w, h):
    return sp.Popen(
        [
            "gst-launch-1.0",
            "-q",
            "fdsrc",
            "fd=0",
            "!",
            "rawvideoparse",
            "format=rgb",
            f"width={w}",
            f"height={h}",
            "framerate=125/8",
            "!",
            "videoconvert",
            "!",
            "video/x-raw,format=I420",
            "!",
            "x264enc",
            "threads=3",
            "speed-preset=veryfast",
            "bitrate=2700",
            "key-int-max=30",
            "!",
            "h264parse",
            "!",
            "mp4mux",
            "faststart=true",
            "!",
            "filesink",
            f"location={file}",
        ],
        stdin=sp.PIPE,
    )


def render(file, paths):
    proc = encoder(file, 1280, 720)
    for root in paths:
        rows = json.loads((root / "scored.json").read_text())
        times = np.array([r["n"] for r in rows])
        for ts in range(int(times[0]), int(times[-1]) + 1, 64000000):
            i = int(np.argmin(abs(times - ts)))
            frame = draw(root, rows, i)
            proc.stdin.write(frame.tobytes())
            if i == len(rows) // 2:
                frame.save(root / "preview.jpg", quality=94)
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("video encode failed")


if __name__ == "__main__":
    render(sys.argv[1], list(map(Path, sys.argv[2:])))
