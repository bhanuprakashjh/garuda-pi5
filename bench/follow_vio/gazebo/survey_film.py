"""Render a compact review from saved camera samples, stereo grids and postflight truth."""

import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from film import BLUE, LIGHT, MUTED, ORANGE, TEAL, encoder, font

TITLES = {
    "survey-plan": "Route from the desktop editor",
    "survey-loop": "Two stops and a retraced return",
    "survey-wall": "A partition across the route",
    "survey-change": "Someone enters the return path",
    "survey-unknown": "Missing survey strip (injected)",
    "survey-stale": "Delayed mission pose (injected)",
}


def load(p):
    return json.loads(p.read_text())


def draw(root, rows, i, layout, end, route, report):
    r = rows[i]
    frame = Image.new("RGB", (1280, 720), "#0C1723")
    d = ImageDraw.Draw(frame)

    def label(x, y, s, size=17, col=LIGHT, bold=False):
        d.text((x, y), s, font=font(size, bold), fill=col, anchor="lt")

    label(
        30,
        22,
        "GARUDA     /     CHENNAI     •     GAZEBO  +  PX4 SITL     /     GPS OFF",
        15,
        TEAL,
        True,
    )
    label(30, 54, TITLES[report["scenario"]], 29, LIGHT, True)
    label(854, 28, "MISSION CLOCK     /     2× playback", 16, MUTED)
    label(854, 57, f"{r['t']:+.2f} s", 22, LIGHT, True)
    phase = r["phase"]
    d.rounded_rectangle((1074, 49, 1248, 88), 7, "#16354c")
    d.text(
        (1160, 68),
        phase.upper(),
        font=font(20, True),
        anchor="mm",
        fill=ORANGE if phase == "stop" else TEAL,
    )
    with Image.open(root / "camera" / f"{r['n']}.jpg") as im:
        frame.paste(im.resize((800, 500), Image.Resampling.BILINEAR), (30, 109))
    d.rounded_rectangle((44, 121, 213, 152), 6, "#0c1723")
    label(54, 129, "LEFT CAMERA", 15, LIGHT, True)
    d.rounded_rectangle((846, 109, 1250, 609), 10, "#142637")
    ready = phase not in ["prepare", "scan"]
    label(
        862,
        130,
        "Final map"
        if phase in ["home", "stop"]
        else "Initial survey"
        if ready
        else "Survey in progress",
        18,
        LIGHT,
        True,
    )
    label(862, 163, "Observed", 15, TEAL)
    label(967, 163, "Obstacle", 15, ORANGE)
    label(1078, 163, "Unknown", 15, MUTED)

    def xy(p):
        return (round(1012 + 36 * p[0]), round(368 - 36 * p[1]))

    if ready:
        grid = end if phase in ["home", "stop"] else layout
        for y, row in enumerate(grid):
            for x, v in enumerate(row):
                if v:
                    u, w = xy(((x - 40) * 0.2, (y - 40) * 0.2))
                    if 858 < u < 1241 and 190 < w < 534:
                        d.rectangle((u - 3, w - 3, u + 3, w + 3), ["", "#19655f", ORANGE][v])
    for j in range(-4, 6):
        d.line([xy((j, -4.5)), xy((j, 4.5))], fill="#2d4657")
    for j in range(-4, 5):
        d.line([xy((-4.3, j)), xy((6.3, j))], fill="#2d4657")
    d.line([xy(p) for p in route], fill=BLUE, width=4)
    for j, p in enumerate(route):
        x, y = xy(p)
        d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=BLUE)
        label(x - 6, y + 12, str(j) if j else "H", 14, LIGHT, True)
    if i:
        d.line([xy(z["truth"]) for z in rows[: i + 1]], fill=LIGHT, width=3)
    u, v = xy(r["pos"])
    yaw = r["yaw"]
    d.line((u, v, u + 23 * math.cos(yaw), v - 23 * math.sin(yaw)), fill=TEAL, width=4)
    d.ellipse((u - 6, v - 6, u + 6, v + 6), fill=TEAL)
    label(862, 550, "Route", 16, BLUE, True)
    label(962, 550, "Truth", 16, LIGHT, True)
    label(1050, 550, "VIO heading", 16, TEAL, True)
    label(862, 581, "North up    /    1 m squares", 15, MUTED)
    label(30, 630, "SIMULATION ONLY     /     HOME DISTANCE FROM LOGGED TRUTH", 15, MUTED, True)
    label(30, 664, f"{math.hypot(*r['truth']):.2f} m", 23, LIGHT, True)
    if phase in ("stop", "home"):
        msg = "Return complete" if phase == "home" else "Stopped   /   " + r["reason"]
        label(240, 662, msg, 22, ORANGE if phase == "stop" else TEAL, True)
        label(839, 665, "Landing follows off screen", 17, MUTED)
    else:
        label(240, 664, "Depth from simulated stereo    /    Basalt VIO", 18, LIGHT)
    return frame


def render(file, paths):
    enc = encoder(file, 1280, 720)
    try:
        for root in paths:
            rows = load(root / "scored-mission.json")
            args = [
                load(root / "survey.json")["grid"],
                load(root / "end-map.json")["grid"],
                load(root / "request.json"),
                load(root / "mission-result.json"),
            ]
            for i in [*range(0, len(rows) - 1, 2), len(rows) - 1]:
                im = draw(root, rows, i, *args)
                enc.stdin.write(im.tobytes())
            im.save(root / "outcome.jpg", quality=93)
            for _ in range(22):
                enc.stdin.write(im.tobytes())
    finally:
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("encoding failed")


if __name__ == "__main__":
    render(sys.argv[1], list(map(Path, sys.argv[2:])))
