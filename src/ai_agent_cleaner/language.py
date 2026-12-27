"""Small per-user UI preference independent of the webview port and analytics."""

import json
import os
import secrets
from pathlib import Path

from .local_logs import _check, _create_folder, _open_directory

# Each translation row follows this order. The English message itself is the key.
LANGUAGES = ("ru", "zh", "es", "pt", "fr", "de")
CHOICES = ("system", "en", *LANGUAGES)
_FILENAME = "language"


def catalog(static: Path) -> bytes:
    messages = {}
    for source in sorted(static.glob("lang-*.json")):
        messages.update(json.loads(source.read_text(encoding="utf-8")))
    return json.dumps({"languages": LANGUAGES, "messages": messages}, separators=(",", ":")).encode()


def _read(folder, directory):
    name = folder / _FILENAME if directory is None else _FILENAME
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return "system"
    _check(info)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(name, flags, dir_fd=directory)
    try:
        if not os.path.samestat(info, os.fstat(fd)):
            raise ValueError("Language file changed.")
        value = os.read(fd, 16).decode("ascii").strip()
        if info.st_size > 16 or value not in CHOICES:
            raise ValueError("Invalid language file.")
        return value
    finally:
        os.close(fd)


def preference(home: Path, choice=None) -> str:
    """Read without creating storage. Only an explicit selection writes a file."""
    if choice is not None and choice not in CHOICES:
        raise ValueError("Unsupported language.")
    folder = home / ".ai-tweaker"
    try:
        if choice is not None:
            _create_folder(folder)
        with _open_directory(folder, folder.lstat()) as directory:
            current = _read(folder, directory)
            if choice is None or choice == current:
                return current
            target = folder / _FILENAME if directory is None else _FILENAME
            temporary = str(target) + "." + secrets.token_hex(8)
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(choice.encode("ascii"))
                os.replace(temporary, target, src_dir_fd=directory, dst_dir_fd=directory)
            except OSError:
                os.unlink(temporary, dir_fd=directory)
                raise
            return choice
    except (OSError, ValueError):
        if choice is None:
            return "system"
        raise ValueError("Could not save the language preference.") from None
