"""Prepare an external official-server QA snapshot for a specific immutable core JAR."""
from __future__ import annotations
import argparse, hashlib, json, os, secrets, shutil, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QA_ROOT = Path('D:/MC/skycore-build/pack-review-fixes').resolve()
BASE = Path('D:/MC/skycore-build/pack-mainline-0.2.0/production/game')
LIBRARIES = BASE / 'libraries'
EXCLUSIONS = ROOT / 'docs/pack/client-only-mods.json'

def digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def external(path: Path) -> Path:
    path = path.resolve()
    if path == QA_ROOT or not path.is_relative_to(QA_ROOT):
        raise ValueError('QA runtime must be a child of the external review-fixes directory')
    return path

def prepare(directory: Path, core: Path, port: int, rcon_port: int) -> None:
    directory = external(directory)
    if (directory / 'scope.json').exists():
        raise ValueError('An attempt already exists; create another directory to preserve its evidence')
    core = core.resolve()
    with zipfile.ZipFile(core) as jar:
        if 'dev/skycore/journey/JourneyWorlds.class' not in jar.namelist():
            raise ValueError('Candidate lacks journey runtime')
    game = directory / 'game'
    game.mkdir(parents=True, exist_ok=False)
    for name in ['config', 'kubejs', 'defaultconfigs', 'coremods']:
        source = ROOT / 'minecraft' / name
        if source.is_dir():
            shutil.copytree(source, game / name)
    shutil.copytree(LIBRARIES, game / 'libraries', copy_function=os.link)
    classification = json.loads(EXCLUSIONS.read_text(encoding='utf-8'))
    excluded = set(classification['test_only_exclusions'])
    (game / 'mods').mkdir()
    mods = []
    for source in sorted((ROOT / 'minecraft/mods').glob('*.jar')):
        if source.name in excluded or source.name.startswith('skycore-'):
            continue
        target = game / 'mods' / source.name
        shutil.copy2(source, target)
        mods.append({'name': source.name, 'sha256': digest(target)})
    shutil.copy2(core, game / 'mods' / core.name)
    # This is a copy of a previous external QA world with a valid 0.2.0 schema-1 ledger.
    # No file from the production instance's saves directory is used.
    world = game / 'worlds/review-fixes-qa'
    shutil.copytree(BASE / 'worlds/journey-qa', world)
    shutil.copy2(ROOT / 'minecraft/defaultconfigs/skycore-server.toml', world / 'serverconfig/skycore-server.toml')
    shutil.copy2(ROOT / 'minecraft/defaultconfigs/skycore-server.toml', game / 'config/skycore-server.toml')
    shutil.copy2(ROOT / 'tools/qa_server_readonly.js', game / 'kubejs/server_scripts/99_qa_readonly.js')
    password = secrets.token_hex(24)
    (directory / 'rcon-password.txt').write_text(password, encoding='ascii')
    (game / 'eula.txt').write_text('eula=true\n', encoding='ascii')
    (game / 'server.properties').write_text(
        f'server-ip=127.0.0.1\nserver-port={port}\nenable-rcon=true\nrcon.port={rcon_port}\nrcon.password={password}\n'
        'online-mode=false\nenforce-secure-profile=false\nallow-flight=true\n'
        'level-name=review-fixes-qa\nspawn-protection=0\nview-distance=2\nsimulation-distance=2\nmax-tick-time=120000\n', encoding='ascii')
    scope = {'kind': 'official production NeoForge server with optional external QA fixture mod',
             'original_instance': str(ROOT), 'game': str(game),
             'save_source': str(BASE / 'worlds/journey-qa'), 'formal_saves_used': False,
             'candidate': str(core), 'candidate_sha256': digest(core), 'candidate_bytes': core.stat().st_size,
             'minecraft': '1.21.1', 'neoforge': '21.1.265',
             'server_port': port, 'rcon_port': rcon_port, 'server_mods': mods,
             'excluded_client_jars': sorted(excluded),
             'baseline_ledger_sha256': digest(world / 'data/skycore_journey_worlds.dat')}
    (directory / 'scope.json').write_text(json.dumps(scope, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'directory': str(directory), 'core_sha256': scope['candidate_sha256'], 'server_jars': len(mods) + 1}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--port', type=int, default=25584)
    parser.add_argument('--rcon-port', type=int, default=25585)
    args = parser.parse_args()
    prepare(args.directory, args.core, args.port, args.rcon_port)
