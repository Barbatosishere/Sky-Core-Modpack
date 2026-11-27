"""Check generated tasks, native item assets, recipe data and bootstrap routes."""

from __future__ import annotations

import json
import argparse
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from build_pack import GAME, ROOT, SPEC, build_files, world_fuel_recipes


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def item_assets(candidate: Path | None = None) -> set[str]:
    found = set()
    jars = list((GAME / "mods").glob("*.jar"))
    if candidate is not None:
        require(candidate.is_file(), f"Missing candidate JAR {candidate}")
        jars.append(candidate)
    vanilla = Path.home() / ".gradle/caches/neoformruntime/artifacts/minecraft_1.21.1_client.jar"
    if vanilla.exists():
        jars.append(vanilla)
    for path in jars:
        with zipfile.ZipFile(path) as jar:
            for name in jar.namelist():
                match = re.fullmatch(r"assets/([^/]+)/models/item/(.+)\.json", name)
                if match:
                    found.add(f"{match[1]}:{match[2]}")
    return found


def validate_quests(spec: dict, files: dict[Path, str], known: set[str]) -> None:
    all_ids = set()
    dependencies = {}
    chapters = [json.loads(text) for path, text in files.items() if path.parent.name == "chapters"]
    for chapter in chapters:
        for obj in [chapter] + chapter["quests"] + [t for q in chapter["quests"] for t in q["tasks"]]:
            oid = obj["id"]
            require(bool(re.fullmatch(r"[0-7][0-9A-F]{15}", oid)), f"Invalid FTB ID {oid}")
            require(oid not in all_ids, f"Duplicate FTB ID {oid}")
            all_ids.add(oid)
        positions = set()
        for q in chapter["quests"]:
            position = (q["x"], q["y"])
            require(position not in positions, f"Overlapping quests at {position} in {chapter['filename']}")
            positions.add(position)
            dependencies[q["id"]] = q.get("dependencies", [])
            require(q["icon"]["id"] in known, f"Unknown quest icon {q['icon']['id']}")
            for t in q["tasks"]:
                if t["type"] == "item":
                    require(t["item"]["id"] in known, f"Unknown task item {t['item']['id']}")
                    require(t["consume_items"] is False, "Unexpected consuming task")
                    require(t["count"] > 0, "Task count must be positive")
                else:
                    require(t["type"] in {"custom", "checkmark"}, "Unexpected automatic milestone task")
    visiting, done = set(), set()

    def visit(qid: str) -> None:
        require(qid in dependencies, f"Missing dependency quest {qid}")
        require(qid not in visiting, f"Quest dependency cycle at {qid}")
        if qid in done:
            return
        visiting.add(qid)
        for parent in dependencies[qid]:
            visit(parent)
        visiting.remove(qid)
        done.add(qid)

    for qid in dependencies:
        visit(qid)
    require(len(chapters) == 6, "Expected the six agreed chapters")
    authored = {q["key"]: q for c in spec["chapters"] for q in c["quests"]}
    for key in ["world_fuel", "first_tree", "first_rain", "first_snow", "first_thunder",
                "first_moss", "first_ecosystem", "cognitive_substrate", "first_villager", "sky_civilization"]:
        require("milestone" in authored[key] and not authored[key].get("checkmark"),
                f"World milestone {key} must not be manually completable")
    contract = json.loads(files[ROOT / "docs/pack/core-contract.json"])
    custom_tasks = {t["id"] for c in chapters for q in c["quests"] for t in q["tasks"] if t["type"] == "custom"}
    require(custom_tasks == {m["task_id"] for m in contract["milestones"] + contract["entropy_evidence"]},
            "Core task mapping does not match quests")
    print(f"Quests: {len(chapters)} chapters, {len(dependencies)} quests; IDs and dependencies valid")


def validate_recipe_overrides(records: list[dict]) -> None:
    prefix = "bblcompat:mekanism/pigment_extracting/color_tags/"
    with zipfile.ZipFile(GAME / "mods/bblcompat-1.21.1-5.6.8.jar") as jar:
        path_prefix = "data/bblcompat/recipe/mekanism/pigment_extracting/color_tags/"
        expected_paths = {path for path in jar.namelist() if path.startswith(path_prefix) and path.endswith(".json")}
        require({record["id"] for record in records} == {prefix + path[len(path_prefix):-5] for path in expected_paths}
                and len(records) == len(expected_paths), "Pigment overrides must cover each upstream recipe exactly once")
        for record in records:
            color = record["id"][len(prefix):]
            original = json.loads(jar.read(path_prefix + color + ".json"))
            tag = f"bblcore:tintable/{color}"
            require(original["input"] == {"type": "neoforge:intersection", "children": [{"tag": tag}], "count": 1},
                    f"Reassess the workaround for changed upstream recipe: {record['id']}")
            original["input"] = {"tag": tag, "count": 1}
            original["neoforge:conditions"].append({"type": "neoforge:not", "value": {"type": "neoforge:tag_empty", "tag": tag}})
            require(record["stage"] == "last" and record["recipe"] == original,
                    f"Pigment override must preserve yield and load only with a usable input: {record['id']}")


