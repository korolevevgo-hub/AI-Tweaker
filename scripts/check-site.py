"""Validate the offline Pages bundle and optionally check its published release."""

import argparse
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


SITE = Path(__file__).resolve().parents[1] / "site"
REPO = "korolevevgo-hub/AI-Tweaker"
PROJECT = f"https://github.com/{REPO}"
RELEASES = f"{PROJECT}/releases"
PLUGIN_VERSION = "0.4.0"
PLUGIN_TAG = f"plugins-v{PLUGIN_VERSION}"
PLUGIN_GUIDE = f"{PROJECT}/blob/main/extensions/INSTALL.md"
NATIVE_INSTALLERS = {"install.sh", "install.ps1"}
PAGES = "https://korolevevgo-hub.github.io/AI-Tweaker"
PLUGIN_LAUNCHERS = {
    "shell": f"curl -fsSL {PAGES}/install.sh | sh -s --",
    "windows": f"& ([scriptblock]::Create((irm {PAGES}/install.ps1)))",
    "npx": f"npx {RELEASES}/download/{PLUGIN_TAG}/ai-tweaker-setup.tgz",
}
PLUGIN_ASSETS = {"ai-tweaker-setup.tgz", "SHA256SUMS"} | {
    f"ai-tweaker-plugins-{PLUGIN_VERSION}-{platform}.tar.gz"
    for platform in ("darwin-arm64", "darwin-x86_64", "linux-x86_64", "win32-amd64")
}
PLUGIN_TARGETS = {
    "codex": "codex", "claude": "claude-code", "droid": "claude-code", "cursor": "cursor",
    "gemini": "gemini-cli", "kimi": "kimi-code", "qwen": "qwen-code", "gigacode": "gigacode",
    "report": "offline-report", "antigravity": "google-antigravity",
    **dict.fromkeys(("mcp", "kilo", "opencode", "zed"), "other-mcp-clients"),
    **dict.fromkeys(("command-code", "devin", "copilot", "kiro", "vibe",
                     "openhands", "vscode"), "agent-plugins"),
}
PLUGIN_COMMANDS = {
    "plugin-command": f"{PLUGIN_LAUNCHERS['shell']} codex",
    "report-command": f"{PLUGIN_LAUNCHERS['shell']} report --html ai-tweaker.html",
}
TAP_GUIDE = "https://github.com/korolevevgo-hub/homebrew-tap#readme"
PROJECT_LINKS = {PROJECT, PLUGIN_GUIDE, TAP_GUIDE, f"{RELEASES}/tag/{PLUGIN_TAG}"} | {
    f"{PROJECT}/blob/main/site/{name}" for name in NATIVE_INSTALLERS
}
STABLE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
CANDIDATE = re.compile(STABLE.pattern + r"-rc\.[1-9][0-9]*")
DESKTOP = {
    "ai-tweaker-macos-arm64.dmg", "ai-tweaker-macos-x86_64.dmg",
    "ai-tweaker-windows-x86_64.exe", "ai-tweaker-linux-x86_64.tar.gz",
}


