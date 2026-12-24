import json
import subprocess
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import system_permissions as permissions


@pytest.fixture
def launch(monkeypatch):
    calls = Mock()
    monkeypatch.setattr(permissions.os, "startfile", calls.startfile, raising=False)
    monkeypatch.setattr(permissions.subprocess, "run", calls.run)
    monkeypatch.setattr(permissions.subprocess, "Popen", calls.popen)
    calls.popen.return_value.wait.return_value = 0
    return calls


@pytest.mark.parametrize("system,platform", [("darwin", "macos"), ("win32", "windows"), ("linux", "linux")])
def test_listing_and_invalid_requests_never_launch_anything(monkeypatch, launch, system, platform):
    monkeypatch.setattr(permissions.sys, "platform", system)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    monkeypatch.setattr(permissions.os, "access", lambda *args: True)
    data = permissions.panels()
    assert data["platform"] == platform and data["note"] and data["items"]
    assert len({item["id"] for item in data["items"]}) == len(data["items"])
    assert all(set(item) == {"id", "title", "description"} for item in data["items"])
    assert "/usr/bin/" not in json.dumps(data)
    for key in (None, {}, [], False, 1, "ms-settings:privacy-webcam", "files;exit", "/usr/bin/open", "--help"):
        with pytest.raises(ValueError, match="available"):
            permissions.open_panel(key)
    assert not launch.mock_calls


def test_mac_opens_only_fixed_privacy_shortcuts(monkeypatch, launch):
    monkeypatch.setattr(permissions.sys, "platform", "darwin")
    for item in permissions.panels()["items"]:
        assert permissions.open_panel(item["id"]) == {"opened": True}
        command = launch.run.call_args.args[0]
        assert command[0] == "/usr/bin/open" and len(command) == 2
        assert command[1].startswith("x-apple.systempreferences:com.apple.preference.security?Privacy_")
        assert launch.run.call_args.kwargs["check"] and not launch.run.call_args.kwargs.get("shell")
    permissions.open_panel("disk")
    assert launch.run.call_args.args[0][1].endswith("?Privacy_AllFiles")
    launch.run.side_effect = subprocess.TimeoutExpired("private", 5)
    with pytest.raises(ValueError, match="manually") as error:
        permissions.open_panel("files")
    assert "private" not in str(error.value)


def test_windows_uses_only_settings_uris(monkeypatch, launch):
    monkeypatch.setattr(permissions.sys, "platform", "win32")
    for key, suffix in (("files", "broadfilesystemaccess"), ("camera", "webcam"), ("microphone", "microphone")):
        assert permissions.open_panel(key) == {"opened": True}
        launch.startfile.assert_called_with("ms-settings:privacy-" + suffix)
    with pytest.raises(ValueError):
        permissions.open_panel("automation")
    launch.startfile.side_effect = OSError("private")
    with pytest.raises(ValueError, match="manually") as error:
        permissions.open_panel("downloads")
    assert "private" not in str(error.value)


@pytest.mark.parametrize("desktop,command", [
    ("ubuntu:GNOME", ("/usr/bin/gnome-control-center", "applications")),
    ("KDE", ("/usr/bin/systemsettings",)),
    ("KDE", ("/usr/bin/systemsettings5",)),
])
def test_linux_opens_installed_desktop_settings(monkeypatch, launch, desktop, command):
    monkeypatch.setattr(permissions.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(permissions.os, "access", lambda path, mode: path == command[0])
    monkeypatch.setattr(permissions.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundled/qt")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/original")
    assert permissions.open_panel("apps") == {"opened": True}
    assert launch.popen.call_args.args == (command,)
    assert not launch.popen.call_args.kwargs.get("shell")
    assert launch.popen.call_args.kwargs["env"]["LD_LIBRARY_PATH"] == "/original"
    assert permissions.os.environ["LD_LIBRARY_PATH"] == "/bundled/qt"
    launch.popen.return_value.wait.return_value = 1
    with pytest.raises(ValueError, match="manually"):
        permissions.open_panel("apps")


def test_linux_does_not_wait_for_a_settings_window_to_close(monkeypatch, launch):
    monkeypatch.setattr(permissions.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setattr(permissions.os, "access", lambda *args: True)
    thread = Mock()
    monkeypatch.setattr(permissions.threading, "Thread", thread)
    wait = launch.popen.return_value.wait
    wait.side_effect = subprocess.TimeoutExpired("settings", 0.25)
    assert permissions.open_panel("privacy") == {"opened": True}
    assert launch.popen.call_args.args[0] == ("/usr/bin/gnome-control-center", "privacy")
    thread.assert_called_once_with(target=wait, daemon=True)
    thread.return_value.start.assert_called_once_with()


@pytest.mark.parametrize("system,desktop", [("linux", "KDE"), ("linux", "GNOME"), ("linux", "XFCE"), ("other", "")])
def test_manual_fallback_has_no_actions(monkeypatch, launch, system, desktop):
    monkeypatch.setattr(permissions.sys, "platform", system)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(permissions.os, "access", lambda *args: False)
    data = permissions.panels()
    assert data["items"] == [] and "settings" in data["note"]
    with pytest.raises(ValueError):
        permissions.open_panel("apps")
    assert not launch.mock_calls
