"""Local preference for checking stable releases at launch."""

from pathlib import Path

from . import private_store

_FILE = "updates.json"


def preference(home: Path, enabled=None) -> bool:
    """Check by default on a fresh install. Fail closed on unreadable preferences."""
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("Invalid update preference.")
    try:
        current = private_store.load(home, _FILE)
        if current is None:
            # A null value in an existing document is corrupt, not a fresh install.
            try:
                (home / ".ai-tweaker" / _FILE).lstat()
            except FileNotFoundError:
                if enabled is None:
                    return True
            else:
                raise ValueError("Invalid update preference.")
        elif type(current) is not bool:
            raise ValueError("Invalid update preference.")
        if enabled is None:
            return current is True
        if enabled is not current:
            private_store.save(home, _FILE, enabled, current)
        return enabled
    except (OSError, ValueError, RecursionError):
        if enabled is None:
            return False
        raise ValueError("Could not save the update preference.") from None
