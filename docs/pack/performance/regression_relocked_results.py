"""Audit runs against the user-approved 2026-11-26 QA snapshot."""

import csv
import gzip
import io
import json
import math
from pathlib import Path
import re
import statistics
import sys
import hashlib
from zipfile import ZipFile

import nbtlib

import regression

ROOT = regression.ROOT
QA = regression.QA
OUTPUT = regression.OUTPUT
LOCK = OUTPUT / 'approved-qa-20261126/world-index.json'
SNAPSHOT = json.loads(LOCK.read_text(encoding='utf-8'))['files']
METRICS = ('startup_to_menu_ms', 'select_to_playable_ms', 'select_to_jei_ms')

sys.path.insert(0, str(OUTPUT / 'inputs'))
import server_results


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def zip_index(path):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, f'ZIP CRC failure: {path}')
        return {name: hashlib.sha256(archive.read(name)).hexdigest()
                for name in archive.namelist() if not name.endswith('/')}


def check_client(label, source=None):
    folder = QA / 'runs' / label
    row = read(folder / 'result.json')
    require(row['valid'] is True, f'{label}: invalid timed run {row["invalid_reasons"]}')
    require(row['snapshot_sha256'] == regression.digest(LOCK), f'{label}: wrong snapshot lock')
    require(row['core_sha256'] == regression.BASE['core']['sha256'], f'{label}: wrong Core')
    expected_config = regression.EXPECTED_CONFIG[row['variant']]
    require(row['config_input_sha256'] == expected_config, f'{label}: wrong config variant')
    require(read(folder / 'loaded-jars.json') == read(QA / 'client-mods.json'), f'{label}: JAR list changed')
    require(row['identity'] == ['6771e4b5-2b06-3e77-9b72-d1154676d8f1'], f'{label}: UUID mismatch')
    events = [json.loads(line) for line in (folder / 'events.jsonl').read_text().splitlines()]
    event_names = {entry['event'] for entry in events}
    require({'t1', 't2', 't3', 't4', 'stone-recipe-verified', 'save-and-quit-to-title'} <= event_names,
            f'{label}: missing timing, recipe, or save action')
    require(read(folder / 'input.sha256.json')[
        'minecraft/config/ftbbackups2.json'] == expected_config, f'{label}: config input hash mismatch')
    world_inputs = {name.removeprefix('minecraft/saves/perf-qa/'): value
                    for name, value in read(folder / 'input.sha256.json').items()
                    if name.startswith('minecraft/saves/perf-qa/') and not name.endswith('/session.lock')}
    if source is None:
        require(world_inputs == SNAPSHOT, f'{label}: initial world differs from approved snapshot')
    else:
        require(world_inputs == read(QA / 'runs' / source / 'saved-world.sha256.json'),
                f'{label}: reopened input differs from preceding saved world')
    saved = zip_index(folder / 'saved-world.zip')
    require(saved == read(folder / 'saved-world.sha256.json'), f'{label}: saved ZIP differs from index')
    timing = read(folder / 'timing.json')
    for metric, end, start in ((METRICS[0], 1, 0), (METRICS[1], 3, 2), (METRICS[2], 4, 2)):
        measured = (timing[f't{end}_ns'] - timing[f't{start}_ns']) / 1e6
        require(abs(row[metric] - measured) < .00001, f'{label}: {metric} timing mismatch')
    row['normal_exit'] = not timing['forced'] and timing['exit_code'] == 0
    row['forced_exit'] = timing['forced']
    row['evidence'] = folder.relative_to(ROOT).as_posix()
    row['performance_eligible'] = True
    return row


