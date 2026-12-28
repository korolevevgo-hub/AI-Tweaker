"""Exercise persistent state across a real process boundary and a release change."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import language, updates, usage
from ai_agent_cleaner.permissions import Permissions
from ai_agent_cleaner.profiles import Profiles
from ai_agent_cleaner.recovery import Recovery
from ai_agent_cleaner.workspace import Conflict, Workspace


SOURCE = ".codex/config.toml"
ORIGINAL = b'# keep formatting\r\n[mcp_servers.docs]\r\ncommand = "example"\r\nenabled = true\r\n'
RATE = dict(agent="Codex", model="sample", input=3, cached=1, write=4, output=8)


def _first_session(home):
    if (home / SOURCE).read_bytes() != ORIGINAL:
        raise ValueError("Expected the synthetic test configuration.")
    language.preference(home, "ru")
    usage.save_rate(home, RATE, {("Codex", "sample")})
    workspace = Workspace(home)
    workspace.inspect("personal")
    profiles = Profiles(home, workspace)
    profiles.dispatch(dict(action="save", context=profiles.dispatch({})["context"], name="Работа"))
    history = Recovery(home, workspace, Permissions(home))
    history.dispatch(dict(action="configure", enabled=True))
    item, = workspace.inspect("personal")["items"]
    workspace.apply(item["id"])
    entry, = history.dispatch(dict(action="list"))["entries"]
    assert entry["key"]
    return entry["key"]


def test_settings_survive_process_exit_but_restore_requires_a_fresh_review(tmp_path):
    home = tmp_path.resolve() / "Test Home"
    path = home / SOURCE
    path.parent.mkdir(parents=True)
    path.write_bytes(ORIGINAL)
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
               PYTHONPATH=str(Path(language.__file__).resolve().parents[1]))
    previous = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), str(home)],
                              env=env, cwd=home, check=True, stdout=subprocess.PIPE, text=True, timeout=30)
    changed = path.read_bytes()
    assert b"enabled = false" in changed

    workspace = Workspace(home)
    workspace.inspect("personal")
    history = Recovery(home, workspace, Permissions(home))
    with pytest.raises(Conflict):
        history.dispatch(dict(action="restore", key=previous.stdout.strip()))
    assert path.read_bytes() == changed
    entry, = history.dispatch(dict(action="list"))["entries"]
    assert history.dispatch(dict(action="restore", key=entry["key"]))["changed"]
    assert path.read_bytes() == ORIGINAL
    assert language.preference(home) == "ru"
    assert usage._load(home)[0][("Codex", "sample")] == RATE
    profiles = Profiles(home, workspace)
    state = profiles.dispatch({})
    profile, = state["profiles"]
    assert profile["name"] == "Работа"
    review = profiles.dispatch(dict(action="review", context=state["context"], id=profile["id"]))
    assert review["review"]["same"] == 1


def test_rc5_detects_stable_after_cached_previous_release_expires(monkeypatch):
    client = Mock()
    response = client.return_value.getresponse.return_value
    response.status = 200
    response.read.side_effect = [
        json.dumps(dict(tag_name=tag, draft=False, prerelease=False,
                        html_url=updates._SITE + "/releases/tag/" + tag)).encode()
        for tag in ("v0.6.0", "v1.0.0", "v1.0.0")
    ]
    monkeypatch.setattr(updates.http.client, "HTTPSConnection", client)
    clock = Mock()
    monkeypatch.setattr(updates, "time", clock)
    monkeypatch.setattr(updates, "__version__", "1.0.0rc5")
    checker = updates.Updates()
    clock.monotonic.return_value = 100
    request = {"action": "check"}
    assert checker.dispatch(request) == {"latest": "v0.6.0", "available": False}
    clock.monotonic.return_value = 159
    assert checker.dispatch(request)["latest"] == "v0.6.0"
    clock.monotonic.return_value = 160
    assert checker.dispatch(request) == {"latest": "v1.0.0", "available": True}
    monkeypatch.setattr(updates, "__version__", "1.0.0")
    assert updates.Updates().dispatch(request) == {"latest": "v1.0.0", "available": False}


if __name__ == "__main__":
    print(_first_session(Path(sys.argv[1])))
