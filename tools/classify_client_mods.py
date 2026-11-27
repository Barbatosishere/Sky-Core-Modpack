"""Classify installed official files for server-only QA; never changes the mod files."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {"User-Agent": "SkyPackDevelopment/0.1", "Content-Type": "application/json"}


def request(url: str, payload: dict | None = None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=body, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.load(response)


def main() -> None:
    files = {}
    for path in sorted((ROOT / "minecraft/mods").glob("*.jar")):
        files[hashlib.sha512(path.read_bytes()).hexdigest()] = path.name
    versions = request("https://api.modrinth.com/v2/version_files", {"hashes": list(files), "algorithm": "sha512"})
    ids = sorted({v["project_id"] for v in versions.values()})
    projects = {}
    for start in range(0, len(ids), 50):
        query = urllib.parse.urlencode({"ids": json.dumps(ids[start:start + 50])})
        for project in request("https://api.modrinth.com/v2/projects?" + query):
            projects[project["id"]] = project
    records = []
    for digest, version in versions.items():
        project = projects[version["project_id"]]
        records.append({"file": files[digest], "sha512": digest, "project_id": project["id"],
                        "project_slug": project["slug"], "client_side": project["client_side"],
                        "server_side": project["server_side"]})
    result = {
        "schema_version": 1,
        "purpose": "QA server classpath only; original client installation is unchanged",
        "source": "Official Modrinth version_files hashes and projects server_side metadata",
        "classified": sorted(records, key=lambda r: r["file"]),
        "unclassified": sorted(name for digest, name in files.items() if digest not in versions),
        "test_only_exclusions": sorted(r["file"] for r in records if r["server_side"] == "unsupported"),
    }
    path = ROOT / "docs/pack/client-only-mods.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Official files classified: {len(records)}; server-unsupported: {len(result['test_only_exclusions'])}")
    print("\n".join(result["test_only_exclusions"]))


if __name__ == "__main__":
    main()
