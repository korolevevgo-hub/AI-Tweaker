import json
from pathlib import Path

from ai_agent_cleaner.catalog import load_catalog
from ai_agent_cleaner.scanner import scan


def test_scan_known_and_project_paths(tmp_path):
    home = tmp_path / "home"
    data = home / ".example"
    marker = home / "projects" / "demo" / ".example-project"
    data.mkdir(parents=True)
    marker.mkdir(parents=True)
    (data / "state.json").write_text("{}")
    catalog_path = tmp_path / "agents.json"
    catalog_path.write_text(json.dumps({"agents": [{
        "id": "example", "name": "Example", "paths": ["~/.example"],
        "globs": [], "commands": [], "project_markers": [".example-project"]
    }]}))
    agent = load_catalog(catalog_path)["example"]
    findings = scan([agent], home, [home / "projects"], include_projects=True)
    assert {(item.category, item.path) for item in findings} == {
        ("data", data), ("project", marker)
    }


def test_project_scan_is_opt_in(tmp_path):
    home = tmp_path / "home"
    marker = home / "projects" / "demo" / ".example"
    marker.mkdir(parents=True)
    catalog_path = tmp_path / "agents.json"
    catalog_path.write_text(json.dumps({"agents": [{
        "id": "example", "name": "Example", "paths": [], "globs": [],
        "commands": [], "project_markers": [".example"]
    }]}))
    agent = load_catalog(catalog_path)["example"]
    assert scan([agent], home, [home / "projects"], include_projects=False) == []

