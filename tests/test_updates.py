import json
import ssl
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import updates


def release(tag="v1.0.0"):
    return dict(tag_name=tag, draft=False, prerelease=False, html_url=updates._SITE + "/releases/tag/" + tag)


@pytest.mark.parametrize("installed,tag,available", [
    ("1.0.0rc4", "v0.6.0", False),
    ("1.0.0rc4", "v1.0.0", True),
    ("1.0.0", "v1.0.0", False),
    ("1.9.12", "v1.10.0", True),
    ("1.10.0", "v1.9.12", False),
    ("1.10.0", "v1.10.1", True),
])
def test_stable_ordering(installed, tag, available):
    assert updates._compare(release(tag), installed) == {"latest": tag, "available": available}


@pytest.mark.parametrize("data", [
    {}, [], None, release("v1.0.0-rc.4"), release("v1.0.0/other"), release("v01.0.0"),
    release("v1.0.0\n"), release("v1.0.0+metadata"), dict(release(), tag_name=[]),
    dict(release(), draft=True), dict(release(), prerelease=True),
    dict(release(), html_url="https://example.org/"), dict(release(), draft=0),
])
def test_reject_untrusted_metadata(data):
    with pytest.raises(ValueError):
        updates._compare(data, "1.0.0rc4")


def test_check_contacts_only_github_and_never_opens_links(monkeypatch):
    client = Mock()
    connection = client.return_value
    response = connection.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps(release()).encode()
    monkeypatch.setattr(updates.http.client, "HTTPSConnection", client)
    monkeypatch.setattr(updates.webbrowser, "open", lambda *a, **kw: pytest.fail("unexpected open"))
    checks = updates.Updates()
    assert not client.called
    expected = updates._compare(release(), updates.__version__)
    for _ in range(2):
        assert checks.dispatch({"action": "check"}) == expected
    client.assert_called_once()
    assert client.call_args.args == ("api.github.com",)
    assert client.call_args.kwargs["timeout"] == 5
    assert client.call_args.kwargs["context"].verify_mode == ssl.CERT_REQUIRED
    connection.request.assert_called_once_with("GET", "/repos/" + updates._REPO + "/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "AI-Tweaker-update-check"})
    response.read.assert_called_once_with(updates._LIMIT + 1)
    connection.close.assert_called_once()


def test_check_handles_offline_redirect_bad_body_and_retry(monkeypatch):
    client = Mock()
    monkeypatch.setattr(updates.http.client, "HTTPSConnection", client)
    checks = updates.Updates()
    response = client.return_value.getresponse.return_value
    for status in (301, 404, 429, 500):
        response.status = status
        assert checks.dispatch({"action": "check"}) == {"unavailable": True}
    assert not response.read.called
    response.status = 200
    response.read.side_effect = [TimeoutError(), ssl.SSLError(), b'{}', b'bad', b' ' * updates._LIMIT + b'{}',
                                 json.dumps(release()).encode()]
    for _ in range(5):
        assert checks.dispatch({"action": "check"}) == {"unavailable": True}
    assert "latest" in checks.dispatch({"action": "check"})


def test_open_only_fixed_destinations(monkeypatch):
    browser = Mock(return_value=True)
    monkeypatch.setattr(updates.webbrowser, "open", browser)
    checks = updates.Updates()
    for bad in ({}, {"action": "open", "target": []}, {"action": "open", "target": "https://example.org"},
                {"action": "check", "url": "https://example.org"}, {"action": "open", "target": "support", "url": ""}):
        with pytest.raises(ValueError):
            checks.dispatch(bad)
    assert not browser.called
    for target, url in updates._DESTINATIONS.items():
        assert url.startswith("https://github.com/" + updates._REPO + "/")
        assert checks.dispatch({"action": "open", "target": target}) == {"opened": True}
        browser.assert_called_with(url, new=2)
    browser.side_effect = OSError
    assert checks.dispatch({"action": "open", "target": "support"}) == {"opened": False}


def desktop_release(tag="v1.2.0"):
    name = "ai-tweaker-macos-arm64.dmg"
    url = f"{updates._SITE}/releases/download/{tag}/{name}"
    package = dict(name=name, state="uploaded", browser_download_url=url, size=16371072, digest="sha256:" + "a" * 64)
    checksum = dict(name=name + ".sha256", state="uploaded", browser_download_url=url + ".sha256", size=94)
    return dict(release(tag), immutable=True, assets=[package, checksum])


def mock_desktop(monkeypatch, *releases):
    from ai_agent_cleaner import release_assets

    monkeypatch.setattr(release_assets, "_target", lambda: ("ai-tweaker-macos-arm64.dmg", "macOS · Apple silicon"))
    client = Mock()
    response = client.return_value.getresponse.return_value
    response.status = 200
    response.read.side_effect = [json.dumps(data).encode() for data in releases]
    monkeypatch.setattr(updates.http.client, "HTTPSConnection", client)
    browser = Mock(return_value=True)
    monkeypatch.setattr(updates.webbrowser, "open", browser)
    return client, browser


@pytest.mark.parametrize("installed,available", [("1.1.0", True), ("1.2.0rc1", True), ("1.2.0", False)])
def test_download_requires_a_check_and_only_opens_the_displayed_package(monkeypatch, installed, available):
    monkeypatch.setattr(updates, "__version__", installed)
    data = desktop_release()
    client, browser = mock_desktop(monkeypatch, data)
    checker = updates.Updates()
    request = dict(action="open", target="download", version="v1.2.0")
    assert checker.dispatch(request) == {"opened": False, "stale": True}
    assert not client.called and not browser.called
    result = checker.dispatch({"action": "check"})
    assert result == dict(latest="v1.2.0", available=available, package=dict(
        name="ai-tweaker-macos-arm64.dmg", platform="macOS · Apple silicon", size=16371072, sha256="a" * 64))
    assert not browser.called
    for bad in (dict(request, path="bad"), dict(request, url="https://example.com"),
                dict(request, version=None), dict(request, target="releases"), dict(request, target=[]),
                dict(action="open", target="download")):
        with pytest.raises(ValueError):
            checker.dispatch(bad)
    assert checker.dispatch(dict(request, version="v1.2.0/extra"))["stale"]
    assert not browser.called
    for target, asset in zip(("download", "checksum"), data["assets"]):
        assert checker.dispatch(dict(request, target=target)) == {"opened": True}
        browser.assert_called_with(asset["browser_download_url"], new=2)
    assert browser.call_count == 2 and client.call_count == 1
    browser.side_effect = OSError()
    assert checker.dispatch(request) == {"opened": False}


def test_newer_local_build_or_incomplete_release_has_no_download(monkeypatch):
    monkeypatch.setattr(updates, "__version__", "1.2.0")
    _, browser = mock_desktop(monkeypatch, desktop_release("v1.1.0"), dict(desktop_release("v1.3.0"), immutable=False),
                              dict(desktop_release(), tag_name="plugins-v0.4.0"))
    for tag in ("v1.1.0", "v1.3.0", "plugins-v0.4.0"):
        checker = updates.Updates()
        result = checker.dispatch({"action": "check"})
        assert "package" not in result
        if tag.startswith("plugins-"):
            assert result == {"unavailable": True}
        else:
            assert result["available"] == (tag == "v1.3.0")
        assert checker.dispatch(dict(action="open", target="download", version=tag))["stale"]
    assert not browser.called


def test_stale_download_cannot_switch_releases_or_survive_failed_refresh(monkeypatch):
    monkeypatch.setattr(updates, "__version__", "1.1.0")
    _, browser = mock_desktop(monkeypatch, desktop_release(), desktop_release("v1.2.1"), {})
    clock = Mock()
    monkeypatch.setattr(updates, "time", clock)
    checker = updates.Updates()
    check = {"action": "check"}
    request = dict(action="open", target="download", version="v1.2.0")
    clock.monotonic.return_value = 0
    assert checker.dispatch(check)["latest"] == "v1.2.0"
    clock.monotonic.return_value = 60
    assert checker.dispatch(check)["latest"] == "v1.2.1"
    assert checker.dispatch(request)["stale"]
    clock.monotonic.return_value = 120
    assert checker.dispatch(check)["unavailable"]
    assert checker.dispatch(dict(request, version="v1.2.1"))["stale"]
    assert not browser.called


def test_automatic_check_once_per_process_and_opt_out_survives_restart(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    latest = Mock(return_value=dict(latest="v1.2.0", available=True))
    monkeypatch.setattr(updates, "_latest", latest)
    clock = Mock()
    monkeypatch.setattr(updates, "time", clock)
    clock.monotonic.return_value = 0
    startup = dict(action="startup")
    settings = dict(action="settings")
    off = dict(action="configure", enabled=False)
    on = dict(action="configure", enabled=True)
    first = updates.Updates(home)
    assert first.dispatch(settings) == {"enabled": True}
    assert not latest.called
    assert first.dispatch(startup) == latest.return_value
    clock.monotonic.return_value = 120
    assert first.dispatch(startup) == latest.return_value
    latest.assert_called_once_with()
    assert first.dispatch(off) == {"enabled": False}
    second = updates.Updates(home)
    assert second.dispatch(settings) == {"enabled": False}
    assert second.dispatch(startup) == {}
    latest.assert_called_once_with()
    assert second.dispatch(dict(action="check")) == latest.return_value
    assert second.dispatch(on) == {"enabled": True}
    assert latest.call_count == 2
    assert updates.Updates(home).dispatch(startup) == latest.return_value
    assert latest.call_count == 3


def test_offline_startup_does_not_loop_and_manual_retry_still_works(tmp_path, monkeypatch):
    checker = updates.Updates(tmp_path.resolve())
    latest = Mock(side_effect=[TimeoutError(), dict(latest="v1.2.0", available=True)])
    monkeypatch.setattr(updates, "_latest", latest)
    for _ in range(2):
        assert checker.dispatch(dict(action="startup")) == {"unavailable": True}
    assert checker.dispatch(dict(action="check"))["available"]
    assert latest.call_count == 2


def test_slow_launch_check_does_not_block_disabling_future_checks(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, finish = Event(), Event()

    def slow_check():
        started.set()
        assert finish.wait(10)
        return {"available": False, "latest": "v1.2.0"}

    checker = updates.Updates(tmp_path.resolve())
    monkeypatch.setattr(updates, "_latest", slow_check)
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(checker.dispatch, {"action": "startup"})
        try:
            assert started.wait(5)
            saved = pool.submit(checker.dispatch, {"action": "configure", "enabled": False})
            assert saved.result(timeout=5) == {"enabled": False}
        finally:
            finish.set()
        assert running.result()["latest"] == "v1.2.0"
    assert updates.Updates(tmp_path.resolve()).dispatch({"action": "startup"}) == {}
