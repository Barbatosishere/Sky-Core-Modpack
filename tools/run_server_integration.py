"""Test the existing instance's server-side content, scripts and quests using its release JARs.

Client-only JARs remain untouched in the instance. Only this QA classpath omits
cataloged server-unsupported components. No Prism instance or QA JAR is created.
"""
from __future__ import annotations

from datetime import datetime, timezone
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CORE = Path("E:/mods/Sky Core")
PACK = ROOT / "minecraft"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--legacy-core", action="store_true", help="Check old-core compatibility only; never counts as entropy runtime acceptance")
    modes.add_argument("--hazards-only", action="store_true", help="Run only the two supplemental full-pack blast/default-budget tests")
    args = parser.parse_args()
    if not args.legacy_core:
        candidates = list((PACK / "mods").glob("skycore-*.jar"))
        if len(candidates) != 1:
            raise ValueError("Install exactly one reviewed entropy release before entropy integration QA")
        with zipfile.ZipFile(candidates[0]) as jar:
            if "assets/skycore/models/item/world_fuel.json" not in jar.namelist():
                raise ValueError("Installed core is legacy. Use --legacy-core for compatibility QA, or wait for step 7 installation")
    spec = importlib.util.spec_from_file_location("core_smoke", CORE / "tools/run_fullpack_smoke.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    run = Path("D:/MC/skycore-build/pack-integration") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run.mkdir(parents=True, exist_ok=False)
    game = run / "game"
    game.mkdir()
    before = module.inventory(PACK)
    module.write_json(run / "original-before.json", before)
    for folder in ("config", "kubejs", "defaultconfigs", "coremods"):
        if (PACK / folder).is_dir():
            shutil.copytree(PACK / folder, game / folder)
    for relative, expected in before.items():
        if relative.startswith(("config/", "kubejs/")):
            import hashlib
            if hashlib.sha256((game / relative).read_bytes()).hexdigest() != expected["sha256"]:
                raise ValueError(f"Snapshot changed: {relative}")
    resources = run / "qa-resources"
    (resources / "META-INF").mkdir(parents=True)
    (resources / "META-INF/neoforge.mods.toml").write_text(
        'modLoader="javafml"\nloaderVersion="[4,)"\nlicense="MIT"\n'
        '[[mods]]\nmodId="skypack_smoke"\nversion="0.1.0"\ndisplayName="Pack Integration QA"\n'
        '[[mixins]]\nconfig="skypack_smoke.mixins.json"\n', encoding="utf-8")
    module.write_json(resources / "pack.mcmeta", {"pack": {"pack_format": 48, "description": "Server integration QA only"}})
    module.write_json(resources / "skypack_smoke.mixins.json", {
        "required": True, "minVersion": "0.8", "package": "dev.skypack.smoke.mixin", "compatibilityLevel": "JAVA_21",
        "mixins": ["GameTestDiscoveryMixin", "DedicatedGameTestMixin"], "injectors": {"defaultRequire": 1}})
    structure = resources / "data/skypack_smoke/structure/empty.nbt"
    structure.parent.mkdir(parents=True)
    shutil.copyfile(CORE / "src/gameTest/resources/data/skycore/structure/empty.nbt", structure)
    recipe_command = ["node", str(ROOT / "tools/check_recipes.cjs"), "--core"]
    if not args.legacy_core:
        recipe_command.append("--entropy")
    recipes = json.loads(subprocess.run(recipe_command,
                                      check=True, capture_output=True, text=True, encoding="utf-8").stdout)
    contract = json.loads((ROOT / "docs/pack/core-contract.json").read_text(encoding="utf-8"))
    progression = json.loads((ROOT / "docs/pack/progression.json").read_text(encoding="utf-8"))
    fixture = {"recipe_ids": [r["id"] for r in recipes["recipes"]],
               "entropy_enabled": not args.legacy_core,
               "quest_count": sum(len(c["quests"]) for c in progression["chapters"]),
               "task_ids": {m["name"]: m["task_id"] for m in contract["milestones"] + contract["entropy_evidence"]}}
    module.write_json(resources / "data/skypack_smoke/fixture.json", fixture)
    classification = json.loads((ROOT / "docs/pack/client-only-mods.json").read_text(encoding="utf-8"))
    import hashlib
    candidates = {r["file"] for r in classification["classified"] if r["server_side"] == "unsupported"
                  and (PACK / "mods" / r["file"]).is_file()
                  and hashlib.sha512((PACK / "mods" / r["file"]).read_bytes()).hexdigest() == r["sha512"]}
    inventory = json.loads((ROOT / "docs/pack/mod-inventory.json").read_text(encoding="utf-8"))["mods"]
    providers = {mod["id"]: entry["file"] for entry in inventory for mod in entry["mods"]}
    # Retain libraries required on BOTH/SERVER by kept content mods, even if their catalog says client-only.
    while True:
        restored = set()
        for entry in inventory:
            if entry["file"] in candidates:
                continue
            for dependencies in entry["dependencies"].values():
                for dependency in dependencies:
                    kind = dependency.get("type", "required" if dependency.get("mandatory", True) else "optional")
                    provider = providers.get(dependency["modId"])
                    if kind == "required" and dependency.get("side", "BOTH") != "CLIENT" and provider in candidates:
                        restored.add(provider)
        if not restored:
            break
        candidates -= restored
    excluded = sorted(candidates)
    exclusions = run / "excluded-client-mods.txt"
    exclusions.write_text("\n".join(excluded) + "\n", encoding="utf-8")
    command = [str(CORE / "gradlew.bat"), "--console=plain", "-Pfullpack_smoke=true",
               f"-Ppack_legacy_core={str(args.legacy_core).lower()}",
               f"-Ppack_hazards_only={str(args.hazards_only).lower()}",
               f"-Ppack_minecraft_dir={PACK.as_posix()}", f"-Pfullpack_smoke_dir={game.as_posix()}",
               f"-Ppack_integration_sources={(ROOT / 'tools/integration').as_posix()}",
               f"-Ppack_integration_resources={resources.as_posix()}",
               f"-Ppack_integration_exclusions={exclusions.as_posix()}",
               "--init-script", str(ROOT / "tools/server-integration.init.gradle"), "runFullPackSmokeServer"]
    module.write_json(run / "launch.json", {"command": command, "project": str(CORE), "original_game": str(PACK),
                      "excluded_client_jars": excluded, "scope": "server-content projection, not full graphical client"})
    print(f"Evidence directory: {run}", flush=True)
    print(f"Excluded only from QA classpath: {len(excluded)} client components (see launch.json)", flush=True)
    code = -1
    try:
        with (run / "console.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=CORE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace")
            module.write_json(run / "process.json", {"launcher_pid": process.pid})
            for line in process.stdout:
                log.write(line)
                log.flush()
                if "/WARN]" not in line and "\tat " not in line and any(token in line for token in ("Task :", "FAILED", "FAILURE", "SKYPACK_", "Loaded 5/5", "Added 67 recipes", "with 0 errors", "Exception", "Caused by", "tests passed", "failed at", "GAME TESTS COMPLETE", "BUILD ", "error:")):
                    print(line.rstrip()[:1000], flush=True)
            code = process.wait()
    finally:
        after = module.inventory(PACK)
        module.write_json(run / "original-after.json", after)
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        output = (run / "console.log").read_text(encoding="utf-8")
        required = [] if args.hazards_only else ["SKYPACK_INTEGRATION_DATA_PASS", "SKYPACK_INTEGRATION_TEAM_PASS"]
        if not args.legacy_core and not args.hazards_only:
            required += ["SKYPACK_ENTROPY_PRODUCTION_PASS", "SKYPACK_ENTROPY_RANGES_PASS", "SKYPACK_ENTROPY_CLOCK_PASS"]
        if not args.legacy_core:
            required += ["SKYPACK_ENTROPY_BLAST_PASS", "SKYPACK_ENTROPY_BUDGET_PASS"]
        passed = code == 0 and not changed and all(marker in output for marker in required)
        module.write_json(run / "result.json", {"exit_code": code, "passed": passed, "original_changed_files": changed,
                          "entropy_runtime_acceptance": False,
                          "required_markers": required, "observed_markers": [m for m in required if m in output],
                          "mode": "legacy_core_compatibility" if args.legacy_core else ("entropy_blast_and_default_multidimension_budget" if args.hazards_only else "entropy_full_suite"),
                          "excluded_client_jars": excluded, "fixture_core_state": "controlled QA state for projection; real chain tested separately"})
        print(f"Exit {code}; behavior pass={passed}; original files changed={changed}", flush=True)
    return code if code else (0 if passed else 1)


if __name__ == "__main__":
    raise SystemExit(main())
