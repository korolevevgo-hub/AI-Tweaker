"""Offline tests for desktop releases and agent plugins on GitHub Pages."""

import json
import runpy
import tempfile
import unittest
from html import escape
from pathlib import Path


checker = runpy.run_path(str(Path(__file__).with_name("check-site.py")))
RELEASES = checker["RELEASES"]
DESKTOP = checker["DESKTOP"]
RC = "v1.0.0-rc.4"
STABLE = "v0.6.0"


def download(version, name):
    return (f'<a data-click="download" data-asset="{name}" download="{name}" '
            f'href="{RELEASES}/download/{version}/{name}" referrerpolicy="no-referrer">Get</a>')


def markup(version, candidate=False):
    label = "Release candidate" if candidate else "Desktop app"
    html = f'<p id="version">{label} <span id="release-version">{version}</span></p>'
    if candidate:
        html += (f'<a id="stable-release" data-click="content" data-stable-version="{STABLE}" '
                 f'href="{RELEASES}/tag/{STABLE}" referrerpolicy="no-referrer">Get {STABLE}</a>')
    html += '<section data-click-section="platforms">'
    html += "".join(download(version, name) for name in sorted(DESKTOP))
    html += (f'<a data-click="release_notes" href="{RELEASES}/tag/{version}" '
             'referrerpolicy="no-referrer">Notes</a>')
    html += (f'<a data-click="source_code" href="https://github.com/{checker["REPO"]}/archive/refs/tags/{version}.zip" '
             'referrerpolicy="no-referrer">Source ZIP</a>')
    return html + "</section>"


def validate(html):
    page = checker["Website"]()
    page.feed(html)
    page.close()
    page.check_downloads()


def metadata(version, candidate, assets=None):
    if assets is None:
        assets = DESKTOP | {pkg + ".sha256" for pkg in DESKTOP}
    return {
        "tag_name": version, "html_url": f"{RELEASES}/tag/{version}",
        "immutable": True,
        "draft": False, "prerelease": candidate, "published_at": "2026-12-28T00:00:00Z",
        "assets": [
            {"name": name, "size": 42, "state": "uploaded",
             "browser_download_url": f"{RELEASES}/download/{version}/{name}"}
            for name in sorted(assets)
        ],
    }


def verify(data):
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "release.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        checker["check_release"](data["tag_name"], source)


