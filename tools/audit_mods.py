"""Record the existing JARs and candidate alternate resource recipes, without changing mods."""

from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODS = ROOT / "minecraft/mods"
TARGETS = {
    "create:andesite_alloy", "ae2:crafting_unit", "ae2:inscriber",
    "ae2:certus_quartz_crystal", "mekanism:metallurgic_infuser",
    "mysticalagriculture:inferium_seeds", "mysticalagriculture:prosperity_seed_base",
    "occultism:golden_sacrificial_bowl",
}


def metadata(jar: zipfile.ZipFile) -> dict:
    for name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
        if name in jar.namelist():
            return tomllib.loads(jar.read(name).decode("utf-8-sig"))
    return {}


def embedded_mod_ids(jar: zipfile.ZipFile, depth: int = 0) -> set[str]:
    if depth > 8:
        raise ValueError("Nested mod JAR depth exceeds eight")
    result = set()
    names = set(jar.namelist())
    if "META-INF/jarjar/metadata.json" in names:
        paths = [entry["path"] for entry in json.loads(jar.read("META-INF/jarjar/metadata.json"))["jars"]]
    else:
        paths = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
    for path in paths:
        with zipfile.ZipFile(io.BytesIO(jar.read(path))) as child:
            result.update(mod["modId"] for mod in metadata(child).get("mods", []))
            result.update(embedded_mod_ids(child, depth + 1))
    return result


def output_items(recipe: dict) -> set[str]:
    def read(value: object) -> set[str]:
        if isinstance(value, str):
            return {value} if ":" in value else set()
        if isinstance(value, list):
            return set().union(*(read(x) for x in value)) if value else set()
        if isinstance(value, dict):
            return set().union(*(read(value[k]) for k in ("id", "item", "stack") if k in value))
        return set()
    return set().union(*(read(recipe[key]) for key in ("result", "results", "output", "outputs") if key in recipe))


def input_items(value: object) -> set[str]:
    if isinstance(value, dict):
        result = {value["item"]} if isinstance(value.get("item"), str) else set()
        return result | set().union(*(input_items(x) for x in value.values()))
    if isinstance(value, list):
        return set().union(*(input_items(x) for x in value)) if value else set()
    return set()


def original_mod_preservation() -> dict | None:
    baseline = ROOT / "docs/pack/original-mods.sha256"
    if not baseline.exists():
        return None
    receipt = ROOT / "docs/pack/compatibility-repairs.json"
    repair_data = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
    repairs = repair_data.get("repairs", [repair_data] if repair_data else [])
    active, archived, mismatches = 0, 0, []
    for line in baseline.read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        if Path(name).name != name:
            raise ValueError("Original mod manifest contains a non-filename entry")
        path = MODS / name
        is_archived = False
        repair = next((r for r in repairs if r.get("from") == f"minecraft/mods/{name}" and r.get("sha256") == expected), None)
        if not path.exists() and repair is not None:
            path = (ROOT / repair["to"]).resolve()
            if not path.is_relative_to((ROOT / "minecraft/mods-disabled").resolve()):
                raise ValueError("Archived mod must remain in this instance's disabled directory")
            is_archived = True
        if not path.is_file():
            mismatches.append(name)
            continue
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            mismatches.append(name)
        elif is_archived:
            archived += 1
        else:
            active += 1
    return {"active_unchanged": active, "archived_unchanged": archived, "missing_or_changed": mismatches}


