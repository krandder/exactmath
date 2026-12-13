"""Executable application examples and guide snippets are part of the public contract."""

import re
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_readme_python_examples_are_self_contained(tmp_path):
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    examples = re.findall(r"```python\n(.*?)\n```", text, re.DOTALL)
    assert len(examples) >= 11
    for number, example in enumerate(examples, start=1):
        path = tmp_path / f"example_{number}.py"
        path.write_text(example, encoding="utf-8")
        runpy.run_path(str(path), run_name="__main__")


@pytest.mark.parametrize("script", ["compiled", "recipes", "checkout"])
def test_examples(script):
    runpy.run_path(str(ROOT / "examples" / f"{script}.py"), run_name="__main__")
