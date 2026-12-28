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
