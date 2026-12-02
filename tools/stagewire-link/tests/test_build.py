"""build.py must explain a wrong environment instead of failing with a PyInstaller traceback."""

import importlib.util
import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1] / "build.py"


@pytest.fixture
def build():
    spec = importlib.util.spec_from_file_location("link_build", BUILD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _without(monkeypatch, *names):
    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name, *a, **k: None if name in names else real(name, *a, **k)
    )


def test_a_complete_environment_passes(build):
    build.check_environment()  # the test run itself has every dependency


def test_a_missing_pyinstaller_names_it_and_points_at_links_own_venv(build, monkeypatch, tmp_path):
    _without(monkeypatch, "PyInstaller")
    own = tmp_path / "python"
    own.write_text("")
    monkeypatch.setattr(build, "link_python", lambda: own)
    monkeypatch.setattr(sys, "executable", "/somewhere/else/api/.venv/bin/python")
    with pytest.raises(SystemExit) as exit_:
        build.check_environment()
    message = str(exit_.value)
    assert "missing pyinstaller" in message and "/somewhere/else/api/.venv/bin/python" in message
    assert f"{own} build.py" in message  # the exact command to run instead


def test_without_a_link_venv_it_says_to_install_the_dev_extras(build, monkeypatch):
    _without(monkeypatch, "PyInstaller", "pystray")
    monkeypatch.setattr(build, "link_python", lambda: None)
    with pytest.raises(SystemExit) as exit_:
        build.check_environment()
    assert "pyinstaller, pystray" in str(exit_.value) and 'pip install -e ".[dev]"' in str(exit_.value)


def test_already_running_in_links_own_venv_does_not_tell_you_to_switch(build, monkeypatch):
    _without(monkeypatch, "PyInstaller")
    monkeypatch.setattr(build, "link_python", lambda: Path(sys.executable))
    with pytest.raises(SystemExit) as exit_:
        build.check_environment()
    assert 'pip install -e ".[dev]"' in str(exit_.value)  # same interpreter: install, don't switch


@pytest.mark.skipif(sys.platform == "win32", reason="Windows files have no executable bit to preserve")
def test_linux_package_is_a_tar_gz_that_keeps_the_executable_bit(build, monkeypatch, tmp_path):
    import tarfile

    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "dist").mkdir()
    binary = tmp_path / "dist" / "stagewire-link"
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    archive = build.package("linux", "stagewire-link", "stagewire-link-linux-x64.tar.gz")
    with tarfile.open(archive) as tar:
        member = tar.getmember("stagewire-link")
    assert member.mode & 0o111  # users must not need chmod +x after extracting


def test_windows_package_is_the_bare_exe(build, monkeypatch, tmp_path):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "stagewire-link.exe").write_text("x")
    archive = build.package("windows", "stagewire-link", "stagewire-link-windows-x64.exe")
    assert archive.name == "stagewire-link-windows-x64.exe" and archive.exists()
