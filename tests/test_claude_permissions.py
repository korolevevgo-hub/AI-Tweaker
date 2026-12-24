import codecs
import json

import pytest

from ai_agent_cleaner.claude_permissions import controls, restrict


@pytest.mark.parametrize(("key", "rule"), [
    ("bash", "Bash"), ("powershell", "PowerShell"), ("edit", "Edit"),
    ("web_fetch", "WebFetch"), ("web_search", "WebSearch"), ("mcp", "mcp__*"),
])
def test_add_only_the_reviewed_restriction(key, rule):
    original = b'{"permissions":{"allow":["Bash"], "ask":["Edit"]},"env":{"KEY":"private"}}'
    assert all(not c["blocked"] and c["editable"] for c in controls(original))
    result = restrict(original, key)
    expected = json.loads(original)
    expected["permissions"]["deny"] = [rule]
    assert json.loads(result) == expected
    states = controls(result)
    assert [c["id"] for c in states if c["blocked"]] == [key]
    assert [c["id"] for c in states if not c["editable"]] == [key]
    assert next(c["change"] for c in states if c["id"] == key) == "permissions.deny + " + json.dumps(rule)
    assert "private" not in repr(states)
    with pytest.raises(ValueError):
        restrict(result, key)


def test_preserve_existing_denials_format_and_unrelated_data():
    original = codecs.BOM_UTF8 + (
        b'{\r\n "other":{"permissions":{"deny":["Bash"]}}, "num":0.12345678901234567890123,\r\n'
        b' "permissi\\u006fns" : {"ask":["Bash"], "den\\u0079": [\r\n'
        b'   "Read(~/private/**)",\r\n   "Bash(echo \\"test\\")",\r\n   "Web\\u0053earch"\r\n'
        b' ]}, "private": "do not reformat"\r\n}\r\n'
    )
    assert [c["id"] for c in controls(original) if c["blocked"]] == ["web_search"]
    result = restrict(original, "bash")
    assert result == original.replace(b'"Web\\u0053earch"', b'"Web\\u0053earch",\r\n   "Bash"')
    assert "private" not in repr(controls(result))


@pytest.mark.parametrize("data", [b'{}', b'{"permissions":{}}', b'{"permissions":{"deny":[ ]}}'])
def test_create_missing_sections_or_fill_empty_list(data):
    first = restrict(data, "mcp")
    assert json.loads(restrict(first, "edit")) == {"permissions": {"deny": ["mcp__*", "Edit"]}}


@pytest.mark.parametrize(("key", "tool"), [("bash", "Bash"), ("powershell", "PowerShell")])
def test_broad_and_narrow_rules(key, tool):
    rules = [f"{tool}(*)", "WebFetch(domain:private)", "mcp__private__*"]
    data = json.dumps({"permissions": {"deny": rules}}).encode()
    assert [c["id"] for c in controls(data) if c["blocked"]] == [key]
    assert all(c["blocked"] for c in controls(b'{"permissions":{"deny":["*"]}}'))
    with pytest.raises(ValueError):
        restrict(data, key)


@pytest.mark.parametrize("data", [
    b"private", b'{"private": NaN}', b'{"permissions":{},"permissions":{"deny":["Bash"]}}',
    b'{"permissions":{"deny":[],"den\\u0079":[]}}', b'{"permissions":null}', b'{"permissions":[]}',
    b'{"permissions":{"deny":"Bash"}}', b'{"permissions":{"ask":["private",false]}}',
    b'{"permissions":{"allow":null}}', b'{"permissions":{"deny":[" "]}}', b'[]', b'\xffprivate',
])
def test_invalid_config_never_exposes_file_contents(data):
    for fn, args in [(controls, (data,)), (restrict, (data, "bash"))]:
        with pytest.raises(ValueError) as error:
            fn(*args)
        assert "private" not in str(error.value)


@pytest.mark.parametrize("key", [None, [], {}, "Bash", "Read(/**)", "private"])
def test_arbitrary_rules_are_not_accepted(key):
    with pytest.raises(ValueError) as error:
        restrict(b"{}", key)
    assert "private" not in str(error.value)