def validate_recipes(known: set[str], include_core: bool = False, include_entropy: bool = False,
                     include_world_fuel: bool = False, include_journey: bool = False) -> None:
    args = ["node", str(ROOT / "tools/check_recipes.cjs")]
    if include_core:
        args.append("--core")
    if include_entropy:
        args.append("--entropy")
    if include_world_fuel:
        args.append("--world-fuel")
    if include_journey:
        args.append("--journey")
    proc = subprocess.run(args,
                          check=True, capture_output=True, text=True, encoding="utf-8")
    data = json.loads(proc.stdout)
    validate_recipe_overrides(data["recipeOverrides"])
    records = data["recipes"]
    ids = [entry["id"] for entry in records]
    actual = {record["id"]: record["recipe"] for record in records}
    require(len(ids) == len(set(ids)), "Duplicate custom recipe ID")
    for entry in records:
        recipe = entry["recipe"]
        require(entry["id"].startswith(("skypack:", "skycore:ch01/", "skycore:entropy/")), "Unexpected recipe namespace")
        if recipe["type"] == "minecraft:crafting_shaped":
            pattern = recipe["pattern"]
            require(1 <= len(pattern) <= 3 and len({len(row) for row in pattern}) == 1,
                    f"Invalid pattern in {entry['id']}")
            require(1 <= len(pattern[0]) <= 3, f"Invalid pattern width in {entry['id']}")
            symbols = set("".join(pattern)) - {" "}
            require(symbols == set(recipe["key"]), f"Unused/missing pattern key in {entry['id']}")
            ingredients = list(recipe["key"].values())
        elif recipe["type"] == "skycore:stone_processing":
            require(1 <= len(recipe["inputs"]) <= 4, "Invalid core input slot count")
            require(1 <= len(recipe["results"]) <= 2, "Invalid core output slot count")
            require(recipe["duration_ticks"] > 0, "Invalid core recipe duration")
            stacks = recipe["inputs"] + ([recipe["fuel"]] if "fuel" in recipe else [])
            require(all(1 <= s["count"] <= 64 for s in stacks), "Invalid counted core ingredient")
            ingredients = [s["ingredient"] for s in stacks]
        elif recipe["type"] == "skycore:germination":
            require(recipe["tree"] == "minecraft:oak", "Unsupported v1 tree preset")
            require(recipe["soil"] == "skycore:mineral_soil", "Unexpected v1 germination substrate")
            require(recipe["seed"]["count"] == recipe["nourishment"]["count"] == 1,
                    "Germination must preserve the v1 one-item contract")
            require(recipe["duration_ticks"] > 0, "Invalid germination duration")
            ingredients = [recipe["seed"]["ingredient"], recipe["nourishment"]["ingredient"]]
        elif recipe["type"] == "minecraft:stonecutting":
            ingredients = [recipe["ingredient"]]
        else:
            ingredients = recipe["ingredients"]
        for ingredient in ingredients:
            if ingredient.get("type") == "neoforge:single":
                require(ingredient["fluid"] in {"minecraft:water", "minecraft:lava"}, "Unknown native fluid")
                require(isinstance(ingredient["amount"], int) and ingredient["amount"] > 0, "Invalid fluid amount")
            else:
                require(ingredient["item"] in known, f"Unknown recipe input {ingredient['item']}")
        results = recipe.get("results", [recipe.get("result")]) if recipe["type"] != "skycore:germination" else []
        if recipe["type"] == "skycore:germination":
            continue
        require(bool(results), f"No recipe output in {entry['id']}")
        for result in results:
            require(result["id"] in known, f"Unknown recipe output {result['id']}")
            require(isinstance(result.get("count", 1), int) and 1 <= result.get("count", 1) <= 64,
                    f"Invalid output count in {entry['id']}")
            require(0 < result.get("chance", 1) <= 1, f"Invalid output probability in {entry['id']}")
    by_output = {}
    for record in records:
        r = record["recipe"]
        for result in r.get("results", [r.get("result")]):
            if result is None:
                continue
            by_output.setdefault(result["id"], []).append(r)

    def inputs(recipe: dict) -> set[str]:
        return {i["item"] for i in recipe.get("ingredients", recipe.get("key", {}).values()) if "item" in i}

    for ore in ["minecraft:raw_iron", "minecraft:raw_copper", "create:raw_zinc"]:
        require(any(r["type"] == "minecraft:crafting_shapeless" for r in by_output[ore]),
                f"First metal {ore} requires an unavailable machine")
    for press in ["logic_processor_press", "calculation_processor_press", "engineering_processor_press", "silicon_press"]:
        require(all("ae2:inscriber" not in inputs(r) for r in by_output[f"ae2:{press}"]),
                "First AE press requires an existing inscriber")
    require(all("mekanism:basic_control_circuit" in inputs(r) for r in by_output["ae2:crafting_unit"]),
            "AE crafting has lost its electric-industry requirement")
    require(all("minecraft:moss_block" in inputs(r) for r in by_output["mekanism:metallurgic_infuser"]),
            "Metallurgic infuser has lost its climate/biology requirement")
    require(all("mekanism:alloy_infused" in inputs(r) for r in by_output["mysticalagriculture:inferium_seeds"]),
            "Initial resource seeds have lost their electrical requirement")
    require(all("mekanism:elite_control_circuit" in inputs(r) for r in by_output["occultism:golden_sacrificial_bowl"]),
            "Soul rituals have lost their late-industrial requirement")
    removals = {r["output"] for r in data["removals"] if "output" in r}
    for target in ["ae2:inscriber", "ae2:crafting_unit", "mekanism:metallurgic_infuser",
                   "mysticalagriculture:inferium_seeds", "occultism:golden_sacrificial_bowl"]:
        require(target in removals, f"Old recipes still allow bypass of {target}")
    if include_core:
        core = json.loads((ROOT / "docs/pack/skycore-chapter-1.v1.json").read_text(encoding="utf-8"))
        actual = {record["id"]: record["recipe"] for record in records}
        for record in core["recipe_examples"]:
            require(actual.get(record["id"]) == record["json"], f"Core contract changed: {record['id']}")
    if include_entropy:
        entropy = json.loads((ROOT / "docs/pack/skycore-entropy-shelter.v1.json").read_text(encoding="utf-8"))
        for record in entropy["recipes"]["recipe_examples"]:
            require(actual.get(record["id"]) == record["json"], f"Entropy contract changed: {record['id']}")
    else:
        require(not any(i.startswith("skycore:entropy/") for i in ids), "Entropy recipes leaked into old/absent core")
    for enabled, filename in [(include_world_fuel, "world-fuel-cycle.json"), (include_journey, "journey-content.json")]:
        content = json.loads((ROOT / "docs/pack" / filename).read_text(encoding="utf-8"))
        recipes = world_fuel_recipes(content) if filename == "world-fuel-cycle.json" else content["recipes"]
        for record in recipes:
            require((actual.get(record["id"]) == record["json"]) if enabled else record["id"] not in ids,
                    f"Content guard/recipe mismatch: {record['id']}")
    mode = "journey core" if include_journey else ("world-fuel core" if include_world_fuel else ("entropy core" if include_entropy else ("legacy core" if include_core else "core absent")))
    print(f"Recipes: {len(records)} definitions ({mode}); inputs and bootstrap prerequisites valid")


