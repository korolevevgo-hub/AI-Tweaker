import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from .models import Finding
from .scanner import has_link, is_cleanup_path, path_snapshot


class UnsafePathError(ValueError):
    pass


class CleanupError(Exception):
    """A failed operation may have already moved earlier entries."""

    def __init__(self, failed: Path, moved: List[Path], trash: Optional[Path], cause: Exception):
        self.failed = failed
        self.moved = moved
        self.trash = trash
        super().__init__(f"Could not move {failed} to the Trash: {cause}")


def validate_target(path: Path, home: Path) -> None:
    if not path.is_absolute() or ".." in path.parts or home not in path.parents or path.parent == home:
        raise UnsafePathError(f"Refusing a broad or external target: {path}")
    trash = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "Trash"
    if path.is_relative_to(trash) or any(
        part.casefold() in {".trash", ".trashes", "$recycle.bin"} for part in path.relative_to(home).parts
    ):
        raise UnsafePathError(f"Target is already in the Trash: {path}")
    if has_link(path, home):
        raise UnsafePathError(f"Refusing a link or inaccessible path: {path}")


def _validate_finding(finding: Finding, home: Path) -> None:
    validate_target(finding.path, home)
    if not finding.cleanable or not finding.size_complete or not is_cleanup_path(finding, home):
        raise UnsafePathError(f"Protected item: {finding.path}")
    if not finding.snapshot or path_snapshot(finding.path) != finding.snapshot:
        raise UnsafePathError(f"Item changed since scanning. Scan again: {finding.path}")


def _mac_trash_folder(home: Path) -> Path:
    base = home / ".Trash" / "AI-Agent-Cleaner"
    if has_link(base, home):
        raise UnsafePathError("Refusing to follow a link to the Trash.")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=base))


def trash_destination(path: Path, trash_root: Path) -> Path:
    destination = trash_root / path.relative_to(path.anchor)
    if has_link(destination, trash_root) or os.path.lexists(destination):
        raise UnsafePathError(f"Unsafe or occupied Trash destination: {destination}")
    return destination


def _windows_trash(path: Path) -> None:
    import pythoncom
    import winerror
    from send2trash.win.IFileOperationProgressSink import FileOperationProgressSink
    from win32com.server.exception import COMException
    from win32com.shell import shell, shellcon

    # Send2Trash's legacy fallback can delete permanently. Request recycling
    # explicitly and veto any non-recycling retry at the COM boundary.
    class RecycleOnly(FileOperationProgressSink):
        recycled = False

        def PreDeleteItem(self, flags, item):
            if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:
                raise COMException(desc="Recycle Bin unavailable", scode=winerror.E_ABORT)
            return 0

        def PostDeleteItem(self, flags, item, result, newly_created):
            # The Shell supplies a new IShellItem for an actual Recycle Bin entry.
            self.recycled = result >= 0 and newly_created is not None

    pythoncom.CoInitialize()
    try:
        operation = pythoncom.CoCreateInstance(
            shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL, shell.IID_IFileOperation
        )
        recycle_on_delete = 0x00080000  # FOFX_RECYCLEONDELETE (Windows 8+)
        operation.SetOperationFlags(
            recycle_on_delete | shellcon.FOFX_EARLYFAILURE | shellcon.FOF_NOERRORUI
            | shellcon.FOF_SILENT | shellcon.FOF_WANTNUKEWARNING
        )
        progress = RecycleOnly()
        sink = pythoncom.WrapObject(progress, shell.IID_IFileOperationProgressSink)
        item = shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem)
        operation.DeleteItem(item, sink)
        if operation.PerformOperations() or operation.GetAnyOperationsAborted() or not progress.recycled:
            raise OSError("Windows did not confirm the Recycle Bin operation.")
    finally:
        pythoncom.CoUninitialize()


def _system_trash(path: Path) -> None:
    try:
        if sys.platform == "win32":
            _windows_trash(path)
        elif sys.platform == "linux":
            from send2trash import send2trash

            send2trash(str(path))
        else:
            raise OSError("This operating system has no supported Trash backend.")
    except ImportError as exc:
        raise OSError("System Trash support is missing. Install the application dependencies.") from exc
    if os.path.lexists(path):
        raise OSError("The system did not move this item. Scan again.")


def move_to_trash(
    findings: Iterable[Finding], home: Path, trash_root: Optional[Path] = None
) -> Tuple[Optional[Path], List[Path]]:
    items = list(findings)
    if not items:
        return trash_root, []

    # Reject the entire request before the first move on stale, duplicate or
    # overlapping selections, regardless of agent or order in the request.
    paths = {item.path for item in items}
    if len(paths) != len(items) or any(paths.intersection(path.parents) for path in paths):
        raise UnsafePathError("Duplicate or overlapping items. Scan again.")
    for item in items:
        _validate_finding(item, home)
        if trash_root is not None:
            trash_destination(item.path, trash_root)

    if trash_root is None and sys.platform == "darwin":
        trash_root = _mac_trash_folder(home)

    moved = []
    for item in items:
        try:
            _validate_finding(item, home)
            if trash_root is None:
                _system_trash(item.path)
            else:
                # A cross-volume copy followed by deletion could leave a partial
                # backup. Only allow a same-volume rename to our private folder.
                destination = trash_destination(item.path, trash_root)
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                item.path.rename(destination)
        except Exception as exc:
            raise CleanupError(item.path, moved, trash_root, exc) from exc
        moved.append(item.path)
    return trash_root, moved
