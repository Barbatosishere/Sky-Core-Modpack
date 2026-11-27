"""Quarantine identified incompatible optional bridges without deleting their bytes."""

from __future__ import annotations

import hashlib
import argparse
import json
from pathlib import Path
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "minecraft"
NAME = "anvilcraft_kubejs-neoforge-1.21.1-1.0.0+build.8.jar"
EXPECTED = "1b5ea7e6e73e2e3ab0e8addc42b40ef1f97a1f69e677c63a258acf3497c9b6e0"
SOURCE = GAME / "mods" / NAME
ARCHIVE = GAME / "mods-disabled" / NAME


def main() -> None:
    # Resolve and check both absolute targets before any move on Windows.
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--transducers', action='store_true', help='Archive the 0.1-beta add-on using the removed ConfigManager API')
    selection.add_argument('--appliedas', action='store_true', help='Archive Applied Astralsorcery 0.5.0 with incompatible altar recipe mixins')
    args = parser.parse_args()
    name = 'anvilcrafttransducers-neoforge-0.1-beta.jar' if args.transducers else NAME
    mod_id = 'anvilcrafttransducers' if args.transducers else 'anvilcraft_kubejs'
    expected = '363cef93ab6855b798591b2e5698b112bf980e2d7fa52552e306a539a5ca4104' if args.transducers else EXPECTED
    if args.appliedas:
        name, mod_id = 'appliedas-0.5.0.jar', 'appliedas'
        expected = '5d666d554d9323b4f335f53e772c96757b723362239ca03bcb461b0c9d0318c6'
    game = GAME.resolve(strict=True)
    source = (GAME / 'mods' / name).resolve()
    archive = (GAME / 'mods-disabled' / name).resolve()
    if not source.is_relative_to(game / "mods") or not archive.is_relative_to(game / "mods-disabled"):
        raise ValueError("Compatibility repair targets must stay in the intended instance directories")
    if not source.exists():
        if archive.is_file() and hashlib.sha256(archive.read_bytes()).hexdigest() == expected:
            print("Legacy bridge already archived with its original SHA-256")
            return
        raise ValueError("Neither the expected installed bridge nor its verified archive exists")
    if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
        raise ValueError("Legacy bridge differs from the identified incompatible build")
    if archive.exists():
        raise FileExistsError("An archive already exists; refusing to overwrite")
    for path in source.parent.glob("*.jar"):
        if path == source:
            continue
        with zipfile.ZipFile(path) as jar:
            for metadata in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if metadata not in jar.namelist():
                    continue
                data = tomllib.loads(jar.read(metadata).decode("utf-8-sig"))
                dependencies = data.get("dependencies", {})
                groups = dependencies.values() if isinstance(dependencies, dict) else [dependencies]
                if any(d.get("modId") == mod_id for group in groups for d in group):
                    raise ValueError(f"Review bridge dependency before moving: {path.name}")
                break
    script_paths = list((GAME / "kubejs").rglob("*.js")) + list((GAME / "config/ftbquests").rglob("*.snbt"))
    for path in script_paths:
        text = path.read_text(encoding="utf-8")
        if mod_id in text or (not args.appliedas and ("recipes.anvilcraft" in text or "anvilcraft:" in text)):
            raise ValueError(f"Review optional bridge use before moving: {path}")
    archive.parent.mkdir(exist_ok=True)
    source.rename(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError("Archived bridge hash differs")
    receipt = {
        "schema_version": 1,
        "status": "legacy_bridge_archived",
        "reason": ("Applied Astralsorcery 0.5.0 altar mixin expects java.util.Map but Astral Sorcery 2.0.3.59 uses java.util.Set; its altar recipes also use an obsolete schema" if args.appliedas else
                   "AnvilCraftTransducers 0.1-beta fails mod construction with NoClassDefFoundError dev/anvilcraft/lib/config/ConfigManager against AnvilCraft 1.6 / AnvilLib 2" if args.transducers else
                   "anvilcraft_kubejs requires anvilcraft [1.5.0,1.5.9999), installed anvilcraft is 1.6.0+snapshot.2906"),
        "from": source.relative_to(ROOT).as_posix(),
        "to": archive.relative_to(ROOT).as_posix(),
        "sha256": expected,
        "other_declared_dependents": [],
        "pack_scripts_using_legacy_bridge": [],
        "rollback": "Move the archived JAR back only after selecting a compatible parent mod/bridge combination; otherwise the original failure returns.",
        "native_1_6_plugin_declared": "dev.dubhe.anvilcraft.integration.kubejs.AnvilCraftKubeJsPlugin",
        "native_plugin_behavior_verified": False,
    }
    if args.transducers or args.appliedas:
        receipt.pop('native_1_6_plugin_declared')
        receipt.pop('native_plugin_behavior_verified')
    receipt_path = ROOT / 'docs/pack/compatibility-repairs.json'
    prior = json.loads(receipt_path.read_text(encoding='utf-8')) if receipt_path.exists() else {}
    entries = prior.get('repairs', [prior] if prior else [])
    entries = [entry for entry in entries if entry.get('from') != receipt['from']] + [receipt]
    prior.update({'schema_version': 2, 'repairs': entries})
    receipt_path.write_text(json.dumps(prior, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Archived {name}; original bytes and SHA-256 preserved")


if __name__ == "__main__":
    main()
