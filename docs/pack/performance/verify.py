import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def compare(label, expected, actual):
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(name for name in expected.keys() & actual.keys() if expected[name] != actual[name])
    if missing or extra or changed:
        raise ValueError(f'{label}: missing={missing}, extra={extra}, changed={changed}')
    print(f'{label}: {len(actual)} matched')


def hash_paths(root, paths):
    return {name: sha256(root / name) for name in paths}


def installed_jars(game):
    return {
        path.name: sha256(path) for path in (game / 'mods').iterdir()
        if path.is_file() and path.suffix.lower() == '.jar'
    }


def verify(root, java_home):
    manifest = read_json(Path(__file__).with_name('baseline.json'))
    counts = manifest['counts']
    compare('Pinned files', manifest['files'], hash_paths(root, manifest['files']))
    compare('Java runtime', manifest['java_files'], hash_paths(java_home, manifest['java_files']))
    with (root / manifest['mods_manifest']).open(encoding='utf-8-sig', newline='') as stream:
        mods = list(csv.DictReader(stream))
    sides = {
        side: {row['file']: row['sha256'] for row in mods if row[side] == '1'}
        for side in ('client', 'server')
    }
    core = manifest['core']
    for side, expected in sides.items():
        if len(expected) != counts[f'{side}_jars'] or expected.get(core['file']) != core['sha256']:
            raise ValueError(f'Invalid {side} mod manifest')
    compare('Current client JARs', sides['client'], installed_jars(root / manifest['client_game']))

    payload = {}
    for line in (root / manifest['payload_manifest']).read_text(encoding='utf-8-sig').splitlines():
        digest, name = line.split('  ', 1)
        payload[name] = digest
    if len(payload) != counts['payload_files']:
        raise ValueError('Invalid payload manifest count')
    compare('Current client payload', payload, hash_paths(root, payload))
    with ZipFile(root / manifest['pack_zip']) as pack:
        compare('Fixed ZIP payload', payload, {
            name: hashlib.sha256(pack.read(name)).hexdigest() for name in payload
        })

    world = root / manifest['world']
    world_index = read_json(root / manifest['world_index'])
    if len(world_index['files']) != counts['world_files']:
        raise ValueError('Invalid world index count')
    actual_world = {}
    for path in world.rglob('*'):
        relative_path = path.relative_to(world).as_posix()
        if path.is_file() and relative_path not in manifest['world_excludes']:
            actual_world[relative_path] = sha256(path)
    compare('QA world', world_index['files'], actual_world)

    previous_deltas = None
    for archive_run in manifest['archive_runs']:
        archive = root / archive_run
        deployment = read_json(archive / 'deployment.json')
        compare(f'{archive.name} deployment payload', payload, deployment['snapshot_payload'])
        if (deployment['candidate']['sha256'] != core['sha256'] or
                deployment['pack_sha256'] != manifest['files'][manifest['pack_zip']]):
            raise ValueError(f'Unexpected Core or pack ZIP in {archive.name}')
        for side, expected in sides.items():
            compare(f'{archive.name} declared {side}', expected, {
                row['file']: row['sha256'] for row in deployment[side]
            })
        server = archive / 'runtime/server'
        compare(f'{archive.name} server JARs', sides['server'], installed_jars(server))
        archived_payload = {name: sha256(server / name.removeprefix('minecraft/')) for name in payload}
        deltas = {name: digest for name, digest in archived_payload.items() if digest != payload[name]}
        if len(deltas) != counts['archive_server_runtime_deltas'] or (
            previous_deltas is not None and deltas.keys() != previous_deltas.keys()
        ):
            raise ValueError(f'Unexpected deployed server payload drift in {archive.name}')
        print(f'{archive.name} server payload: {len(payload) - len(deltas)} matched, {len(deltas)} runtime deltas')
        previous_deltas = deltas
    for name in sorted(previous_deltas):
        print(f'  {name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Verify the locked local pack baseline and QA archive.')
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--java-home', type=Path)
    args = parser.parse_args()
    default_java = read_json(Path(__file__).with_name('baseline.json'))['java_home_under_appdata']
    verify(args.root, args.java_home or Path(os.environ['APPDATA']) / default_java)
