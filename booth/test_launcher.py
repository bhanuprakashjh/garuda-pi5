"""Exercise invalid modes in a shell without system commands."""
import pytest


@pytest.mark.parametrize("args", [[], [""], ["dyr"], ["LIVE"], ["dry","live"], ["stop","extra"]])
def test_launcher_refuses_ambiguous_mode_before_any_actions(args, tmp_path):
    import subprocess
    from pathlib import Path
    script = Path(__file__).with_name("booth_fly.sh")
    # Empty search path, no external commands available even on regression.
    result = subprocess.run(["/bin/bash", str(script), *args], env={"PATH":str(tmp_path)},
                            capture_output=True, text=True, timeout=2)
    assert result.returncode == 2 and result.stderr.strip() == "Usage: booth_fly.sh dry|live|stop"
