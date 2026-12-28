"""Launch only the installed copy of each final desktop download."""

from pathlib import Path
import runpy
import subprocess
import sys

import pytest


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    main = runpy.run_path(str(Path(__file__).parents[1] / "scripts/build-desktop.py"))["main"]
    module = main.__globals__
    for name in ("BUILD", "DIST"):
        path = tmp_path / name
        path.mkdir()
        monkeypatch.setitem(module, name, path)
    return module


@pytest.mark.parametrize("copy_fails", [False, True])
def test_dmg_detaches_before_check_even_on_copy_failure(desktop, monkeypatch, copy_fails):
    install = desktop["BUILD"] / "Clean Install"
    install.mkdir()
    image = desktop["DIST"] / "release.dmg"
    app = install / (desktop["TITLE"] + ".app")
    mount = install / "volume"
    calls = []

    def run(tool, *args, **options):
        if tool == "hdiutil":
            calls.append(args[0])
            if args[0] == "attach":
                assert "-readonly" in args and args[-2:] == (mount, image)
            else:
                assert args == ("detach", mount)
        elif tool == "ditto":
            calls.append("copy")
            assert args == (mount / app.name, app)
            if copy_fails:
                raise subprocess.CalledProcessError(1, tool)
        elif tool == "codesign":
            calls.append("verify")
            assert "--verify" in args and args[-1] == app
        else:
            calls.append("launch")
            assert tool == app / "Contents" / "MacOS" / desktop["TITLE"]
            assert args == ("--smoke-test",) and options["cwd"] == tool.parent

    monkeypatch.setitem(desktop, "run", run)
    if copy_fails:
        with pytest.raises(subprocess.CalledProcessError):
            desktop["check_dmg"](image, install)
        assert calls == ["attach", "copy", "detach"]
    else:
        desktop["check_dmg"](image, install)
        assert calls == ["attach", "copy", "detach", "verify", "launch"]


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_download_launches_once_from_clean_directory(desktop, monkeypatch, platform):
    name = desktop["NAME"]
    if platform == "linux":
        executable = desktop["DIST"] / name / name
        executable.parent.mkdir()
    else:
        executable = desktop["DIST"] / f"{name}-windows-{desktop['ARCH']}.exe"
    executable.write_bytes(b"desktop")
    launches = []

    def check(path):
        assert path.name == executable.name and path.read_bytes() == b"desktop"
        assert desktop["BUILD"] in path.parents and " " in str(path.relative_to(desktop["BUILD"]))
        assert not path.samefile(executable)
        launches.append(path)

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setitem(desktop, "build", lambda: None)
    monkeypatch.setitem(desktop, "check", check)
    desktop["main"]()
    assert len(launches) == 1 and not launches[0].exists()