class Website(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.sections = []
        self.release_links = []
        self.in_picker = False
        self.plugin_targets = set()
        self.launchers = {}
        self.commands = {}
        self.in_command = None
        self.version = ""
        self.in_version = False
        self.badge = ""
        self.in_badge = False
        self.stable_version = None
        self.stable_text = ""
        self.in_stable = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if len(values) != len(attrs):
            raise ValueError(f"Duplicate attribute on <{tag}>")
        if "id" in values:
            key = values["id"]
            if key in self.ids:
                raise ValueError(f"Duplicate element id: {key}")
            self.ids.add(key)
            if key == "release-version" and tag == "span":
                self.in_version = True
            if key == "version" and tag == "p":
                self.in_badge = True
        if tag == "select":
            self.in_picker = values.get("id") == "plugin-client"
        if tag == "option" and self.in_picker and "disabled" not in values:
            target = values.get("data-target")
            if target not in PLUGIN_TARGETS or PLUGIN_TARGETS[target] != values.get("data-guide"):
                raise ValueError(f"Unknown plugin command or incorrect guide for {target}.")
            self.plugin_targets.add(target)
        if "data-method" in values or "data-launcher" in values:
            method = values.get("data-method")
            if tag != "button" or method not in PLUGIN_LAUNCHERS or method in self.launchers:
                raise ValueError(f"Unknown or duplicate installation method: {method}")
            self.launchers[method] = values.get("data-launcher")
        if tag == "code" and values.get("id") in PLUGIN_COMMANDS:
            self.in_command = values["id"]
            self.commands[self.in_command] = ""
        if values.get("id") == "plugin-guide" and (tag != "a" or values.get("href") != PLUGIN_GUIDE):
            raise ValueError("The client picker needs a fallback link to the full setup guide.")
        if tag == "section":
            self.sections.append(values.get("data-click-section"))
        if "src" in values:
            self.links.append(values["src"])
        if "data-stable-version" in values:
            stable = values["data-stable-version"]
            if (tag != "a" or self.stable_version is not None or not STABLE.fullmatch(stable or "")
                    or values.get("id") != "stable-release" or values.get("data-click") != "content"
                    or values.get("href") != f"{RELEASES}/tag/{stable}"
                    or values.get("referrerpolicy") != "no-referrer"
                    or "download" in values or "data-asset" in values):
                raise ValueError("Invalid stable release link.")
            self.stable_version = stable
            self.in_stable = True
        elif ("data-asset" in values or "download" in values
              or values.get("data-click") in {"download", "release_notes", "source_code"}):
            if tag != "a" or not self.sections or values.get("referrerpolicy") != "no-referrer":
                raise ValueError("Expected a release anchor with no-referrer in a website section.")
            self.release_links.append((self.sections[-1], values))
        elif tag == "a" and values.get("href") in PROJECT_LINKS:
            if values.get("referrerpolicy") != "no-referrer":
                raise ValueError("Expected no-referrer on a GitHub project link.")
        elif "href" in values:
            self.links.append(values["href"])

    def handle_endtag(self, tag):
        if tag == "select":
            self.in_picker = False
        if tag == "code":
            self.in_command = None
        if tag == "p":
            self.in_badge = False
        if tag == "a":
            self.in_stable = False
        if tag == "span":
            self.in_version = False
        if tag == "section":
            self.sections.pop()

    def handle_data(self, data):
        if self.in_command:
            self.commands[self.in_command] += data
        if self.in_badge:
            self.badge += data
        if self.in_stable:
            self.stable_text += data
        if self.in_version:
            self.version += data

    def check_downloads(self):
        if "plugin-client" in self.ids:
            if "plugin-guide" not in self.ids or self.plugin_targets != PLUGIN_TARGETS.keys():
                raise ValueError("Expected the complete setup guide and all supported plugin targets.")
            if self.commands != PLUGIN_COMMANDS or self.launchers != PLUGIN_LAUNCHERS:
                raise ValueError("Expected the native setup and report commands plus all trusted launchers.")
        if CANDIDATE.fullmatch(self.version):
            if self.badge.strip() != f"Release candidate {self.version}":
                raise ValueError("Label the featured version as a release candidate.")
            if not self.stable_version or self.stable_text.strip() != f"Get {self.stable_version}":
                raise ValueError("Provide a labeled fallback to the stable release.")
        elif not STABLE.fullmatch(self.version) or self.stable_version or "Release candidate" in self.badge:
            raise ValueError("Expected a stable version or a labeled release candidate.")
        expected = {("platforms", name) for name in DESKTOP | {"release_notes", "source_code"}}
        for area, link in self.release_links:
            name = link.get("data-asset")
            if link.get("data-click") in {"release_notes", "source_code"}:
                if "data-asset" in link or "download" in link:
                    raise ValueError("Release notes and source code must use regular links.")
                name = link["data-click"]
                if name == "source_code":
                    url = f"{PROJECT}/archive/refs/tags/{self.version}.zip"
                else:
                    url = f"{RELEASES}/tag/{self.version}"
            else:
                if name not in DESKTOP or link.get("data-click") != "download" or "download" not in link:
                    raise ValueError(f"Invalid download anchor: {name}")
                if link["download"] not in (None, "", name):
                    raise ValueError(f"Unexpected download filename for {name}")
                url = f"{RELEASES}/download/{self.version}/{name}"
            if link.get("href") != url or (area, name) not in expected:
                raise ValueError(f"Incorrect or duplicate {area} link for {name}")
            expected.remove((area, name))
        if expected:
            raise ValueError(f"Missing release links: {sorted(expected)}")


def check_release(version, source, *, require_immutable=True):
    plugin = version == PLUGIN_TAG
    candidate = bool(CANDIDATE.fullmatch(version))
    if not (plugin or candidate or STABLE.fullmatch(version)):
        raise ValueError("Unsupported release tag.")
    if source == "github":
        data = subprocess.check_output(["gh", "api", f"repos/{REPO}/releases/tags/{version}"])
    else:
        data = Path(source).read_bytes()
    release = json.loads(data)
    if (release.get("tag_name") != version or release.get("html_url") != f"{RELEASES}/tag/{version}"
            or release.get("draft") is not False or release.get("prerelease") is not candidate
            or not release.get("published_at")):
        raise ValueError(f"Missing publication or wrong release channel for {version}.")
    if require_immutable and release.get("immutable") is not True:
        raise ValueError(f"Featured release {version} must be immutable.")
    assets = PLUGIN_ASSETS if plugin else DESKTOP | {name + ".sha256" for name in DESKTOP}
    for name in assets:
        matches = [asset for asset in release["assets"] if asset.get("name") == name]
        if len(matches) != 1:
            raise ValueError(f"Missing or duplicate release asset: {name}")
        asset = matches[0]
        if (asset.get("state") != "uploaded" or asset.get("size", 0) <= 0
                or asset.get("browser_download_url") != f"{RELEASES}/download/{version}/{name}"):
            raise ValueError(f"Invalid release asset: {name}")
    print(f"Verified published {version} packages and checksum files.")


def check(release_source=None, *, site=SITE):
    pages = {}
    references = []
    for path in site.rglob("*"):
        suffix = path.suffix.lower()
        if (path.is_symlink() or not path.is_file()
                or suffix not in {".html", ".js", ".css", ".svg", ".png", ".jpg"}
                and path.name not in NATIVE_INSTALLERS):
            raise ValueError(f"Unexpected entry in the public site folder: {path.name}")
        if suffix == ".html":
            document = Website()
            document.feed(path.read_text(encoding="utf-8"))
            document.close()
            if path.name != "index.html" and (document.release_links or document.stable_version):
                raise ValueError(f"Release links are only allowed in index.html: {path.name}")
            pages[path] = document
            references.extend((path, link) for link in document.links)
        elif suffix == ".css":
            css = path.read_text(encoding="utf-8")
            links = re.findall(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", css)
            references.extend((path, link) for link in links)

    for required in ("index.html", "styles.css"):
        if not (site / required).is_file():
            raise ValueError(f"Missing website asset: {required}")
    page = pages[site / "index.html"]
    page.check_downloads()
    if "plugin-client" in page.ids:
        for name in NATIVE_INSTALLERS:
            installer = site / name
            if not installer.is_file() or not installer.stat().st_size:
                raise ValueError(f"Missing native installer: {name}")
    # Resolve fragments only after all documents have supplied their own IDs.
    for source, link in references:
        link = (link or "").strip()
        url = urlsplit(link)
        if url.scheme or url.netloc or link.startswith("/") or ".." in Path(url.path).parts:
            raise ValueError(f"Preview must work offline using relative links: {link} in {source.name}")
        target = site / url.path if url.path else source
        if not target.is_file():
            raise ValueError(f"Missing website asset: {link} in {source.name}")
        if not url.path or (target in pages and url.fragment):
            if target not in pages or url.fragment not in pages[target].ids:
                raise ValueError(f"Unknown fragment: {link} in {source.name}")
    print(f"Checked {len(references)} local references and {len(page.release_links)} release links for {page.version}.")
    if release_source:
        check_release(page.version, release_source)
        if release_source == "github" and page.stable_version:
            # The stable link can predate the repository's immutability policy.
            check_release(page.stable_version, release_source, require_immutable=False)
        if release_source == "github" and "plugin-client" in page.ids:
            check_release(PLUGIN_TAG, release_source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-release", nargs="?", const="github", metavar="JSON_FILE",
                        help="Check release metadata via gh api or a saved GitHub JSON response.")
    check(parser.parse_args().check_release)
