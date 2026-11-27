"""Check entropy wiring and renewable bootstrap without claiming native execution."""
from __future__ import annotations

import hashlib
import json
import tomllib

from build_pack import GAME, ROOT, SPEC, build_files
from validate_pack import require


def read(name: str) -> dict:
    return json.loads((ROOT / "docs/pack" / name).read_text(encoding="utf-8"))


def main() -> None:
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    files = build_files(spec)
    for path, expected in files.items():
        require(path.read_text(encoding="utf-8") == expected, f"Stale generated file: {path}")
    baseline = read("entropy-legacy-baseline.json")
    actual = {c["filename"]: c for path, text in files.items()
              if path.parent.name == "chapters" for c in [json.loads(text)]}
    for chapter in baseline["chapters"]:
        new = actual[chapter["filename"]]
        require(new["id"] == chapter["id"], "Legacy chapter ID changed")
        quests = {q["id"]: q for q in new["quests"]}
        for old in chapter["quests"]:
            require(old["id"] in quests, f"Legacy quest removed: {old['id']}")
            for field in ("dependencies", "tasks"):
                require(quests[old["id"]][field] == old[field], f"Legacy quest {field} changed: {old['id']}")
    for relative, digest in [
        ("docs/pack/skycore-chapter-1.v1.json", baseline["chapter_contract_sha256"]),
        ("minecraft/kubejs/server_scripts/skypack/00_core_chapter_1.js", baseline["chapter_recipes_sha256"]),
    ]:
        require(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest, f"Legacy contract changed: {relative}")
    mapping = read("milestone-mapping.json")
    entropy = read("skycore-entropy-shelter.v1.json")
    legacy_mapping = baseline["legacy_mapping"]
    current_mapping = mapping["mapping"]
    require(current_mapping.keys() == legacy_mapping.keys(), "Legacy milestone names changed")
    require(all(current_mapping[name] == milestone for name, milestone in legacy_mapping.items() if milestone is not None),
            "An existing legacy milestone mapping changed")
    mapped_ids = [milestone for milestone in current_mapping.values() if milestone is not None]
    require(all(isinstance(milestone, str) and milestone.startswith("skycore:") for milestone in mapped_ids),
            "Milestone mappings must reference Sky Core")
    require(len(set(mapped_ids)) == len(mapped_ids), "Duplicate core milestone mapping")
    require(mapping["entropy_evidence_mapping"] == entropy["pack_bridge"]["recommended_mapping"], "Evidence mapping differs")
    for name in ("entropy_snapshot_method", "entropy_snapshot_schema_version"):
        require(mapping[name] == entropy["pack_bridge"][name], f"Snapshot contract differs: {name}")
    quests = {q["key"]: q for c in spec["chapters"] for q in c["quests"]}
    evidence = {q["entropy_evidence"] for q in quests.values() if "entropy_evidence" in q}
    require(evidence == set(mapping["entropy_evidence_mapping"]), "Evidence quests missing")
    for name in evidence:
        q = quests[name]
        require(q["optional"] and q["deps"] == ["world_fuel"], "Evidence must be an independent optional branch")
        require(not any(key in q for key in ("items", "checkmark", "milestone")), "Evidence has a non-authoritative completion route")
    require(not (set(mapping["mapping"]) & evidence), "Evidence reused legacy milestone names")
    config = tomllib.loads((GAME / "defaultconfigs/skycore-server.toml").read_text(encoding="utf-8"))
    require(config == {"entropy": entropy["config"]["defaults"]}, "Config template differs from contract")
    require(config["entropy"]["naturalDimensions"] == [], "Natural entropy must remain disabled")

    # Reachability from repeated bare-hand rock-core extraction, with the
    # authoritative milestone gates. This is a resource graph, not a machine emulator.
    chapter = read("skycore-chapter-1.v1.json")
    recipes = chapter["recipe_examples"] + entropy["recipes"]["recipe_examples"]
    available = {r["id"] for r in chapter["core_extraction"]["results"]}
    milestones = {chapter["core_extraction"]["milestone"]}
    executed = set()
    changed = True
    while changed:
        before = (len(available), len(milestones), len(executed))
        for record in recipes:
            recipe = record["json"]
            if recipe.get("required_milestone") not in milestones | {None}:
                continue
            if recipe["type"] == "skycore:germination":
                needs = {recipe["soil"], recipe["seed"]["ingredient"]["item"], recipe["nourishment"]["ingredient"]["item"]}
                results = {"minecraft:oak_log", "minecraft:oak_leaves"}
            elif recipe["type"] == "skycore:stone_processing":
                needs = {s["ingredient"]["item"] for s in recipe["inputs"] + ([recipe["fuel"]] if "fuel" in recipe else [])}
                needs.add("skycore:stone_workbench")
                results = {s["id"] for s in recipe["results"]}
            else:
                needs = {i["item"] for i in recipe.get("ingredients", recipe.get("key", {}).values())}
                results = {recipe["result"]["id"]}
            if needs <= available:
                available.update(results)
                executed.add(record["id"])
        for milestone in chapter["milestones"]:
            if not set(milestone.get("requires", [])) <= milestones:
                continue
            if (milestone.get("trigger_recipe") in executed or
                    (milestone.get("trigger") == "owned_workbench_placed" and "skycore:stone_workbench" in available)):
                milestones.add(milestone["id"])
        changed = before != (len(available), len(milestones), len(executed))
    require({"skycore:world_fuel", "skycore:anti_entropy_stone", "skycore:mechanical_entropy_field",
             "skycore:mechanical_anti_entropy_field", "minecraft:oak_log"} <= available, "Bootstrap has an unreachable resource")
    require("skycore:ch01/first_tree" in milestones, "First-tree milestone chain blocked")
    recovery = next(r["json"] for r in recipes if r["id"] == "skycore:entropy/mechanical_anti_entropy_field")
    require(len(recovery["pattern"]) <= 2 and all(len(row) <= 2 for row in recovery["pattern"]), "Recovery needs an existing crafting table")
    require({i["item"] for i in recovery["key"].values()} <=
            {"skycore:stone_fragment", "skycore:mineral_residue", "skycore:primordial_fuel"}, "Recovery needs non-renewable/living inputs")
    require("required_milestone" not in recovery, "Recovery unexpectedly gated")
    print("Entropy static checks passed: legacy IDs/tasks/gates retained; independent evidence; disabled config; renewable recovery and first-tree reachability.")


if __name__ == "__main__":
    main()
