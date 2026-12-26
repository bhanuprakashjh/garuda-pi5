"""Uses the offline scorer with a compact selection of recorded Gazebo telemetry."""

from types import SimpleNamespace
from pathlib import Path
import json
import sys

src = Path(sys.argv[1]).resolve() / "bench/follow_vio"
sys.path[:0] = [str(src / "gazebo"), str(src)]
from survey_score import dark_evidence

for name in ("dark4", "dark5"):
    record = json.loads(Path(__file__).with_name(name + ".json").read_text())
    mock = SimpleNamespace(get_dataset=lambda table: SimpleNamespace(data=record["tables"][table]))
    values, checks = dark_evidence(mock, record["last"])
    print(name, values, checks)
    assert checks["no_airborne_failsafe"]
    assert checks["held_first"] == checks["stayed_put"] == (name == "dark5")
