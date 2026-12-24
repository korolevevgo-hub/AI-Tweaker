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
RELEASES = f"https://github.com/{REPO}/releases"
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
        self.version = ""
        self.in_version = False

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
        if tag == "section":
            self.sections.append(values.get("data-click-section"))
        if "src" in values:
            self.links.append(values["src"])
        if "data-asset" in values or "download" in values or values.get("data-click") in {"download", "release_notes"}:
            if tag != "a" or not self.sections or values.get("referrerpolicy") != "no-referrer":
                raise ValueError("Expected a release anchor with no-referrer in a website section.")
            self.release_links.append((self.sections[-1], values))
        elif "href" in values:
            self.links.append(values["href"])

    def handle_endtag(self, tag):
        if tag == "span":
            self.in_version = False
        if tag == "section":
            self.sections.pop()

    def handle_data(self, data):
        if self.in_version:
            self.version += data

    def check_downloads(self):
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", self.version):
            raise ValueError("Expected a stable version in span#release-version.")
        expected = {(area, name) for area in ("hero", "platforms") for name in DESKTOP}
        expected.add(("platforms", "release_notes"))
        for area, link in self.release_links:
            name = link.get("data-asset")
            if link.get("data-click") == "release_notes":
                if "data-asset" in link or "download" in link:
                    raise ValueError("Release notes must be a regular link.")
                name = "release_notes"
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


def check_release(version, source):
    if source == "github":
        data = subprocess.check_output(["gh", "api", f"repos/{REPO}/releases/tags/{version}"])
    else:
        data = Path(source).read_bytes()
    release = json.loads(data)
    if (release.get("tag_name") != version or release.get("html_url") != f"{RELEASES}/tag/{version}"
            or release.get("draft") is not False or release.get("prerelease") is not False
            or not release.get("published_at")):
        raise ValueError(f"Expected a published stable release for {version}.")
    for name in DESKTOP | {name + ".sha256" for name in DESKTOP}:
        matches = [asset for asset in release["assets"] if asset.get("name") == name]
        if len(matches) != 1:
            raise ValueError(f"Missing or duplicate release asset: {name}")
        asset = matches[0]
        if (asset.get("state") != "uploaded" or asset.get("size", 0) <= 0
                or asset.get("browser_download_url") != f"{RELEASES}/download/{version}/{name}"):
            raise ValueError(f"Invalid release asset: {name}")
    print(f"Verified published {version} packages and checksum files.")


def check(release_source=None):
    page = Website()
    page.feed((SITE / "index.html").read_text(encoding="utf-8"))
    page.close()
    page.check_downloads()
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    page.links.extend(re.findall(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", css))
    for link in page.links:
        url = urlsplit(link)
        if url.scheme or url.netloc or link.startswith("/") or ".." in Path(url.path).parts:
            raise ValueError(f"Preview must work offline using relative links: {link}")
        if url.path and not (SITE / url.path).is_file():
            raise ValueError(f"Missing website asset: {link}")
        if not url.path and url.fragment not in page.ids:
            raise ValueError(f"Unknown fragment: {link}")
    for path in SITE.rglob("*"):
        if path.is_symlink() or path.suffix.lower() not in {".html", ".js", ".css", ".svg", ".png"}:
            raise ValueError(f"Unexpected entry in the public site folder: {path.name}")
    print(f"Checked {len(page.links)} local references and {len(page.release_links)} release links for {page.version}.")
    if release_source:
        check_release(page.version, release_source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-release", nargs="?", const="github", metavar="JSON_FILE",
                        help="Check release metadata via gh api or a saved GitHub JSON response.")
    check(parser.parse_args().check_release)