class ReleaseTests(unittest.TestCase):
    def test_both_channels(self):
        for tag, candidate in ((STABLE, False), (RC, True)):
            validate(markup(tag, candidate))
            verify(metadata(tag, candidate))

    def test_bad_tag_or_label(self):
        for tag in ("v1.0.0-rc", "v1.0.0-rc.0", "v1.0.0-beta.1", "v1.0.0-rc.3/other"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                validate(markup(tag, True))
        with self.assertRaises(ValueError):
            validate(markup(RC, True).replace("Release candidate", "Desktop app"))

    def test_featured_build_cannot_be_replaced_after_publication(self):
        data = metadata(RC, True)
        for immutable in (False, None):
            with self.subTest(immutable=immutable), self.assertRaises(ValueError):
                verify({**data, "immutable": immutable})

    def test_build_guide_requires_the_featured_source_archive(self):
        html = markup(RC, True)
        for path in ("heads/main.zip", f"tags/{STABLE}.zip", f"tags/{RC}.tar.gz"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate(html.replace(f"tags/{RC}.zip", path))
        with self.assertRaises(ValueError):
            validate(html.replace('data-click="source_code"', 'data-click="content"'))

    def test_missing_or_incorrect_fallback_and_mixed_downloads(self):
        html = markup(RC, True)
        for old, new in (("data-stable-version", "data-ignore"), (STABLE, RC),
                         (f"/tag/{STABLE}", "/tag/v0.1.0"), (f"Get {STABLE}", "Get v0.1.0"),
                         (f"/download/{RC}", f"/download/{STABLE}")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                validate(html.replace(old, new))

    def test_exactly_one_pinned_download_per_platform(self):
        html = markup(STABLE)
        for name in DESKTOP:
            anchor = download(STABLE, name)
            for replacement in ("", anchor * 2, download("v0.5.0", name),
                                anchor.replace('referrerpolicy="no-referrer"', ""),
                                anchor.replace(f'download="{name}"', 'download="other.exe"')):
                with self.subTest(name=name, replacement=replacement), self.assertRaises(ValueError):
                    validate(html.replace(anchor, replacement))
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(html + f'<section data-click-section="hero">{anchor}</section>')
        with self.assertRaises(ValueError):
            validate(html.replace('data-click-section="platforms"', 'data-click-section="hero"'))

    def test_unpublished_or_wrong_channel(self):
        for tag, candidate in ((STABLE, False), (RC, True)):
            for change in ({"draft": True}, {"published_at": None}, {"prerelease": not candidate}):
                with self.subTest(tag=tag, change=change), self.assertRaises(ValueError):
                    verify({**metadata(tag, candidate), **change})

    def test_missing_checksum_or_incomplete_upload(self):
        data = metadata(RC, True)
        data["assets"] = [asset for asset in data["assets"] if not asset["name"].endswith(".sha256")]
        with self.assertRaises(ValueError):
            verify(data)
        data = metadata(RC, True)
        data["assets"][0]["state"] = "new"
        with self.assertRaises(ValueError):
            verify(data)

    def test_plugin_release_requires_all_platforms_launcher_and_checksums(self):
        tag = checker["PLUGIN_TAG"]
        assets = checker["PLUGIN_ASSETS"]
        release = metadata(tag, False, assets)
        verify(release)
        for missing in assets:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                verify(metadata(tag, False, assets - {missing}))
        for change in ({"prerelease": True}, {"prerelease": None}, {"draft": True}, {"immutable": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify({**release, **change})
        with self.assertRaises(ValueError):
            verify(metadata("plugins-v99.0.0", False, assets))


class OfflineGuideTests(unittest.TestCase):
    def test_only_exact_project_anchors_can_leave_the_offline_bundle(self):
        repo = f'https://github.com/{checker["REPO"]}'
        guide = checker["PLUGIN_GUIDE"]

        def link(url):
            return f'<a href="{url}" referrerpolicy="no-referrer">Read</a>'

        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            (site / "styles.css").touch()
            page = site / "index.html"
            tap = checker["TAP_GUIDE"]
            plugins = f'{RELEASES}/tag/{checker["PLUGIN_TAG"]}'
            valid = [repo, guide, tap, plugins] + [f"{repo}/blob/main/site/{name}" for name in checker["NATIVE_INSTALLERS"]]
            page.write_text(markup(STABLE) + "".join(map(link, valid)))
            checker["check"](site=site)
            for broken in (
                link(repo + "-other"), link(repo + "/issues"), link(guide + "#unknown"),
                link(guide + "?tracking=1"), link(repo + "/blob/other/extensions/INSTALL.md"),
                link(repo + "/blob/main/site/install.sh?source=other"), link(repo + "/blob/main/site/install.cmd"),
                link(guide).replace('referrerpolicy="no-referrer"', ""),
                link(tap + "-other"), link(tap).replace('referrerpolicy="no-referrer"', ""),
                link(plugins + "-rc.1"), link(plugins).replace("no-referrer", "origin"),
                link(repo).replace("no-referrer", "origin"),
                f'<img src="{guide}">', f'<link rel="stylesheet" href="{repo}">',
            ):
                with self.subTest(broken=broken), self.assertRaises(ValueError):
                    page.write_text(markup(STABLE) + broken)
                    checker["check"](site=site)

    def test_plugin_picker_uses_only_known_sections_and_has_an_offline_fallback(self):
        guide = checker["PLUGIN_GUIDE"]
        fallback = f'<a id="plugin-guide" href="{guide}" referrerpolicy="no-referrer">Guide</a>'
        options = "".join(f'<option data-guide="{slug}" data-target="{target}">Client</option>'
                          for target, slug in checker["PLUGIN_TARGETS"].items())
        commands = "".join(f'<code id="{key}">{text}</code>' for key, text in checker["PLUGIN_COMMANDS"].items())
        methods = "".join(f'<button data-method="{key}" data-launcher="{escape(text)}"></button>'
                          for key, text in checker["PLUGIN_LAUNCHERS"].items())
        picker = f'<select id="plugin-client">{options}</select>' + commands + methods
        validate(markup(STABLE) + picker + fallback)
        for broken in (
            picker, picker.replace('data-guide="codex"', "") + fallback,
            picker.replace("codex", "unknown") + fallback,
            picker.replace("codex", "https://example.org/") + fallback,
            picker.replace('data-target="qwen"', 'data-target="qwen & echo hi"') + fallback,
            picker.replace('data-target="qwen"', 'data-target="gigacode"') + fallback,
            *(picker.replace(f'data-target="{client}"', 'data-target="mcp"') + fallback
              for client in ("kilo", "opencode", "zed")),
            picker.replace("npx https://github.com", "npx https://example.org") + fallback,
            picker.replace("install.sh | sh", "unsafe.sh | sh") + fallback,
            picker.replace("install.ps1", "other.ps1") + fallback,
            picker.replace("curl -fsSL", "curl -k") + fallback,
            picker.replace(methods, "") + fallback, picker + methods + fallback,
            picker.replace("report --html", "codex --html") + fallback,
            picker.replace("sh -s -- codex", "sh -s -- codex; echo hi") + fallback,
            picker + fallback.replace(guide, checker["PROJECT"]),
            picker + fallback.replace(guide, guide + "#codex"),
        ):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                validate(markup(STABLE) + broken)
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            (site / "styles.css").touch()
            (site / "index.html").write_text(markup(STABLE) + picker + fallback)
            for name in checker["NATIVE_INSTALLERS"]:
                with self.assertRaisesRegex(ValueError, "Missing native installer"):
                    checker["check"](site=site)
                (site / name).write_text("# Test installer")
            checker["check"](site=site)
            for name in ("extra.sh", "extra.ps1", "install.bat", "install.sh.txt"):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unexpected entry"):
                    (site / name).touch()
                    checker["check"](site=site)
                (site / name).unlink()

    def test_links_between_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            (site / "styles.css").touch()
            (site / "index.html").write_text(markup(STABLE) + '<a href="guide.html#demo">Guide</a>')
            guide = site / "guide.html"
            example = '<a id="demo" href="index.html#release-version">Release</a>'
            guide.write_text(example)
            checker["check"](site=site)
            for broken in (
                example.replace("release-version", "demo"),
                example.replace('id="demo"', 'id="missing"'),
                example + '<div id="demo"></div>',
                example + '<img src="missing.png">',
                example + '<a href="https://example.com">External</a>',
                example + markup(STABLE),
            ):
                with self.subTest(broken=broken), self.assertRaises(ValueError):
                    guide.write_text(broken)
                    checker["check"](site=site)


if __name__ == "__main__":
    unittest.main()
