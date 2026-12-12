"""Check the public walkthrough without rendering media or loading optional modules."""

from pathlib import Path

import pytest

from examples.screen_demo import write_example
from vidsnap.recipes.screen import markdown_steps


def test_example_never_replaces_an_existing_folder(tmp_path: Path) -> None:
    path = tmp_path / "existing"
    path.mkdir()
    (path / "guide.md").write_text("keep")
    with pytest.raises(FileExistsError):
        write_example(path)
    assert (path / "guide.md").read_text() == "keep"


def test_demo_checklist_contains_a_wrong_value_a_gap_and_a_change() -> None:
    from examples.screen_demo import CHECKLIST, PANELS

    steps = markdown_steps(CHECKLIST)
    assert steps == ["Mode=fast", "Retries=3", "Region=west", "Workers=2", "Apply changes"]
    shown = [line for panel in PANELS for line in panel]
    assert "Retries: 5" in shown and "Retries: 3" not in shown
    assert not any("Region" in line for line in shown)
    assert [line for line in shown if line.startswith("Workers")] == ["Workers: 2", "Workers: 4"]
