"""Run from a parent of a clean checkout and logs. The scoring program writes to a temporary copy only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copyfile
import sys
import json

src = Path(sys.argv[1]).resolve() / "bench/follow_vio"
sys.path[:0] = [str(src / "gazebo"), str(src)]
from survey_score import evaluate

for item in sys.argv[2:]:
    d = Path(item)
    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        for pattern in ("*.txt", "*.json", "*.jsonl", "*.ulg"):
            for f in d.rglob(pattern):
                if not f.is_symlink() and f.is_file():
                    copyfile(f, p / f.name)
        r = evaluate(p)
        print(
            json.dumps(
                dict(
                    run=d.name,
                    **{
                        k: r[k]
                        for k in (
                            "accepted",
                            "outcome",
                            "fused_gps",
                            "fused_vision",
                            "failsafe",
                            "landed",
                            "checks",
                            "camera_stop_drift_m",
                            "logged_hold_s",
                            "first_failsafe_s",
                            "touchdown_s",
                            "hold_drift_m",
                            "after_land_m",
                        )
                        if k in r
                    },
                )
            )
        )
