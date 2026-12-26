#!/usr/bin/env python3
"""Builds or checks the Chennai bench kit 1.2.

  build.py build OUT_DIR --desktop GARUDA-Chennai-Bench-1.1.zip
  build.py check GARUDA-Chennai-Bench-1.2.zip --desktop GARUDA-Chennai-Bench-1.1.zip

The Desktop part is taken unchanged from the published 1.1 ZIP. The Pi part comes from this
checkout, plus session.py from this folder and the VIO subset that 1.1 already carried."""

import argparse
import hashlib
import io
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OLD = HERE.parent / "chennai-1.1"
NAME, VERSION = "GARUDA-Chennai-Bench-1.2", "CHN-1.2"
PAGES = ("BENCH.html", "FEEDBACK.md", "Pi-bench-guide.pdf", "READ-FIRST.txt", "RELEASE.md", "START-HERE.html")


def require(ok, message):
    if not ok:
        raise SystemExit("STOP  " + message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(text):
    return {name: digest for digest, name in (line.split("  ./", 1) for line in text.splitlines())}


def bench_camera(source, version):
    """The detector for the bench: its own copies of the tracker, a kit marker, and no way to send."""
    def replace(old, new):
        nonlocal source
        require(source.count(old) == 1, "hosts/pi5/garuda_mono.py changed. Review the bench changes: " + old[:60])
        source = source.replace(old, new)

    replace(
        'sys.path.insert(0, "/home/garuda/garuda-sdk-deploy/hosts/pi5")\n'
        'sys.path.insert(0, "/home/garuda/garuda-sdk-deploy/services/garuda-track")\n',
        "# Bench release uses the supplied tracker and timing code even on a provisioned Pi.\n"
        "HERE = os.path.dirname(os.path.abspath(__file__))\n"
        'sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "services", "garuda-track")]\n',
    )
    replace(
        '"stats": {"timing": _progress.snapshot(),',
        f'"stats": {{"bench_kit": "{version}", "bench_crops": REID_BENCH_CROPS,\n'
        '                          "timing": _progress.snapshot(),',
    )
    if version == "CHN-1.2":
        # Count results inside the same locked snapshot as the track, not camera
        # captures (which can legitimately skip) or the later timing counters.
        replace(
            "            _state.update(stereo=stereo, onboard=onboard)",
            '            _state["publication"] = _state.get("publication", 0) + 1\n'
            "            _state.update(stereo=stereo, onboard=onboard)",
        )
        replace('"inferences": _stats["inferences"],', '"publication": s.get("publication"), "inferences": _stats["inferences"],')
    start = source.find('            elif u.path == "/api/transmit":')
    end = source.find("            elif u.path ==", start + 10)
    require(0 < start < end and "_transmit.ask(" in source[start:end], "The transmit request moved. Review it.")
    return (
        source[:start]
        + '            elif u.path == "/api/transmit":\n'
        + """                self._send(409, "application/json", b'{"ok":false,"reason":"bench only"}')\n"""
        + "                return\n"
        + source[end:]
    )


def pi_files(commit):
    """Same list as in 1.1. Name in the Pi folder -> content."""
    out = {}
    for name in manifest((OLD / "SHA256SUMS").read_text()):
        if not name.startswith("Pi/"):
            continue
        name = name[3:]
        if name == "session.py":
            data = (HERE / name).read_bytes()
        elif name == "REVISION.txt":
            data = f"{commit}\nBench subset with local packaging changes. See RELEASE.md in the parent directory.\n".encode()
        elif name == "hosts/pi5/garuda_mono.py":
            data = bench_camera((REPO / name).read_text(), VERSION).encode()
        elif name.startswith("VIO/"):
            data = (OLD / "overlay" / name).read_bytes()
        else:
            data = (REPO / name).read_bytes()
        out[name] = data
    return out


def desktop_files(archive):
    known = manifest((OLD / "SHA256SUMS").read_text())
    out = {}
    with zipfile.ZipFile(archive) as z:
        for name, digest in known.items():
            if name.startswith("Desktop/"):
                out[name] = z.read(f"GARUDA-Chennai-Bench-1.1/{name}")
                require(sha(out[name]) == digest, "Not the published 1.1 file: " + name)
    return out


def payload(desktop, commit):
    out = desktop_files(desktop)
    out.update({"Pi/" + k: v for k, v in pi_files(commit).items()})
    out.update({name: (HERE / name).read_bytes() for name in PAGES})
    return out


def write_zip(path, files):
    sums = "".join(f"{sha(files[n])}  ./{n}\n" for n in sorted(files)).encode()
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for name in [*sorted(files), "SHA256SUMS"]:
            info = zipfile.ZipInfo(f"{NAME}/{name}", (2026, 12, 26, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.endswith((".sh", "session.py")) else 0o644) << 16
            z.writestr(info, sums if name == "SHA256SUMS" else files[name])


def read_zip(path):
    with zipfile.ZipFile(io.BytesIO(Path(path).read_bytes())) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        require(len(names) == len(set(names)) and all(n.startswith(NAME + "/") for n in names), "Unexpected file names")
        files = {n[len(NAME) + 1:]: z.read(n) for n in names}
    require("SHA256SUMS" in files, "No manifest")
    sums = manifest(files.pop("SHA256SUMS").decode())
    require(sums == {n: sha(d) for n, d in files.items()}, "The files do not match SHA256SUMS")
    return files


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout.strip()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["build", "check"])
    p.add_argument("path", type=Path)
    p.add_argument("--desktop", type=Path, required=True, help="the published 1.1 ZIP")
    a = p.parse_args()
    if a.action == "build":
        require(not git("status", "--porcelain"), "Commit your changes first: the kit names its source commit.")
        target = a.path / (NAME + ".zip")
        write_zip(target, payload(a.desktop, git("rev-parse", "HEAD")))
        (a.path / (NAME + ".zip.sha256")).write_text(f"{sha(target.read_bytes())}  {target.name}\n")
        print("Built", target)
        return
    files = read_zip(a.path)
    commit = files["Pi/REVISION.txt"].decode().split()[0]
    expected = payload(a.desktop, commit)
    wrong = sorted(n for n in expected.keys() | files.keys() if expected.get(n) != files.get(n))
    require(not wrong, "Different from this checkout: " + ", ".join(wrong[:8]))
    print(f"All {len(files)} files match this checkout and the published Desktop part. Source {commit}")


if __name__ == "__main__":
    main()
