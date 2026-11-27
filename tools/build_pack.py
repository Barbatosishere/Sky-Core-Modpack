"""Build this instance's quest book, core recipes and team milestone bridge."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "minecraft"
SPEC = ROOT / "docs/pack/progression.json"


def quest_id(key: str) -> str:
    value = int.from_bytes(hashlib.sha256(f"skypack/{key}".encode()).digest()[:8], "big")
    return f"{value & 0x7FFF_FFFF_FFFF_FFFF:016X}"


def encoded(value: object) -> str:
    # JSON objects are also valid SNBT. Decimal positions deliberately use doubles.
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def world_fuel_recipes(cycle: dict) -> list[dict]:
    recipes = list(cycle["recipes"])
    for count, blocks in cycle["stonecutting"].items():
        for block in blocks:
            recipes.append({
                "id": f"skypack:world_fuel/cut_anti_entropy_stone/{block}",
                "json": {
                    "type": "minecraft:stonecutting",
                    "ingredient": {"item": "skycore:anti_entropy_stone"},
                    "result": {"id": f"minecraft:{block}", "count": int(count)},
                },
            })
    return recipes


def english_text(source: dict, field: str, key: str) -> object:
    value = source.get(f"{field}_en")
    if not value:
        raise ValueError(f"Missing {field}_en in {key}")
    if isinstance(source[field], list) and (not isinstance(value, list) or len(value) != len(source[field])):
        raise ValueError(f"{field}_en in {key} must have {len(source[field])} lines")
    return value


def build_files(spec: dict) -> dict[Path, str]:
    chapters = spec["chapters"]
    quests = {q["key"]: q for c in chapters for q in c["quests"]}
    if len(quests) != sum(len(c["quests"]) for c in chapters):
        raise ValueError("Duplicate quest key")
    files: dict[Path, str] = {}
    quest_dir = GAME / "config/ftbquests/quests"
    language = {}
    english = {}
    files[quest_dir / "chapter_groups.snbt"] = encoded({"chapter_groups": []})
    files[quest_dir / "data.snbt"] = encoded({
        "version": 13,
        "default_autoclaim_rewards": "disabled",
        "default_consume_items": False,
        "default_reward_team": True,
        "default_quest_shape": "square",
        "detection_delay": 20,
        "fallback_locale": "zh_cn",
        "progression_mode": "linear",
        "drop_loot_crates": False,
        "show_lock_icons": True,
    })
    for chapter_index, chapter in enumerate(chapters):
        chapter_key = chapter["key"]
        chapter_hex = quest_id(f"chapter/{chapter_key}")
        language[f"chapter.{chapter_hex}.title"] = chapter["title"]
        english[f"chapter.{chapter_hex}.title"] = english_text(chapter, "title", chapter_key)
        entries = []
        for index, source in enumerate(chapter["quests"]):
            key = source["key"]
            qid = quest_id(f"quest/{key}")
            language[f"quest.{qid}.title"] = source["title"]
            language[f"quest.{qid}.quest_desc"] = source["description"]
            english[f"quest.{qid}.title"] = english_text(source, "title", key)
            english[f"quest.{qid}.quest_desc"] = english_text(source, "description", key)
            tasks = []
            for item_index, (item, count) in enumerate(source.get("items", [])):
                tasks.append({
                    "id": quest_id(f"task/{key}/item/{item_index}"),
                    "type": "item",
                    "item": {"id": item, "count": 1},
                    "count": count,
                    "consume_items": False,
                })
            if "milestone" in source:
                tasks.append({
                    "id": quest_id(f"task/{key}/milestone"),
                    "type": "custom",
                })
            if "entropy_evidence" in source:
                tasks.append({
                    "id": quest_id(f"task/{key}/entropy_evidence"),
                    "type": "custom",
                })
            if source.get("checkmark"):
                tasks.append({"id": quest_id(f"task/{key}/guide"), "type": "checkmark"})
            if not tasks:
                raise ValueError(f"Quest {key} has no tasks")
            dependencies = source.get("deps", [])
            for dependency in dependencies:
                if dependency not in quests:
                    raise ValueError(f"Unknown dependency {dependency!r} in {key}")
            x_position, y_position = source.get("position", (index * 2, 2 if source.get("optional") else 0))
            entry = {
                "id": qid,
                "icon": {"id": source["icon"], "count": 1},
                "x": float(x_position),
                "y": float(y_position),
                "tasks": tasks,
                "rewards": [],
                "dependencies": [quest_id(f"quest/{d}") for d in dependencies],
            }
            if source.get("optional"):
                entry["optional"] = True
            entries.append(entry)
        files[quest_dir / f"chapters/{chapter_key}.snbt"] = encoded({
            "id": chapter_hex,
            "filename": chapter_key,
            "order_index": chapter_index,
            "icon": {"id": chapter["icon"], "count": 1},
            "default_quest_shape": "square",
            "quests": entries,
        })
    files[quest_dir / "lang/zh_cn.snbt"] = encoded(language)
    files[quest_dir / "lang/en_us.snbt"] = encoded(english)
    files[GAME / "kubejs/data/skypack/tags/item/trade_basic.json"] = encoded({
        "replace": False,
        "values": [
            "minecraft:cobblestone", "minecraft:stone", "minecraft:granite",
            "minecraft:diorite", "minecraft:andesite", "minecraft:oak_planks",
            "minecraft:glass",
        ],
    })
    bridge = json.loads((ROOT / "docs/pack/milestone-mapping.json").read_text(encoding="utf-8"))
    files[ROOT / "docs/pack/core-contract.json"] = encoded({
        "contract_version": 1,
        "status": "runtime_mapped_verification_in_installation_receipt",
        "game_directory": "minecraft",
        "display_owner": "pack_read_api_bridge",
        "display_task_type": "custom",
        "state_authority": "Sky Core",
        "milestones": [
            {
                "name": q["milestone"],
                "task_id": quest_id(f"task/{q['key']}/milestone"),
                "quest_key": q["key"],
                "title": q["title"],
                "description": q["description"],
                "source_core_milestone": bridge["mapping"][q["milestone"]],
            }
            for c in chapters for q in c["quests"] if "milestone" in q
        ],
        "entropy_evidence": [
            {
                "name": q["entropy_evidence"],
                "task_id": quest_id(f"task/{q['key']}/entropy_evidence"),
                "quest_key": q["key"],
                "source_core_evidence": bridge["entropy_evidence_mapping"][q["entropy_evidence"]],
            }
            for q in quests.values() if "entropy_evidence" in q
        ],
        "trade_candidate_tag": "skypack:trade_basic",
        "trade_requires_both_teams": {
            "minecraft:cobblestone": "world_fuel", "minecraft:stone": "world_fuel",
            "minecraft:granite": "world_fuel", "minecraft:diorite": "world_fuel",
            "minecraft:andesite": "world_fuel", "minecraft:oak_planks": "first_tree",
            "minecraft:glass": "first_tree",
        },
        "dimension_unlocks": {"nether": "first_thunder", "end": "cognitive_substrate"},
    })
    milestone_names = {q["milestone"] for q in quests.values() if "milestone" in q}
    if milestone_names != set(bridge["mapping"]):
        raise ValueError("Core milestone mapping does not cover the authored quests")
    bridge["task_ids"] = {q["milestone"]: quest_id(f"task/{q['key']}/milestone")
                          for q in quests.values() if "milestone" in q}
    evidence_names = {q["entropy_evidence"] for q in quests.values() if "entropy_evidence" in q}
    if evidence_names != set(bridge["entropy_evidence_mapping"]):
        raise ValueError("Entropy evidence mapping does not cover the authored quests")
    bridge["entropy_task_ids"] = {
        q["entropy_evidence"]: quest_id(f"task/{q['key']}/entropy_evidence")
        for q in quests.values() if "entropy_evidence" in q
    }
    files[GAME / "kubejs/server_scripts/skypack/20_milestone_bridge.js"] = (
        (ROOT / "tools/milestone_bridge.js.in").read_text(encoding="utf-8")
        .replace("__MAPPING__", json.dumps(bridge, ensure_ascii=False, indent=2))
    )
    core = json.loads((ROOT / "docs/pack/skycore-chapter-1.v1.json").read_text(encoding="utf-8"))
    extra = json.loads((ROOT / "docs/pack/chapter-1-additions.json").read_text(encoding="utf-8"))
    recipe_records = core["recipe_examples"] + extra
    files[GAME / "kubejs/server_scripts/skypack/00_core_chapter_1.js"] = (
        "// Generated by tools/build_pack.py from the agreed Sky Core v1 contract.\n"
        "ServerEvents.recipes(function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) {\n"
        "    console.warn('[skypack] Sky Core is absent; chapter 1 recipes are inactive.');\n"
        "    return;\n"
        "  }\n"
        "  var recipes = " + json.dumps(recipe_records, ensure_ascii=False, indent=2) + ";\n"
        "  recipes.forEach(function (record) { event.custom(record.json).id(record.id); });\n"
        "});\n"
    )
    entropy = json.loads((ROOT / "docs/pack/skycore-entropy-shelter.v1.json").read_text(encoding="utf-8"))
    registry = entropy["registry"]["items_only"] + entropy["registry"]["blocks_with_same_id_items"]
    files[GAME / "kubejs/server_scripts/skypack/01_entropy_shelter.js"] = (
        "// Generated by tools/build_pack.py from the entropy contract.\n"
        "ServerEvents.recipes(function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var required = " + json.dumps(registry) + ";\n"
        "  if (!required.every(function (id) { return Item.exists(id); })) {\n"
        "    console.warn('[skypack] Entropy registry unavailable; new recipes skipped, chapter 1 retained.');\n"
        "    return;\n"
        "  }\n"
        "  var recipes = " + json.dumps(entropy["recipes"]["recipe_examples"], ensure_ascii=False, indent=2) + ";\n"
        "  recipes.forEach(function (record) { event.custom(record.json).id(record.id); });\n"
        "});\n"
    )
    information = json.loads((ROOT / "docs/pack/entropy-information.json").read_text(encoding="utf-8"))
    files[GAME / "kubejs/client_scripts/10_entropy_information.js"] = (
        "// Generated by tools/build_pack.py; values describe contract defaults.\n"
        "RecipeViewerEvents.addInformation('item', function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var information = " + json.dumps(information, ensure_ascii=False, indent=2) + ";\n"
        "  Object.keys(information).forEach(function (id) {\n"
        "    if (Item.exists(id)) event.add(id, information[id]);\n"
        "  });\n"
        "});\n"
    )
    cycle = json.loads((ROOT / "docs/pack/world-fuel-cycle.json").read_text(encoding="utf-8"))
    files[GAME / "kubejs/server_scripts/skypack/02_world_fuel_cycle.js"] = (
        "// Generated by tools/build_pack.py from the world fuel cycle specification.\n"
        "ServerEvents.recipes(function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var required = " + json.dumps([*cycle["information"], "skycore:anti_entropy_stone"]) + ";\n"
        "  if (!required.every(function (id) { return Item.exists(id); })) return;\n"
        "  var recipes = " + json.dumps(world_fuel_recipes(cycle), ensure_ascii=False, indent=2) + ";\n"
        "  recipes.forEach(function (record) {\n"
        "    if (!record.requires_mod || Platform.isLoaded(record.requires_mod)) event.custom(record.json).id(record.id);\n"
        "  });\n"
        "});\n"
    )
    files[GAME / "kubejs/client_scripts/11_world_fuel_cycle_information.js"] = (
        "// Generated by tools/build_pack.py from the world fuel cycle specification.\n"
        "RecipeViewerEvents.addInformation('item', function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var information = " + json.dumps(cycle["information"], ensure_ascii=False, indent=2) + ";\n"
        "  Object.keys(information).forEach(function (id) {\n"
        "    if (Item.exists(id)) event.add(id, information[id]);\n"
        "  });\n"
        "});\n"
    )
    journey = json.loads((ROOT / "docs/pack/journey-content.json").read_text(encoding="utf-8"))
    files[GAME / "kubejs/server_scripts/skypack/03_journey.js"] = (
        "// Generated by tools/build_pack.py; Sky Core 0.2.0 journey content.\n"
        "ServerEvents.recipes(function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var required = " + json.dumps(journey["registry"]) + ";\n"
        "  if (!required.every(function (id) { return Item.exists(id); })) return;\n"
        "  var recipes = " + json.dumps(journey["recipes"], ensure_ascii=False, indent=2) + ";\n"
        "  recipes.forEach(function (record) { event.custom(record.json).id(record.id); });\n"
        "});\n"
    )
    files[GAME / "kubejs/client_scripts/12_journey_information.js"] = (
        "// Generated by tools/build_pack.py; Sky Core 0.2.0 journey guide.\n"
        "RecipeViewerEvents.addInformation('item', function (event) {\n"
        "  if (!Platform.isLoaded('skycore')) return;\n"
        "  var information = " + json.dumps(journey["information"], ensure_ascii=False, indent=2) + ";\n"
        "  Object.keys(information).forEach(function (id) {\n"
        "    if (Item.exists(id)) event.add(id, information[id]);\n"
        "  });\n"
        "});\n"
    )
    files[GAME / "defaultconfigs/skycore-server.toml"] = (
        "# Reference template from the entropy contract; NeoForge 21.1.265 uses config/ and optional world serverconfig/ overrides.\n"
        "# Keep naturalDimensions empty until backup, QA and per-team initialization.\n"
        "[entropy]\n" + "".join(f"{key} = {json.dumps(value)}\n" for key, value in entropy["config"]["defaults"].items())
    )
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check without writing files")
    args = parser.parse_args()
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    files = build_files(spec)
    stale = []
    for path, content in files.items():
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        if args.check:
            stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
    if stale:
        print("Generated files differ:\n" + "\n".join(stale))
        return 1
    print(f"{'Checked' if args.check else 'Built'} {len(files)} quest/data files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