def check_reopen(primary, reopen):
    first = zip_index(QA / 'runs' / primary / 'saved-world.zip')
    second = zip_index(QA / 'runs' / reopen / 'saved-world.zip')
    player_file = 'playerdata/6771e4b5-2b06-3e77-9b72-d1154676d8f1.dat'
    with ZipFile(QA / 'runs' / primary / 'saved-world.zip') as archive:
        player_a = nbtlib.File.parse(io.BytesIO(gzip.decompress(archive.read(player_file))))
    with ZipFile(QA / 'runs' / reopen / 'saved-world.zip') as archive:
        player_b = nbtlib.File.parse(io.BytesIO(gzip.decompress(archive.read(player_file))))
    quests = [name for name in first if name.startswith('ftbquests/')]
    teams = [name for name in first if name.startswith('ftbteams/')]
    return {'primary': primary, 'cold_reopen': reopen,
            'player_uuid': '6771e4b5-2b06-3e77-9b72-d1154676d8f1',
            'dimension_equal': player_a['Dimension'] == player_b['Dimension'],
            'position_equal': player_a['Pos'] == player_b['Pos'],
            'inventory_equal': player_a['Inventory'] == player_b['Inventory'],
            'quest_files_byte_equal': {name: first[name] == second.get(name) for name in quests},
            'team_files_byte_equal': {name: first[name] == second.get(name) for name in teams},
            'jei_stone_recipe_verified': 'stone-recipe-verified' in {
                entry['event'] for entry in map(json.loads,
                (QA / 'runs' / reopen / 'events.jsonl').read_text().splitlines())},
            'normal_exit': read(QA / 'runs' / reopen / 'timing.json')['exit_code'] == 0 and
                not read(QA / 'runs' / reopen / 'timing.json')['forced']}


def client_group(rows):
    results = {}
    for metric in METRICS:
        baseline = [row[metric] for row in rows if row['variant'] == 'baseline']
        candidate = [row[metric] for row in rows if row['variant'] == 'candidate']
        before, after = statistics.median(baseline), statistics.median(candidate)
        spread = max(baseline) - min(baseline)
        results[metric] = {'baseline': baseline, 'candidate': candidate,
                           'baseline_median': before, 'candidate_median': after,
                           'baseline_range': spread,
                           'improvement_fraction': (before - after) / before,
                           'nonregression_pass': after <= before * 1.05,
                           'performance_pass': after <= before * .9 and before - after > spread}
    return results


