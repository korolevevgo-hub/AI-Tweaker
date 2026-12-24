"""Check the self-contained Pages bundle before uploading it."""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


SITE = Path(__file__).resolve().parents[1] / "site"
DESKTOP = {
    "ai-tweaker-macos-arm64.dmg", "ai-tweaker-macos-x86_64.dmg",
    "ai-tweaker-windows-x86_64.exe", "ai-tweaker-linux-x86_64.tar.gz",
}


class Website(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.downloads = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            key = values["id"]
            if key in self.ids:
                raise ValueError(f"Duplicate element id: {key}")
            self.ids.add(key)
        for key in ("href", "src"):
            if key in values:
                self.links.append(values[key])
        if "data-asset" in values:
            self.downloads.append(values["data-asset"])


def check():
    page = Website()
    page.feed((SITE / "index.html").read_text(encoding="utf-8"))
    page.close()
    if sorted(page.downloads) != sorted(DESKTOP):
        raise ValueError("Check desktop package names against the release workflow.")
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
    print(f"Checked {len(page.links)} local references and {len(page.downloads)} package names.")


if __name__ == "__main__":
    check()
