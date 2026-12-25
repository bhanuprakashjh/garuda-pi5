"""Generate an indoor SDF and a stereo X500 model in a fresh run directory."""

import math
import shutil

import cv2
import numpy as np

from speeds import CASES, trajectory

WIDTH, HEIGHT, FX, BASE = 640, 400, 400.0, 0.075
HZ = 15.625
EYE = (0.20, 0.0375, 0.105)
# Lower and upper corners in Gazebo ENU. Shared only by the scene and scorer.
WALLS = [
    (-3, -5, 11, -4.9),
    (-3, 7.9, 11, 8),
    (-3, -5, -2.9, 8),
    (10.9, -5, 11, 8),
    (2.1, -2.1, 7.1, -1.9),
    (6.9, -2.0, 7.1, -1.1),
    (1.0, 3.1, 1.3, 6.0),
    (8.3, 1.5, 8.9, 2.1),
]


def panel(name, pos, dim, texture):
    shape = f"<geometry><box><size>{dim}</size></box></geometry>"
    return f"""<model name="{name}"><static>true</static><pose>{pos} 0 0 0</pose><link name="wall">
      <collision name="solid">{shape}</collision>
      <visual name="panels">{shape}<material><ambient>1 1 1 1</ambient><diffuse>1 1 1 1</diffuse><pbr><metal><albedo_map>{texture}</albedo_map>
      <roughness>0.9</roughness><metalness>0</metalness></metal></pbr></material></visual></link></model>"""


