"""Prepare and statically check the isolated backup-exclusion candidate."""

import argparse
import contextlib
import csv
from datetime import datetime, timezone
import difflib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess

from client_setup import write_json
from verify import compare, hash_paths, installed_jars, read_json, sha256, verify


def tree_hashes(directory):
    return {path.relative_to(directory).as_posix(): sha256(path)
            for path in sorted(directory.rglob('*')) if path.is_file()}


def prepare(root):
    qa = root / 'perf-qa-20261125'
    output = qa / 'pack-candidate'
    baseline = read_json(Path(__file__).with_name('baseline.json'))
    java_home = Path(os.environ['APPDATA']) / baseline['java_home_under_appdata']
    compiler = Path(shutil.which('javac'))
    javap = Path(shutil.which('javap'))
    sources = {
        'client': (qa / 'client-template', qa / 'client-template.sha256.json'),
        'server': (qa / 'server-baseline-v2/template',
                   qa / 'server-baseline-v2/server-template.sha256.json'),
    }
    if output.exists():
        raise FileExistsError(f'Candidate output already exists: {output}')
    required = sum(path.stat().st_size for source, _ in sources.values()
                   for path in source.rglob('*') if path.is_file())
    free_before = shutil.disk_usage(root).free
    if free_before < required + 500 * 1024 * 1024:
        raise ValueError(f'Insufficient disk space: free={free_before}, copy={required}')
    verification = io.StringIO()
    with contextlib.redirect_stdout(verification):
        verify(root, java_home)
        for side, (source, index) in sources.items():
            compare(f'{side} source template', read_json(index), tree_hashes(source))
    output.mkdir()
    (output / 'baseline-verification.txt').write_text(verification.getvalue(), encoding='utf-8')
    source_config = root / 'minecraft/config/ftbbackups2.json'
    before = source_config.read_bytes()
    old_line = b'"excluded": []'
    new_line = b'"excluded": ["*.neoforge-tmp"]'
    if before.count(old_line) != 1:
        raise ValueError('Unexpected baseline exclusion field')
    after = before.replace(old_line, new_line)
    for name, content in [('overlay', after), ('rollback', before)]:
        target = output / name / 'minecraft/config/ftbbackups2.json'
        target.parent.mkdir(parents=True)
        target.write_bytes(content)
    patch = ''.join(difflib.unified_diff(
        before.decode('utf-8').splitlines(keepends=True),
        after.decode('utf-8').splitlines(keepends=True),
        fromfile='a/minecraft/config/ftbbackups2.json',
        tofile='b/minecraft/config/ftbbackups2.json'))
    (output / 'candidate.patch').write_bytes(patch.encode('utf-8'))
    with (root / baseline['mods_manifest']).open(encoding='utf-8-sig', newline='') as stream:
        mods = list(csv.DictReader(stream))
    side_results = {}
    for side, (source, index) in sources.items():
        destination = output / side
        shutil.copytree(source, destination)
        game = destination / 'minecraft' if side == 'client' else destination
        config = game / 'config/ftbbackups2.json'
        if config.read_bytes() != before:
            raise ValueError(f'{side} template config drift')
        config.write_bytes(after)
        expected = read_json(index)
        config_name = config.relative_to(destination).as_posix()
        expected[config_name] = sha256(config)
        actual = tree_hashes(destination)
        compare(f'{side} candidate template', expected, actual)
        expected_mods = {row['file']: row['sha256'] for row in mods if row[side] == '1'}
        actual_mods = installed_jars(game)
        compare(f'{side} candidate JARs', expected_mods, actual_mods)
        write_json(output / f'{side}.sha256.json', actual)
        side_results[side] = {
            'template': destination.relative_to(root).as_posix(),
            'files': len(actual), 'jars': len(actual_mods), 'changed_files': [config_name],
            'core_sha256': actual_mods[baseline['core']['file']],
        }
    check_candidate(root, output, baseline, sources, side_results, java_home,
                    compiler, javap, required, free_before)


