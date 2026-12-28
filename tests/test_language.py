import json
import os
import re
import stat
from html.parser import HTMLParser

import pytest

from ai_agent_cleaner import language
from ai_agent_cleaner.server import STATIC


class InterfaceText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.copy = set()
        self.options = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for key in ("aria-label", "placeholder", "title"):
            if key in values:
                self.copy.add(values[key])
        if tag == "option" and "value" in values:
            self.options.add(values["value"])

    def handle_data(self, data):
        if data.strip():
            self.copy.add(data.strip())


def test_complete_language_catalogs_and_placeholders():
    def unique(pairs):
        assert len(pairs) == len(dict(pairs))
        return dict(pairs)

    messages = {}
    for file in STATIC.glob("lang-*.json"):
        entries = json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=unique)
        assert not messages.keys() & entries.keys()
        messages.update(entries)
    assert json.loads(language.catalog(STATIC)) == {"languages": list(language.LANGUAGES), "messages": messages}
    for key, translations in messages.items():
        assert key.strip() == key and len(translations) == len(language.LANGUAGES)
        slots = sorted(re.findall(r"{\w+}", key))
        for value in translations:
            assert value.strip() and sorted(re.findall(r"{\w+}", value)) == slots, key

    interface = InterfaceText()
    interface.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    assert interface.options == set(language.CHOICES)
    unchanged = {"AI Tweaker", "__VERSION__", "·", "—", "errors.log", "activity.log", "security.log",
                 "English", "Русский", "简体中文", "Español", "Português (Brasil)", "Français", "Deutsch"}
    assert not interface.copy - unchanged - messages.keys()
    for file in STATIC.glob("*.js"):
        # Fixed calls only. Concatenated finding templates have their own named slots.
        for key in re.findall(r"\bt\('([^']+)'\s*[,)]", file.read_text(encoding="utf-8")):
            assert key in messages, (file.name, key)


def test_recovery_and_update_choices_are_translated():
    # Status messages, dialog choices and history actions are also passed via
    # variables and conditional expressions, outside the fixed t() calls above.
    labels = json.loads(language.catalog(STATIC))["messages"]
    source = (STATIC / "recovery.js").read_text(encoding="utf-8")
    choices = set(re.findall(r"'([A-Z][^'\n]*)'", source))
    assert {"Added", "Turn off history", "Local history is on.", "Restore"} <= choices
    assert not choices - labels.keys()


def test_system_default_no_files_and_private_preference(tmp_path):
    home = tmp_path.resolve()
    assert language.preference(home) == "system"
    assert not list(home.iterdir())
    for code in language.CHOICES[1:]:
        assert language.preference(home, code) == code
        assert language.preference(home) == code
    file = home / ".ai-tweaker/language"
    if os.name == "posix":
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
    file.write_text("invalid value")
    assert language.preference(home) == "system"
    with pytest.raises(ValueError):
        language.preference(home, "de")
    assert file.read_text() == "invalid value"


@pytest.mark.parametrize("kind", ["folder", "symlink", "hardlink"])
def test_language_does_not_follow_links_or_clobber_other_files(tmp_path, kind):
    home = tmp_path.resolve()
    folder = home / ".ai-tweaker"
    other = home / "other"
    other.mkdir(mode=0o700)
    target = other / "language"
    target.write_bytes(b"es")
    target.chmod(0o600)
    try:
        if kind == "folder":
            folder.symlink_to(other, target_is_directory=True)
        else:
            folder.mkdir(mode=0o700)
            if kind == "symlink":
                (folder / "language").symlink_to(target)
            else:
                os.link(target, folder / "language")
    except OSError as exc:
        pytest.skip(str(exc))
    assert language.preference(home) == "system"
    with pytest.raises(ValueError):
        language.preference(home, "pt")
    assert target.read_bytes() == b"es"
