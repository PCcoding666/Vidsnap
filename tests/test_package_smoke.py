"""Public package entry-point contracts.

This catches a broken distribution layout where the documented import or CLI
entry point cannot be discovered by an installed user.
"""

import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest
from hatchling.build import build_sdist, build_wheel
from typer.testing import CliRunner

from vidsnap import __version__
from vidsnap.cli import app


def test_package_exposes_version_and_cli_app() -> None:
    assert __version__ == "0.2.0"
    assert app.info.name == "vidsnap"


def test_cli_help_is_available_from_the_installed_entry_point() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "VidSnap Harness" in result.stdout


def test_distributions_omit_workspace_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local build must never sweep unrelated working files into a release."""
    root = Path(__file__).resolve().parents[1]
    for filename in ("README.md", "pyproject.toml", "LICENSE"):
        shutil.copyfile(root / filename, tmp_path / filename)
    shutil.copytree(
        root / "src" / "vidsnap",
        tmp_path / "src" / "vidsnap",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    for directory in (".codex", "outputs", "private-notes", "docs/eval-results", "src/vidsnap"):
        folder = tmp_path / directory
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "scratch.md").write_text("local only")
    monkeypatch.chdir(tmp_path)
    dist = tmp_path / "dist"
    dist.mkdir()
    with tarfile.open(dist / build_sdist(str(dist))) as package:
        paths = {name.partition("/")[2] for name in package.getnames()}
    assert "src/vidsnap/cli.py" in paths
    assert "src/vidsnap/recipes/note.py" in paths
    assert "src/vidsnap/demo/fixtures/provenance.json" in paths
    assert not any(name.endswith("scratch.md") for name in paths)
    with zipfile.ZipFile(dist / build_wheel(str(dist))) as wheel:
        packaged = set(wheel.namelist())
    assert "vidsnap/recipes/note.py" in packaged
    assert "vidsnap/trace/assets/trace.html" in packaged
    assert not any(name.endswith("scratch.md") for name in packaged)
