"""Restore independent Prism clients from the pinned performance fixture."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[3]
BASE = json.loads(Path(__file__).with_name('baseline.json').read_text(encoding='utf-8'))
QA = ROOT / 'perf-qa-20261125'
PRISM = QA / 'prism'
TEMPLATE = QA / 'client-template'
SOURCE = Path(os.environ['APPDATA']) / 'PrismLauncher'
JAVA = Path(os.environ['APPDATA']) / BASE['java_home_under_appdata']


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def manifest(directory, output):
    write_json(output, {path.relative_to(directory).as_posix(): digest(path)
                        for path in sorted(directory.rglob('*')) if path.is_file()})


def copy_locked(source, destination, files):
    for name, expected in files.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, target)
        if digest(target) != expected:
            raise ValueError(f'SHA-256 mismatch: {target}')


def build():
    TEMPLATE.mkdir(parents=True)
    payload = {name: expected for expected, name in
               (line.split(maxsplit=1) for line in (ROOT / BASE['payload_manifest']).read_text().splitlines())}
    with (ROOT / BASE['mods_manifest']).open(encoding='utf-8-sig', newline='') as stream:
        mods = {row['file']: row['sha256'] for row in csv.DictReader(stream) if row['client'] == '1'}
    assert len(mods) == BASE['counts']['client_jars']
    fixed = {name: expected for name, expected in BASE['files'].items()
             if name == 'mmc-pack.json' or name.startswith('minecraft/')}
    copy_locked(ROOT, TEMPLATE, payload | fixed | {f'minecraft/mods/{name}': sha for name, sha in mods.items()})
    config = ['[General]', 'ConfigVersion=1.3', 'InstanceType=OneSix', 'name=perf-qa',
              'OverrideJavaLocation=true', 'AutomaticJava=false', f'JavaPath={(JAVA / "bin/javaw.exe").as_posix()}',
              'OverrideMemory=true', 'MinMemAlloc=256', 'MaxMemAlloc=5888', 'OverrideJavaArgs=true',
              f'JvmArgs="{BASE["gc_jvm_arg"]}"', 'OverrideWindow=true', 'LaunchMaximized=false',
              'MinecraftWinWidth=1280', 'MinecraftWinHeight=800']
    (TEMPLATE / 'instance.cfg').write_text('\n'.join(config) + '\n', encoding='utf-8')
    write_json(QA / 'client-mods.json', mods)
    manifest(TEMPLATE, QA / 'client-template.sha256.json')
    PRISM.mkdir(exist_ok=True)
    for name in ('assets', 'libraries', 'meta', 'cache'):
        shutil.copytree(SOURCE / name, PRISM / name)
        manifest(PRISM / name, QA / f'prism-{name}.sha256.json')
    (PRISM / 'prismlauncher.cfg').write_text('[General]\nLanguage=en_US\nShowConsole=false\n'
                                          'QuitAfterGameStop=true\n', encoding='utf-8')


def prepare(run):
    instance = PRISM / 'instances' / run
    instance.mkdir(parents=True)
    copy_locked(TEMPLATE, instance, json.loads((QA / 'client-template.sha256.json').read_text()))
    index = json.loads((ROOT / BASE['world_index']).read_text(encoding='utf-8'))['files']
    copy_locked(ROOT / BASE['world'], instance / 'minecraft/saves/perf-qa', index)


def prepare_reopen(run):
    source = PRISM / 'instances' / run
    destination = source.with_name(f'{run}-reopen')
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns('logs', 'gc.log', 'session.lock', 'natives'))
    evidence = QA / f'{run}-saved-world.sha256.json'
    manifest(source / 'minecraft/saves/perf-qa', evidence)
    source_index = json.loads(evidence.read_text())
    for name, expected in source_index.items():
        if name == 'session.lock':
            continue
        if digest(destination / 'minecraft/saves/perf-qa' / name) != expected:
            raise ValueError(f'SHA-256 mismatch in reopened world: {name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action')
    parser.add_argument('--reopen-copy', action='store_true')
    args = parser.parse_args()
    if args.action == 'build':
        build()
    else:
        if not args.action.isascii() or not args.action.replace('-', '').isalnum():
            parser.error('run IDs must contain only ASCII letters, digits and hyphens')
        if args.reopen_copy:
            prepare_reopen(args.action)
        else:
            prepare(args.action)
