"""Open fixed OS settings panels. The OS owns permission state and changes."""

import os
import subprocess
import sys
import threading


# Only panel IDs reach the client. Never turn request data into a URI or command.
_MAC = {
    "files": ("Files & Folders", "Review access to protected folders and volumes.", "Privacy_FilesAndFolders"),
    "disk": ("Full Disk Access", "Review broad access to private files and other apps’ data.", "Privacy_AllFiles"),
    "automation": ("Automation", "Choose which other apps an application can control.", "Privacy_Automation"),
    "accessibility": ("Accessibility", "Review apps that can control your Mac.", "Privacy_Accessibility"),
    "screen": ("Screen & System Audio Recording", "Review screen and audio capture.", "Privacy_ScreenCapture"),
    "camera": ("Camera", "Review access to your camera.", "Privacy_Camera"),
    "microphone": ("Microphone", "Review access to your microphone.", "Privacy_Microphone"),
}
_WINDOWS = {
    "files": ("File system", "Review broad file access for supported apps.", "broadfilesystemaccess"),
    "documents": ("Documents", "Review access to the Documents library.", "documents"),
    "downloads": ("Downloads", "Review access to the Downloads folder.", "downloadsfolder"),
    "screen": ("Screenshots and apps", "Review screen capture where supported.", "graphicscaptureprogrammatic"),
    "camera": ("Camera", "Review camera access for apps and desktop apps.", "webcam"),
    "microphone": ("Microphone", "Review microphone access for apps and desktop apps.", "microphone"),
}


def _panels():
    if sys.platform == "darwin":
        return "macos", (
            "Select the app in System Settings → Privacy & Security. For a CLI, check its terminal or editor. "
            "If a shortcut opens the main pane, select the category there."
        ), _MAC
    if sys.platform == "win32":
        return "windows", (
            "Review Privacy & security in Settings. Desktop apps and CLI tools may share a single switch "
            "or have no separate control. Check which apps will be affected before making a change."
        ), _WINDOWS
    if sys.platform.startswith("linux"):
        desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":"))
        note = ("Available controls depend on how the app was installed. Native apps and CLI tools "
                "may have no per-app switches. ")
        if "GNOME" in desktops and os.access("/usr/bin/gnome-control-center", os.X_OK):
            return "linux", note + "Choose the app in GNOME Settings.", {
                "apps": ("Apps", "Review available permissions for an app.",
                         ("/usr/bin/gnome-control-center", "applications")),
                "privacy": ("Privacy & Security", "Check device access, including camera and microphone.",
                            ("/usr/bin/gnome-control-center", "privacy")),
            }
        if "KDE" in desktops:
            for path in ("/usr/bin/systemsettings", "/usr/bin/systemsettings5"):
                if os.access(path, os.X_OK):
                    return "linux", note + "Choose the app in KDE System Settings.", {
                        "apps": ("System Settings", "Search for App Permissions or Flatpak Permissions, if installed.",
                                 (path,)),
                    }
        return "linux", note + "Open your desktop settings and look for Apps or Privacy.", {}
    return "other", "Open your system settings to review app permissions manually.", {}


def panels():
    platform, note, options = _panels()
    return dict(platform=platform, note=note, items=[
        dict(id=key, title=title, description=description)
        for key, (title, description, _) in options.items()
    ])


def open_panel(key):
    platform, _, options = _panels()
    if not isinstance(key, str) or key not in options:
        raise ValueError("Choose an available system settings panel.")
    target = options[key][2]
    try:
        if platform == "windows":
            os.startfile("ms-settings:privacy-" + target)
        elif platform == "macos":
            subprocess.run(
                ["/usr/bin/open", "x-apple.systempreferences:com.apple.preference.security?" + target],
                check=True, timeout=5, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            # Keep bundled Qt libraries out of the system control center.
            env = os.environ.copy()
            if getattr(sys, "frozen", False):
                env.pop("LD_LIBRARY_PATH", None)
                if env.get("LD_LIBRARY_PATH_ORIG"):
                    env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
            process = subprocess.Popen(target, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
            try:
                if process.wait(timeout=0.25):
                    raise OSError
            except subprocess.TimeoutExpired:
                # Reap the GUI process when it closes without holding the API lock.
                threading.Thread(target=process.wait, daemon=True).start()
    except (OSError, subprocess.SubprocessError, NotImplementedError):
        raise ValueError("Could not open system settings. Open the panel manually.") from None
    return {"opened": True}
