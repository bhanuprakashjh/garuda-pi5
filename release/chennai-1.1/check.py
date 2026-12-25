"""Check a release ZIP against the tagged source and optionally run the offline Pi tests."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
NAME = "GARUDA-Chennai-Bench-1.1"


def check(data, expected, label):
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"Digest mismatch for {label}")


def verify(archive, pi):
    expected = (HERE / (NAME + ".zip.sha256")).read_text().split()[0]
    check(archive.read_bytes(), expected, archive)
    manifest = (HERE / "SHA256SUMS").read_bytes()
    hashes = {}
    for line in manifest.decode().splitlines():
        digest, relative = line.split("  ./", 1)
        if relative in hashes or ".." in relative.split("/") or relative.startswith("/"):
            raise SystemExit("Invalid release manifest")
        hashes[relative] = digest
    with zipfile.ZipFile(archive) as z:
        members = [n for n in z.namelist() if not n.endswith("/")]
        if sorted(members) != sorted(f"{NAME}/{n}" for n in [*hashes, "SHA256SUMS"]):
            raise SystemExit("Unexpected ZIP contents")
        if z.read(f"{NAME}/SHA256SUMS") != manifest:
            raise SystemExit("Unexpected manifest")
        count = 0
        for name, digest in hashes.items():
            check(z.read(f"{NAME}/{name}"), digest, name)
            if name.startswith("Pi/"):
                rel = Path(name).relative_to("Pi")
                src = HERE / "overlay" / rel
                if not src.is_file():
                    src = REPO / rel
                check(src.read_bytes(), digest, src)
                out = pi / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, out)
                count += 1
            elif name in ("BENCH.html", "START-HERE.html", "RELEASE.md", "READ-FIRST.txt"):
                check((HERE / name).read_bytes(), digest, name)
        print(f"Verified {len(hashes)} payload files. Reconstructed all {count} Pi files.", flush=True)


def offline(pi):
    tests = ["hosts/pi5/test_detector_loop.py", "bench/test_pi_load.py"]
    for test in tests:
        shutil.copyfile(REPO / test, pi / test)
    vio = "VIO/services/garuda-vio/test_vio_feed.py"
    shutil.copyfile(HERE / "fixture_vio.py", pi / vio)
    shutil.copyfile(REPO / "bench/oak_vio_convert.py", pi / "VIO/bench/oak_vio_convert.py")
    paths = [".", "hosts/pi5", "services/garuda-follow", "interfaces", "bench",
             "VIO/bench", "VIO/services/garuda-vio"]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths), OPENBLAS_NUM_THREADS="1")
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                    "--tb=short", *tests, vio], cwd=pi, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--offline-tests", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "Pi"
        verify(args.zip, work)
        if args.offline_tests:
            offline(work)
