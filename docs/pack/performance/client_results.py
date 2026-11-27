"""Validate recorded Prism inputs and write measured rows to the shared run CSV."""

import csv
import json
import re
import statistics
from pathlib import Path

from client_setup import BASE, PRISM, QA, ROOT, SOURCE, digest, write_json


RUNS = ('client-b1', 'client-b2', 'client-b3', 'client-b4', 'client-b5', 'client-b6')
EXCLUSIONS = {
    'client-b1': 'overlapping trial JVM and delayed foreground capture',
    'client-b3': 'JEI recipe probe selected a page arrow; raw timestamps retained',
    'client-b5': 'JEI search input did not return a recipe; raw timestamps retained',
}
LOCAL_JAR = re.compile(r'Found (?:mod|library|gamelibrary) file "([^"\r\n]+)" \[locator: \{mods folder locator at ([^}\r\n]+)\}')
TRANSFORMER = re.compile(r'\[([^\[\]\r\n]+\.jar)\]')
QA_UUID = '6771e4b5-2b06-3e77-9b72-d1154676d8f1'
PLAYER_UUID = re.compile(r'Sending Player Data to player literal\{SkyQaAlpha\} with UUID ([0-9a-f-]+)')
TIMINGS = {'startup_to_menu_ms': (1, 0), 'select_to_playable_ms': (3, 2),
           'select_to_jei_ms': (4, 2), 'playable_to_jei_ms': (4, 3)}


def verify_jars(run, output):
    game = PRISM / 'instances' / run / 'minecraft'
    log = (output / 'debug.log').read_text(encoding='utf-8', errors='replace')
    matches = LOCAL_JAR.findall(log)
    expected = json.loads((QA / 'client-mods.json').read_text())
    mods = (game / 'mods').resolve()
    actual = {name: digest(mods / name) for name, locator in matches if Path(locator).resolve() == mods}
    for line in log.splitlines():
        if 'Found additional transformation services from discovery services:' in line:
            for path in map(Path, TRANSFORMER.findall(line)):
                if path.parent.resolve() == mods:
                    actual[path.name] = digest(path)
    if actual != expected:
        raise ValueError(f'{run} discovered manifest differs from baseline')
    path = output / 'loaded-jars.json'
    write_json(path, dict(sorted(actual.items())))
    return path


def record_launch(run, output, launcher_log):
    marker = f'/perf-qa-{run}/natives '
    for line in reversed(launcher_log.splitlines()):
        if marker in line and line.endswith('org.prismlauncher.EntryPoint" (unknown:0)'):
            command = line.split('Debug: "', 1)[-1].removesuffix('" (unknown:0)')
            required = [*BASE['client_jvm'], BASE['gc_jvm_arg'], 'org.prismlauncher.EntryPoint']
            if any(token not in command for token in required):
                raise ValueError(f'{run} command does not match the fixed JVM settings')
            if re.search(r'(?i)access.?token|refresh.?token|password', command):
                raise ValueError(f'{run} launch command needs credential redaction')
            evidence = output / 'prism-jvm-args.txt'
            evidence.write_text(command + '\n', encoding='utf-8')
            classpath = command.split(' -cp ', 1)[1].rsplit(' org.prismlauncher.EntryPoint', 1)[0]
            library_hashes = json.loads((QA / 'prism-libraries.sha256.json').read_text())
            hashes = {}
            for entry in classpath.split(';'):
                path = Path(entry)
                sha = digest(path)
                if path.is_relative_to(SOURCE / 'libraries'):
                    relative = path.relative_to(SOURCE / 'libraries').as_posix()
                    if library_hashes[relative] != sha:
                        raise ValueError(f'Prism cached library changed: {relative}')
                hashes[entry] = sha
            write_json(output / 'classpath.sha256.json', hashes)
            return evidence
    raise ValueError(f'Could not resolve launch evidence for {run}')