def main() -> int:
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--core-jar", type=Path, help="Also validate an uninstalled candidate's item assets")
        args = parser.parse_args()
        spec = json.loads(SPEC.read_text(encoding="utf-8"))
        files = build_files(spec)
        for path, expected in files.items():
            require(path.is_file() and path.read_text(encoding="utf-8") == expected,
                    f"Generated file missing or stale: {path.relative_to(ROOT)}")
        known = item_assets(args.core_jar)
        require("minecraft:stone" in known, "Minecraft 1.21.1 item assets unavailable for validation")
        validate_quests(spec, files, known)
        validate_recipes(known)
        core = json.loads((ROOT / "docs/pack/skycore-chapter-1.v1.json").read_text(encoding="utf-8"))
        expected = set(core["registry"]["items_only"] + core["registry"]["blocks_with_same_id_items"])
        validate_recipes(known | expected, include_core=True)
        entropy = json.loads((ROOT / "docs/pack/skycore-entropy-shelter.v1.json").read_text(encoding="utf-8"))
        expected.update(entropy["registry"]["items_only"] + entropy["registry"]["blocks_with_same_id_items"])
        validate_recipes(known | expected, include_core=True, include_entropy=True)
        cycle = json.loads((ROOT / "docs/pack/world-fuel-cycle.json").read_text(encoding="utf-8"))
        expected.update(cycle["information"])
        validate_recipes(known | expected, True, True, True)
        journey = json.loads((ROOT / "docs/pack/journey-content.json").read_text(encoding="utf-8"))
        expected.update(journey["registry"])
        validate_recipes(known | expected, True, True, True, True)
        print("Static checks passed. Native recipe execution and server behavior still require in-game validation.")
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
