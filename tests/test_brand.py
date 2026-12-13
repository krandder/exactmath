import subprocess
import sys

import exactmath
import schanuel
from schanuel.cli import exactmath_main


def test_public_api_is_shared():
    assert exactmath.__all__ == schanuel.__all__
    for name in schanuel.__all__:
        assert getattr(exactmath, name) is getattr(schanuel, name)
    assert exactmath.parse("1/3") * schanuel.Real(3) == 1


def test_entry_points(capsys):
    assert exactmath_main(["1/0"]) == 2
    assert capsys.readouterr().err.startswith("exactmath:")
    for module in ("exactmath", "schanuel"):
        output = subprocess.check_output(
            [sys.executable, "-m", module, "15% of 86.40"], text=True
        )
        assert output.strip() == "12.96"