def main() -> None:
    evaluated = json.loads(subprocess.run(
        ["node", str(ROOT / "tools/check_recipes.cjs")], check=True,
        capture_output=True, text=True, encoding="utf-8").stdout)
    filters = evaluated["removals"]
    inventory, sources, nested = [], [], set()
    for path in sorted(MODS.glob("*.jar")):
        with zipfile.ZipFile(path) as jar:
            meta = metadata(jar)
            mods = [{"id": x["modId"], "version": x.get("version", ""),
                     "name": x.get("displayName", x["modId"])} for x in meta.get("mods", [])]
            dependencies = meta.get("dependencies", {})
            notes = []
            if isinstance(dependencies, list):
                notes.append("Unscoped dependency array in the original JAR metadata; verify native loader handling")
                dependencies = {mods[0]["id"] if len(mods) == 1 else "*": dependencies}
            for owner, entries in dependencies.items():
                for dep in entries:
                    version_range = str(dep.get("versionRange", "")).strip()
                    # A real range names at least one version ("*" means any); a bare word or an
                    # unexpanded #{...}/${...} template is a placeholder that constrains nothing.
                    if version_range not in {"", "*"} and (not re.search(r"\d", version_range)
                                                           or re.fullmatch(r"[#$]\{[^}]*\}", version_range)):
                        notes.append(f"{owner} -> {dep.get('modId', '?')}: unfinished placeholder versionRange "
                                     "in the original JAR metadata; recorded as unspecified")
                        dep["versionRange"] = ""
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            inventory.append({"file": path.name, "bytes": path.stat().st_size,
                              "sha256": digest, "mods": mods,
                              "dependencies": dependencies, "metadata_notes": notes})
            nested.update(embedded_mod_ids(jar))
            for name in jar.namelist():
                if not name.startswith("data/") or "/recipe/" not in name or not name.endswith(".json"):
                    continue
                recipe = json.loads(jar.read(name))
                outputs = output_items(recipe)
                relevant = outputs & TARGETS
                if not relevant:
                    continue
                namespace, relative = name[5:].split("/recipe/", 1)
                recipe_id = f"{namespace}:{relative[:-5]}"
                removed = False
                for rule in filters:
                    if "id" in rule and rule["id"] != recipe_id:
                        continue
                    if "type" in rule and rule["type"] != recipe.get("type"):
                        continue
                    if "output" in rule and rule["output"] not in outputs:
                        continue
                    inputs = input_items({k: v for k, v in recipe.items() if k in ("ingredients", "ingredient", "key", "input", "inputs")})
                    if "input" in rule and rule["input"] not in inputs:
                        continue
                    removed = True
                    break
                sources.append({"jar": path.name, "recipe_id": recipe_id, "type": recipe.get("type"),
                                "outputs": sorted(relevant), "removed_by_pack": removed,
                                "conditional": bool(recipe.get("neoforge:conditions"))})
    available = {"minecraft", "neoforge", "java"} | nested
    available.update(mod["id"] for entry in inventory for mod in entry["mods"])
    unresolved = []
    for entry in inventory:
        for owner, dependencies in entry["dependencies"].items():
            for dep in dependencies:
                kind = dep.get("type", "required" if dep.get("mandatory", True) else "optional")
                if kind == "required" and dep["modId"] not in available:
                    unresolved.append({"jar": entry["file"], "owner": owner, "dependency": dep["modId"],
                                       "version_range": dep.get("versionRange", ""), "side": dep.get("side", "BOTH")})
    duplicate_ids = {}
    for entry in inventory:
        for mod in entry["mods"]:
            duplicate_ids.setdefault(mod["id"], []).append(entry["file"])
    duplicate_ids = {key: values for key, values in duplicate_ids.items() if len(values) > 1}
    report = {
        "schema_version": 1,
        "note": "This audit does not add, remove or modify JARs. Dependency repairs are recorded separately in dependency-repairs.json. Dependency versions and Java-generated recipes require native loader validation.",
        "jar_count": len(inventory), "embedded_mod_ids": sorted(nested),
        "duplicate_top_level_mod_ids": duplicate_ids, "unresolved_required_dependencies": unresolved,
        "original_mod_preservation": original_mod_preservation(),
        "mods": inventory,
    }
    (ROOT / "docs/pack/mod-inventory.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    audit = {"schema_version": 1,
             "note": "Static candidate recipes only. Conditions, tags, loot, Java-generated recipes and machine execution need in-game verification. Surviving storage conversions are not necessarily bypasses.",
             "sources": sources}
    (ROOT / "docs/pack/resource-audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Existing instance: {len(inventory)} JARs; {len(nested)} embedded mod IDs")
    print(f"Dependency candidates needing review: {len(unresolved)}; duplicate top-level mod IDs: {len(duplicate_ids)}")
    for issue in unresolved:
        print(f"  {issue['owner']} -> {issue['dependency']} {issue['version_range']} ({issue['side']})")
    print(f"Critical recipe candidates: {len(sources)}, {sum(not x['removed_by_pack'] for x in sources)} surviving the explicit overrides")
    if report["original_mod_preservation"] is not None:
        preservation = report["original_mod_preservation"]
        print(f"Original JAR bytes: {preservation['active_unchanged']} active, {preservation['archived_unchanged']} archived; missing/changed: {preservation['missing_or_changed']}")


if __name__ == "__main__":
    main()
