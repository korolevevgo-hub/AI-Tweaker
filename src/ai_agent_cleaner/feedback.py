"""Export an already previewed report to a new file selected by the user."""

import os
from pathlib import Path

from .scanner import has_link, windows_reserved


def save_report(payload, choose_file, home):
    """The renderer never supplies a path or receives the user's chosen path."""
    report = payload.get("markdown")
    if (choose_file is None or payload.keys() != {"markdown"} or not isinstance(report, str)
            or not report.startswith(("# AI Tweaker · Bug report\n", "# AI Tweaker · Feature request\n"))
            or "\0" in report or len(report.encode("utf-8")) > 65536):
        raise ValueError("Invalid report or unavailable save dialog.")

    selected = choose_file()
    if not selected:
        return {"saved": False}
    path = Path(selected)
    if (not path.is_absolute() or path.suffix.lower() != ".md" or ".." in path.parts
            or path.drive.startswith("\\") or ":" in path.name or has_link(path, Path(path.anchor))
            or (os.name == "nt" and (windows_reserved(str(path)) or not path.is_relative_to(home)))):
        raise ValueError("Choose a new Markdown file in a private folder.")

    # Never overwrite existing files, including hard links. On Windows rely on the
    # selected user profile folder's ACL. On POSIX pin the checked directory.
    directory = None
    try:
        if os.name == "posix":
            parent = path.parent.lstat()
            if parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
                raise ValueError("Choose a private folder you own.")
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            if not os.path.samestat(parent, os.fstat(directory)):
                raise ValueError("The destination changed. Select it again.")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(path.name if directory is not None else path, flags, 0o600, dir_fd=directory)
        with os.fdopen(fd, "wb") as stream:
            stream.write(report.encode("utf-8"))
    except FileExistsError:
        raise ValueError("That file already exists. Choose a new name.") from None
    except OSError:
        # Do not expose a path from the OS error in the local API response.
        raise ValueError("Could not save the report. Choose another private folder.") from None
    finally:
        if directory is not None:
            os.close(directory)
    return {"saved": True}