def check_candidate(root, output, baseline, sources, side_results, java_home,
                    compiler, javap, required, free_before):
    java = java_home / 'bin/java.exe'
    source_config = root / 'minecraft/config/ftbbackups2.json'
    jar = root / 'minecraft/mods/ftbbackups2-neoforge-1.21-1.0.28.jar'
    library = sources['server'][0] / 'libraries/org/apache/logging/log4j/log4j-api/2.22.1/log4j-api-2.22.1.jar'
    for class_name in ['net.creeperhost.ftbbackups.utils.FileUtils',
                       'net.creeperhost.ftbbackups.config.Config',
                       'net.creeperhost.ftbbackups.config.ConfigData']:
        result = subprocess.run([str(javap), '-classpath', str(jar), '-p', '-c', class_name],
                                capture_output=True, text=True, check=True)
        (output / f'{class_name.rsplit(".", 1)[1]}.javap.txt').write_text(result.stdout, encoding='utf-8')
    classes = output / 'classes'
    classes.mkdir()
    classpath = os.pathsep.join([str(jar), str(library)])
    source = Path(__file__).with_name('BackupExclusionCheck.java')
    result = subprocess.run([str(compiler), '--release', '21', '-encoding', 'UTF-8', '-classpath', classpath,
                             '-d', str(classes), str(source)], capture_output=True, text=True)
    (output / 'compile.stdout.log').write_text(result.stdout, encoding='utf-8')
    (output / 'compile.stderr.log').write_text(result.stderr, encoding='utf-8')
    result.check_returncode()
    check_command = [str(java), '-classpath', os.pathsep.join([str(classes), classpath]),
                     'BackupExclusionCheck', str(output / 'rollback/minecraft/config/ftbbackups2.json'),
                     str(output / 'overlay/minecraft/config/ftbbackups2.json'), str(output / 'component-check')]
    result = subprocess.run(check_command, capture_output=True, text=True)
    (output / 'component-check.stdout.log').write_text(result.stdout, encoding='utf-8')
    (output / 'component-check.stderr.log').write_text(result.stderr, encoding='utf-8')
    result.check_returncode()
    component = json.loads(result.stdout)
    if component.get('passed') is not True:
        raise ValueError('Component verification did not pass')
    for side, (source, index) in sources.items():
        compare(f'{side} source after preparation', read_json(index), tree_hashes(source))
    compare('Live config after preparation', {'config': sha256(output / 'rollback/minecraft/config/ftbbackups2.json')},
            {'config': sha256(source_config)})
    report = {
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'status': 'static-passed-runtime-pending',
        'product_path': 'minecraft/config/ftbbackups2.json',
        'before_sha256': sha256(source_config),
        'after_sha256': sha256(output / 'overlay/minecraft/config/ftbbackups2.json'),
        'source_mods_manifest_sha256': sha256(root / baseline['mods_manifest']),
        'ftbbackups_jar_sha256': sha256(jar), 'sides': side_results,
        'component': component, 'component_command': check_command,
        'compiler': str(compiler),
        'compiler_version': subprocess.run([str(compiler), '-version'], capture_output=True, text=True,
                                           check=True).stdout.strip(),
        'java': str(java), 'java_files': hash_paths(java_home, baseline['java_files']),
        'copied_bytes': required, 'disk_free_before': free_before,
        'disk_free_after': shutil.disk_usage(root).free,
        'full_game_comparison_runs': 0,
    }
    report['source_files'] = {
        name: sha256(Path(__file__).with_name(name))
        for name in ['pack_candidate.py', 'BackupExclusionCheck.java']
    }
    write_json(output / 'static-validation.json', report)
    capture_diagnostics(root, output)
    write_json(output / 'evidence.sha256.json', tree_hashes(output))
    print(f'Candidate prepared: {output}')
    print(f'Config SHA-256: {report["after_sha256"]}')


def capture_diagnostics(root, output):
    server = root / 'perf-qa-20261125/server-baseline-v2'
    inputs = [server / 'server-audit.json', server / 'runs.csv',
              server / 'template/kubejs/server_scripts/98_perfticks.js',
              root / 'docs/pack/performance/98_perfticks.js',
              root / 'docs/pack/performance/client-baseline.md',
              root / 'minecraft/config/useless_mod-common.toml',
              root / 'minecraft/mods/useless_mod-1.21.1-2.4.6.9.jar']
    excerpts = {}
    names = ['server-empty-b1', 'server-empty-b2', 'server-empty-b3',
             'server-stone-enclosure-b1', 'server-stone-enclosure-b2', 'server-stone-enclosure-b3']
    for name in names:
        log = server / 'runs' / name / 'initial/latest.log'
        inputs.append(log)
        excerpts[log.relative_to(root).as_posix()] = [
            {'line': number, 'text': line}
            for number, line in enumerate(log.read_text(encoding='utf-8').splitlines(), 1)
            if any(token in line for token in ['Built alloy-furnace recipe catalog',
                                               'NoSuchFileException:', 'Failed to create backup'])
        ]
    for name in ['client-b2', 'client-b4', 'client-b6']:
        for suffix in ['save-threads-1.txt', 'save-threads-2.txt', 'latest.log', 'timing.json']:
            inputs.append(root / 'perf-qa-20261125/runs' / name / suffix)
    write_json(output / 'diagnostic-inputs.sha256.json', {
        path.relative_to(root).as_posix(): sha256(path) for path in inputs
    })
    write_json(output / 'diagnostic-excerpts.json', excerpts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    arguments = parser.parse_args()
    prepare(arguments.root.resolve())