def texture(path, name, w, h, seed):
    rng = np.random.default_rng(seed)
    w, h = max(180, int(w * 130)), max(180, int(h * 130))
    im = np.zeros((h, w, 3), np.uint8)
    for y in range(0, h, 90):
        for x in range(0, w, 115):
            c = int(rng.integers(135, 205))
            if name == "floor":
                c -= 60
            im[y : y + 88, x : x + 113] = (c + 12, c + 8, c)
            for a in range(14):
                i, j = x + int(rng.integers(3, 110)), y + int(rng.integers(4, 84))
                v = int(rng.choice([max(15, c - 55), min(c + 36, 245)]))
                cv2.rectangle(
                    im,
                    (i, j),
                    (i + int(rng.integers(2, 12)), j + int(rng.integers(2, 9))),
                    (v, v, v),
                    -1,
                )
            if name != "floor" and rng.random() < 0.35:
                cv2.putText(
                    im,
                    f"{seed:02d}-{x // 115:02d}",
                    (x + 12, y + 52),
                    0,
                    0.53,
                    (72, 60, 40),
                    2,
                    cv2.LINE_AA,
                )
    if name != "floor":
        cv2.rectangle(im, (0, h // 4), (w, h // 4 + 18), (80, 60, 23), -1)
        cv2.rectangle(im, (0, h // 4 + 21), (w, h // 4 + 26), (170, 135, 50), -1)
    assert cv2.imwrite(str(path), im)


def walker(name, x, y, color):
    skin = ".56 .29 .14"
    navy = ".03 .055 .095"
    shapes = []

    def part(pos, shape, c):
        geometry = (
            f"<box><size>{shape}</size></box>"
            if isinstance(shape, str)
            else f"<sphere><radius>{shape}</radius></sphere>"
        )
        shapes.append(
            f'<visual name="part{len(shapes)}"><pose>{pos}</pose><geometry>{geometry}</geometry><material><ambient>{c} 1</ambient><diffuse>{c} 1</diffuse><emissive>{c} 1</emissive></material></visual>'
        )

    part("0 0 1.18 0 0 0", ".25 .43 .59", color)
    part("0 0 1.61 0 0 0", 0.156, skin)
    part("0 0 1.68 0 0 0", 0.146, ".025 .02 .018")
    part("0 0 .87 0 0 0", ".245 .405 .17", navy)
    for n in (-1, 1):
        part(f"0 {n * 0.265} 1.31 0 0 0", ".145 .12 .26", color)
        part(f"0 {n * 0.265} .98 0 0 0", ".105 .108 .40", skin)
        part(f"{n * 0.04} {n * 0.105} .45 0 {n * 0.11} 0", ".17 .17 .79", navy)
        part(f"{n * 0.08 + 0.04} {n * 0.105} .065 0 0 0", ".285 .176 .125", ".06 .06 .07")
    return f'<model name="{name}"><static>true</static><pose>{x} {y} 0 0 0 0</pose><link name="person">{"".join(shapes)}</link></model>'


def survey_walls(scenario):
    # World builder and after-flight scoring only. Never supplied to the planner.
    walls = [
        (-3.6, -3.8, 5.3, -3.7),
        (-3.6, 3.7, 5.3, 3.8),
        (-3.6, -3.8, -3.5, 3.8),
        (5.2, -3.8, 5.3, 3.8),
        (-2.2, 1.9, -0.9, 2.2),
        (3.0, -2.2, 3.4, -1.5),
    ]
    if scenario == "survey-wall":
        walls.append((1.65, -1.2, 1.85, 1.1))
    return walls


def generate(src, out, scenario):
    models = src / "Tools/simulation/gz/models"
    dest = out / "models"
    for name in ["x500", "x500_base"]:
        shutil.copytree(models / name, dest / name)
    s = dest / "x500_base/model.sdf"
    body = s.read_text()
    cams = ""
    for name, side in [("left", 1), ("right", -1)]:
        cams += f"""<sensor name="{name}" type="camera"><pose>{EYE[0]} {side * BASE / 2} {EYE[2]} 0 0 0</pose>
        <topic>/oak/{name}</topic><update_rate>{HZ}</update_rate><always_on>1</always_on>
        <camera><horizontal_fov>{2 * math.atan(WIDTH / 2 / FX)}</horizontal_fov>
        <image><width>{WIDTH}</width><height>{HEIGHT}</height><format>R8G8B8</format></image>
        <clip><near>0.08</near><far>28</far></clip></camera></sensor>"""
    s.write_text(body.replace('<link name="base_link">', '<link name="base_link">' + cams))
    world = (src / "Tools/simulation/gz/worlds/default.sdf").read_text(encoding="utf-8-sig")
    world = world.replace("0.4 0.4 0.4 1", "0.87 0.87 0.87 1").replace(
        "<real_time_factor>1.0",
        "<real_time_factor>0.80"
        if scenario.startswith("survey-") or scenario in ("cross", "missing", "masked", "combined")
        else "<real_time_factor>1.25",
    )
    world = world[: world.index('<model name="ground_plane">')] + world[world.index("<light name=") :]
    content = ""
    layout = survey_walls(scenario) if scenario.startswith("survey-") else WALLS
    for i, (x, y, u, v) in enumerate(layout):
        file = out / f"panel{i}.png"
        texture(file, "wall", max(u - x, v - y), 3.8, i + 1)
        content += panel(f"wall{i}", f"{(x + u) / 2} {(y + v) / 2} 1.9", f"{u - x} {v - y} 3.8", file)
    texture(out / "floor.png", "floor", 14, 13, 100)
    for z, name in [(-0.05, "floor"), (3.85, "ceiling")]:
        content += panel(name, f"4 1.5 {z}", "14 13 .10", out / "floor.png")
    if scenario in ("barrier", "combined"):
        content += panel("barrier", "2.85 0 0.68", "0.38 1.10 1.36", out / "panel4.png")
    content += walker(
        "walker",
        8.0
        if scenario.startswith("survey-")
        else trajectory(CASES[scenario], 0)[0]
        if scenario in CASES
        else 3.35,
        0,
        ".9 .035 .004",
    )
    content += walker("other", 7, -3, ".9 .035 .004" if scenario in ("twin", "pair") else ".005 .06 .8")
    (out / "indoor.sdf").write_text(world.replace("</world>", content + "</world>"))
    return dest


# Red and blue simulation jerseys are intentionally distinct. A second red
# shirt provides the ambiguity test.
