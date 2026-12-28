"""Build, launch-test, and package the desktop client on its target OS."""

import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "desktop"
DIST = ROOT / "dist" / "desktop"
ICONS = ROOT / "assets" / "desktop"
TITLE = "AI Tweaker"
NAME = "ai-tweaker"
MACHINE = platform.machine().lower()
ARCH = {"amd64": "x86_64", "aarch64": "arm64"}.get(MACHINE, MACHINE)


def run(*command, **kwargs):
    kwargs.setdefault("cwd", ROOT)
    subprocess.run(command, check=True, **kwargs)


def build():
    package = ROOT / "src" / "ai_agent_cleaner"
    run(sys.executable, ROOT / "scripts" / "configure-metrics.py")
    options = [
        "--clean", "--noconfirm", "--windowed", "--noupx",
        "--specpath", BUILD, "--workpath", BUILD, "--distpath", DIST,
        "--paths", ROOT / "src",
        "--add-data", f"{package / 'agents.json'}:ai_agent_cleaner",
        "--add-data", f"{package / 'static'}:ai_agent_cleaner/static",
        "--add-data", f"{ROOT / 'build' / 'public-metrics.json'}:ai_agent_cleaner",
    ]
    if sys.platform == "darwin":
        options.extend([
            "--name", TITLE, "--onedir", "--icon", ICONS / "icon.icns",
            "--osx-bundle-identifier", "io.github.korolevevgo-hub.ai-tweaker",
        ])
    elif sys.platform == "win32":
        options.extend([
            "--name", f"{NAME}-windows-{ARCH}", "--onefile", "--icon", ICONS / "icon.ico",
            "--hidden-import", "win32com.shell.shell",
            "--hidden-import", "win32com.server.policy",
        ])
    elif sys.platform == "linux":
        options.extend([
            "--name", NAME, "--onedir", "--add-data", f"{ICONS / 'icon.png'}:.",
            "--hidden-import", "PySide6.QtWebEngineWidgets",
            "--hidden-import", "PySide6.QtWebChannel",
        ])
    else:
        raise SystemExit(f"Unsupported platform: {sys.platform}")
    environment = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(BUILD / "cache"))
    run(sys.executable, "-m", "PyInstaller", *options, ROOT / "packaging" / "desktop.py", env=environment)


def check(executable):
    # Bound native webview startup as well as the renderer's DOM check.
    try:
        run(executable, "--smoke-test", cwd=executable.parent, timeout=90)
    except subprocess.CalledProcessError as error:
        # Windows GUI executables have no console. Decode a fixed stage or
        # event category without copying any test log to the build host.
        sys.path.insert(0, str(ROOT / "packaging"))
        from smoke_result import Check
        try:
            label = Check(error.returncode).name
        except ValueError:
            label = "PROCESS_EXIT"
        raise SystemExit(f"Desktop launch test failed ({label}, code {error.returncode}).") from None
    print(f"Desktop launch test passed: {executable}", flush=True)


def disk_image(folder, destination):
    # macOS may still be releasing an image device on shared build hosts.
    # Use a fresh output each time. Never retry launch or verification failures.
    for attempt, delay in enumerate((0, 2, 5, 10)):
        if delay:
            time.sleep(delay)
        image = folder.parent / f"attempt-{attempt}.dmg"
        try:
            run("hdiutil", "create", "-volname", TITLE, "-srcfolder", folder,
                "-format", "UDZO", image, stderr=subprocess.PIPE, timeout=180,
                env=dict(os.environ, LC_ALL="C"))
        except subprocess.CalledProcessError as exc:
            if b"Resource busy" not in (exc.stderr or b"") or attempt == 3:
                sys.stderr.buffer.write(exc.stderr or b"")
                raise
            print("Disk image device busy. Retrying creation.", flush=True)
            continue
        run("hdiutil", "verify", image, timeout=120)
        image.replace(destination)
        return


def check_dmg(image, install):
    # Copy like a user installing the app. Detach before launch so the
    # installed bundle cannot accidentally rely on files on the volume.
    mount = install / "volume"
    mount.mkdir()
    app = install / f"{TITLE}.app"
    run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image, timeout=120)
    try:
        run("ditto", mount / app.name, app, timeout=120)
    finally:
        run("hdiutil", "detach", mount, timeout=90)
    run("codesign", "--verify", "--deep", "--strict", app)
    check(app / "Contents" / "MacOS" / TITLE)


def macos():
    app = DIST / f"{TITLE}.app"
    info = app / "Contents" / "Info.plist"
    properties = plistlib.loads(info.read_bytes())
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    # The desktop UI and package retain the PEP 440 pre-release label.
    # macOS expects a numeric short version and uses fc for release candidates.
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:rc([1-9]\d?))?", version)
    if not match:
        raise ValueError("Expected a numeric version or a release candidate.")
    number, candidate = match.groups()
    properties.update(
        CFBundleShortVersionString=number,
        CFBundleVersion=number + ("fc" + candidate if candidate else ""),
        CFBundleLocalizations=["en", "ru", "zh-Hans", "es", "pt-BR", "fr", "de"],
        NSDesktopFolderUsageDescription="Check the project folders you choose on your Desktop.",
        NSDocumentsFolderUsageDescription="Check the project folders you choose in Documents.",
        NSAppTransportSecurity={"NSAllowsLocalNetworking": True},
    )
    info.write_bytes(plistlib.dumps(properties))
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)

    dmg = DIST / f"{NAME}-macos-{ARCH}.dmg"
    with tempfile.TemporaryDirectory(dir=BUILD) as temporary:
        folder = Path(temporary) / "image"
        folder.mkdir()
        run("ditto", app, folder / app.name)
        (folder / "Applications").symlink_to("/Applications", target_is_directory=True)
        disk_image(folder, dmg)
    with tempfile.TemporaryDirectory(prefix="Test Install ", dir=BUILD) as temporary:
        check_dmg(dmg, Path(temporary))
    return dmg


def linux():
    application = DIST / NAME
    archive = DIST / f"{NAME}-linux-{ARCH}.tar.gz"
    with tempfile.TemporaryDirectory(dir=BUILD) as temporary:
        output = Path(temporary) / archive.name
        with tarfile.open(output, "w:gz", compresslevel=6) as package:
            package.add(application, arcname=NAME)
        output.replace(archive)
    with tempfile.TemporaryDirectory(prefix="Test Install ", dir=BUILD) as temporary:
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(temporary, filter="data")
        check(Path(temporary) / NAME / NAME)
    return archive


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)
    build()
    if sys.platform == "darwin":
        artifact = macos()
    elif sys.platform == "linux":
        artifact = linux()
    else:
        artifact = DIST / f"{NAME}-windows-{ARCH}.exe"
        with tempfile.TemporaryDirectory(prefix="Test Install ", dir=BUILD) as temporary:
            check(Path(shutil.copy2(artifact, temporary)))
    print(f"Built: {artifact}")


if __name__ == "__main__":
    main()