def main():
    # reg2r = Prism-launched series (every run forced exit 124); reg3d = direct javaw with the QA identity pinned.
    prefix = sys.argv[sys.argv.index('--client-prefix') + 1] if '--client-prefix' in sys.argv else 'reg2r'
    clients, reopens, servers, missing = [], [], [], []
    for sequence in range(1, 4):
        for variant, short in (('baseline', 'b'), ('candidate', 'c')):
            label = f'{prefix}-client-{short}{sequence}'
            reopen = label + '-reopen'
            if not (QA / 'runs' / label / 'result.json').is_file():
                missing.append(label)
                continue
            row = check_client(label)
            clients.append(row)
            if not (QA / 'runs' / reopen / 'result.json').is_file():
                missing.append(reopen)
                continue
            reopens.append(check_client(reopen, label))
    for workload in ('empty', 'stone'):
        for sequence in range(1, 4):
            for variant, short in (('baseline', 'b'), ('candidate', 'c')):
                label = f'server-reg2-{workload}-{short}{sequence}'
                path = OUTPUT / 'runs' / label
                if not (path / 'result.json').is_file():
                    missing.append(label)
                    continue
                result = read(path / 'result.json')
                audit = server_results.audit(path, result)
                audit.update(variant=result['variant'], valid=result['valid'])
                servers.append(audit)
    groups = {'client': client_group(clients) if len(clients) == 6 else None}
    for workload in ('empty', 'single-player-stone-workbench'):
        rows = [row for row in servers if row.get('workload') == workload]
        if len(rows) == 6:
            group = {}
            for metric in ('mspt_median', 'mspt_p95'):
                baseline = [row[metric] for row in rows if row['variant'] == 'baseline']
                candidate = [row[metric] for row in rows if row['variant'] == 'candidate']
                before, after = statistics.median(baseline), statistics.median(candidate)
                spread = max(baseline) - min(baseline)
                group[metric] = {'baseline': baseline, 'candidate': candidate,
                    'baseline_median': before, 'candidate_median': after,
                    'baseline_range': spread, 'improvement_fraction': (before - after) / before,
                    'nonregression_pass': after <= before * 1.05,
                    'performance_pass': after <= before * .9 and before - after > spread}
            groups[workload] = group
        else:
            groups[workload] = None
    backups = []
    for row in servers:
        label = row['run_id']
        path = OUTPUT / 'runs' / label / 'backup-restore.json'
        if path.is_file():
            backup = read(path)
            backup['run_id'] = label
            backup['variant'] = read(OUTPUT / 'runs' / label / 'result.json')['variant']
            backups.append(backup)
    candidate_backups = [row for row in backups if row['variant'] == 'candidate'
                         and 'single-player' in row['run_id'] or
                         row['variant'] == 'candidate' and '-stone-' in row['run_id']]
    comparisons_complete = not missing and all(group is not None for group in groups.values())
    all_valid = comparisons_complete and all(row.get('valid') in (True, 'true') for row in servers)
    nonregression = all(metric['nonregression_pass'] for group in groups.values() if group
                        for metric in group.values()) if comparisons_complete else None
    performance = any(metric['performance_pass'] for group in groups.values() if group
                      for metric in group.values()) if comparisons_complete else None
    backup_stability = len(candidate_backups) == 3 and all(row.get('pass') is True for row in candidate_backups)
    adopt = all_valid and nonregression and (performance or backup_stability)
    report = {'created_local': '2026-11-26', 'approved_snapshot_manifest': LOCK.relative_to(ROOT).as_posix(),
        'approved_snapshot_manifest_sha256': regression.digest(LOCK), 'approved_snapshot_files': len(SNAPSHOT),
        'snapshot_source_zip_sha256': json.loads(LOCK.read_text())['source_zip_sha256'],
        'complete': comparisons_complete, 'missing_runs': missing, 'all_samples_valid': all_valid,
        'groups': groups, 'servers': servers, 'client_runs': clients, 'cold_reopens': reopens,
        'cold_reopen_integrity': [check_reopen(row['run_id'], row['run_id'] + '-reopen') for row in clients
                                  if (QA / 'runs' / (row['run_id'] + '-reopen') / 'result.json').is_file()],
        'backup_runs': backups, 'candidate_backup_stability_pass': backup_stability,
        'nonregression_pass': nonregression, 'performance_pass': performance,
        'adopt_candidate': bool(adopt), 'selected_config_sha256': regression.EXPECTED_CONFIG[
            'candidate' if adopt else 'baseline'],
        'core_sha256': regression.BASE['core']['sha256'],
        'client_normal_exit_failures': [row['run_id'] for row in clients + reopens if not row['normal_exit']]}
    write = OUTPUT / 'relocked-audit.json'
    write.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    fields = next(csv.reader((ROOT / 'docs/pack/performance/runs.csv').read_text().splitlines()))
    with (OUTPUT / 'relocked-runs.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in clients + reopens:
            timing = read(QA / 'runs' / row['run_id'] / 'timing.json')
            values = {key: row[key] for key in fields if key in row}
            match = re.search(r'([bc])([123])(?:-reopen)?$', row['run_id'])
            require(match is not None, f'Unexpected client run label: {row["run_id"]}')
            values.update(block_id='regression-approved-snapshot-20261126',
                sequence=int(match.group(2)),
                attempt=1, valid=str(row['valid']).lower(), game_pid=timing['pid'],
                started_utc=timing['started_utc'], workload='cold-reopen' if row['run_id'].endswith('-reopen') else 'perf-qa',
                save_result='forced exit 124 after 65-second timeout' if row['forced_exit'] else 'normal exit',
                latest_log=row['evidence'] + '/latest.log', clock_evidence=row['evidence'] + '/events.jsonl',
                gc_evidence=row['evidence'] + '/gc.log', hotspots_evidence=row['evidence'] + '/save-threads-1.txt',
                invalid_reason='')
            writer.writerow(values)
    print(json.dumps({'complete': comparisons_complete, 'missing_runs': missing,
        'client_samples': len(clients), 'cold_reopens': len(reopens), 'server_samples': len(servers),
        'backup_stability_pass': backup_stability, 'adopt_candidate': bool(adopt), 'audit': str(write)},
        ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