def measurements(run, sequence, launcher_log):
    output = QA / 'runs' / run
    timing = json.loads((output / 'timing.json').read_text())
    events = [json.loads(line) for line in (output / 'events.jsonl').read_text().splitlines()]
    marked = {event['event']: event for event in events}
    with (output / 'frames.csv').open(newline='') as stream:
        frames = {int(row['frame']): (int(row['begin_ns']) + int(row['end_ns'])) // 2
                  for row in csv.DictReader(stream)}
    gaps = []
    for event in ('t1', 't3', 't4'):
        frame = marked[event]['frame']
        gaps.extend(frames[index + 1] - frames[index] for index in (frame - 1, frame)
                    if index in frames and index + 1 in frames)
    snapshot = digest(ROOT / BASE['world_index'])
    template = digest(QA / 'client-template.sha256.json')
    forced = timing.get('forced', 'forced-cleanup-after-timeout' in marked)
    identities = PLAYER_UUID.findall((output / 'latest.log').read_text(encoding='utf-8', errors='replace'))
    reason = EXCLUSIONS.get(run, '')
    if identities != [QA_UUID]:
        reason = (reason + '; ' if reason else '') + f'QA world identity mismatch: {identities}'
    if 'stone-recipe-unverified' in marked:
        reason = (reason + '; ' if reason else '') + 'stone recipe visual check did not match'
    result = {'block_id': 'client-baseline-20261125', 'sequence': sequence, 'run_id': run, 'side': 'client',
              'variant': 'baseline', 'workload': 'perf-qa', 'attempt': sequence,
              'valid': 'false' if reason else 'true', 'invalid_reason': reason,
              'started_utc': timing['started_utc'], 'game_pid': timing['pid'], 'snapshot_manifest_sha256': snapshot,
              'template_manifest_sha256': template, 'loaded_jars_manifest_sha256': digest(verify_jars(run, output)),
              'core_sha256': BASE['core']['sha256'], 'timing_uncertainty_ms': round(max(gaps, default=0) / 1e6, 1),
              'launch_args_evidence': record_launch(run, output, launcher_log).relative_to(ROOT).as_posix(),
              'host_evidence': (QA / 'host.json').relative_to(ROOT).as_posix(),
              'save_result': 'save screen timed out' if forced else 'returned to title',
              'exit_code': timing['exit_code'] if timing['exit_code'] != 259 else '',
              'notes': 'Forced termination after evidence capture' if forced else '',
              **{key: round((timing[f't{end}_ns'] - timing[f't{start}_ns']) / 1e6, 1)
                 for key, (end, start) in TIMINGS.items()},
              **{f't{index}_ns': timing[f't{index}_ns'] for index in range(5)}}
    for column, name in {'clock_evidence': 'events.jsonl', 'gc_evidence': 'gc.log', 'latest_log': 'latest.log',
                         'debug_log': 'debug.log', 'regression_evidence': 'stone-recipe.png'}.items():
        result[column] = (output / name).relative_to(ROOT).as_posix()
    if forced and (output / 'save-threads-1.txt').is_file():
        result['hotspots_evidence'] = (output / 'save-threads-1.txt').relative_to(ROOT).as_posix()
    reopen = QA / 'runs' / f'{run}-reopen'
    if (reopen / 'playable.png').is_file():
        reopen_log = reopen / 'latest.log'
        identities = (PLAYER_UUID.findall(reopen_log.read_text(encoding='utf-8', errors='replace'))
                      if reopen_log.is_file() else [])
        result['reopen_result'] = ('reopened with correct QA UUID' if identities == [QA_UUID]
                                   else f'reopen QA UUID mismatch or unavailable: {identities}')
        result['regression_evidence'] += ' | ' + (reopen / 'playable.png').relative_to(ROOT).as_posix()
    return result


def main():
    path = Path(__file__).with_name('runs.csv')
    log = (SOURCE / 'logs/PrismLauncher-0.log').read_text(encoding='utf-8', errors='replace')
    samples = [measurements(run, index, log) for index, run in enumerate(RUNS, 1)
               if (QA / 'runs' / run / 'timing.json').is_file()]
    with path.open(newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream)
        retained = [row for row in reader if row['block_id'] != samples[0]['block_id']]
        columns = reader.fieldnames
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(retained + samples)
    for metric in TIMINGS:
        values = [row[metric] for row in samples if row['valid'] == 'true']
        print(metric, values, 'median', statistics.median(values), 'spread', round(max(values) - min(values), 1))


if __name__ == '__main__':
    main()
