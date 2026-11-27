"""Recalculate paired performance results from the archived raw evidence."""

import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import math
import re
import shutil
import statistics
from zipfile import ZipFile

import nbtlib

from client_setup import BASE, JAVA, QA, ROOT, digest, write_json
from regression import EXPECTED_CONFIG, INPUTS, OUTPUT, ROLLBACK, evidence, inventory, load_server

METRICS = ('startup_to_menu_ms', 'select_to_playable_ms', 'select_to_jei_ms')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_manifest(path, directory=None):
    index = read(path)
    directory = directory or path.parent
    for name, expected in index.items():
        require(digest(directory / name) == expected, f'Evidence hash mismatch: {directory / name}')
    return len(index)


def zip_index(path):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, f'ZIP CRC failed: {path}')
        return {name: hashlib.sha256(archive.read(name)).hexdigest()
                for name in archive.namelist() if not name.endswith('/')}


def client_sample(label):
    path = QA / 'runs' / label
    row = read(path / 'result.json')
    check_manifest(path / 'evidence.sha256.json')
    expected_mods = read(QA / 'client-mods.json')
    require(read(path / 'loaded-jars.json') == expected_mods, f'{label}: loaded mods changed')
    require(row['identity'] == ['6771e4b5-2b06-3e77-9b72-d1154676d8f1'], f'{label}: wrong QA UUID')
    inputs = read(path / 'input.sha256.json')
    require(inputs['minecraft/config/ftbbackups2.json'] == EXPECTED_CONFIG[row['variant']],
            f'{label}: wrong variant input')
    saved = zip_index(path / 'saved-world.zip')
    require(saved == read(path / 'saved-world.sha256.json'), f'{label}: saved world hash mismatch')
    timing = read(path / 'timing.json')
    for metric, end, start in ((METRICS[0], 1, 0), (METRICS[1], 3, 2), (METRICS[2], 4, 2)):
        require(abs(row[metric] - (timing[f't{end}_ns'] - timing[f't{start}_ns']) / 1e6) < .00001,
                f'{label}: timing mismatch {metric}')
    if label.endswith('-reopen'):
        source = QA / 'runs' / label.removesuffix('-reopen')
        original = read(source / 'saved-world.sha256.json')
        restored = {name.removeprefix('minecraft/saves/perf-qa/'): value for name, value in inputs.items()
                    if name.startswith('minecraft/saves/perf-qa/') and not name.endswith('/session.lock')}
        require(restored == original, f'{label}: cold reopen input differs from saved output')
        quests = [name for name in original if name.startswith('ftbquests/')]
        require(quests and all(saved.get(name) == original[name] for name in quests), f'{label}: quest data changed')
    else:
        snapshot = read(ROOT / BASE['world_index'])['files']
        restored = {name.removeprefix('minecraft/saves/perf-qa/'): value for name, value in inputs.items()
                    if name.startswith('minecraft/saves/perf-qa/')}
        require(restored == snapshot, f'{label}: initial world differs from fixed QA snapshot')
    with (path / 'frames.csv').open(newline='') as stream:
        frames = {int(item['frame']): (int(item['begin_ns']) + int(item['end_ns'])) // 2
                  for item in csv.DictReader(stream)}
    events = {item['event']: item for item in map(json.loads, (path / 'events.jsonl').read_text().splitlines())}
    gaps = [frames[index + 1] - frames[index] for event in ('t1', 't3', 't4')
            for index in (events[event]['frame'] - 1, events[event]['frame'])
            if index in frames and index + 1 in frames]
    row['timing_uncertainty_ms'] = max(gaps, default=0) / 1e6
    row['evidence'] = path.relative_to(ROOT).as_posix()
    return row


def server_sample(label):
    module = load_server()
    path = OUTPUT / 'runs' / label
    row = read(path / 'result.json')
    check_manifest(path / 'evidence.sha256.json')
    variant = read(path / 'variant.json')
    require(variant['config_sha256'] == EXPECTED_CONFIG[row['variant']], f'{label}: config hash mismatch')
    window, ticks = module.parse_ticks((path / 'initial/kubejs-server.log').read_text(encoding='utf-8'))
    with (path / 'initial/ticks.csv').open(newline='') as stream:
        archived = [[int(item['tick']), int(item['window_offset_ns']), int(item['duration_ns'])]
                    for item in csv.DictReader(stream)]
    require(archived == ticks, f'{label}: raw tick log differs from CSV')
    values = sorted(item[2] / 1e6 for item in ticks)
    actual = {'mspt_median': statistics.median(values), 'mspt_p95': values[math.ceil(.95 * len(values)) - 1]}
    for metric, measured in actual.items():
        require(abs(float(row[metric]) - measured) < .000001, f'{label}: {metric} mismatch')
        row[metric] = measured
    expected_server = {item['file']: item['sha256'] for item in csv.DictReader(
        (ROOT / BASE['mods_manifest']).read_text(encoding='utf-8-sig').splitlines()) if item['server'] == '1'}
    for phase in ('initial', 'reopen'):
        require(read(path / phase / 'loaded-jars.json')['jar_sha256'] == expected_server,
                f'{label}: {phase} loaded mods mismatch')
    require(read(path / 'reopen/persistence.json')['ftb_quest_data_byte_equal'], f'{label}: quest restart check missing')
    backup = path / 'backup-restore.json'
    row['backup_restore'] = read(backup) if backup.exists() else None
    row['ticks_recomputed'] = len(ticks)
    row['evidence'] = path.relative_to(ROOT).as_posix()
    return row


def compare(group, rows, metrics):
    require(len(rows) == 6, f'{group}: expected six paired samples')
    result = {}
    for metric in metrics:
        baseline = [float(row[metric]) for row in rows if row['variant'] == 'baseline']
        candidate = [float(row[metric]) for row in rows if row['variant'] == 'candidate']
        require(len(baseline) == len(candidate) == 3, f'{group}: missing variants')
        before, after = statistics.median(baseline), statistics.median(candidate)
        spread = max(baseline) - min(baseline)
        uncertainty = max((row.get('timing_uncertainty_ms', 0) for row in rows), default=0)
        result[metric] = {'baseline': baseline, 'candidate': candidate, 'baseline_median': before,
                          'candidate_median': after, 'baseline_range': spread,
                          'improvement_fraction': (before - after) / before,
                          'measurement_uncertainty': uncertainty,
                          'nonregression_pass': after <= before * 1.05,
                          'performance_pass': after <= before * .9 and before - after > max(spread, uncertainty)}
    return result


def baseline_integrity():
    rows = list(csv.DictReader((ROOT / BASE['mods_manifest']).read_text(encoding='utf-8-sig').splitlines()))
    sides = {side: {row['file']: row['sha256'] for row in rows if row[side] == '1'} for side in ('client', 'server')}
    actual_client = {path.name: digest(path) for path in (ROOT / 'minecraft/mods').glob('*.jar')}
    require(actual_client == sides['client'], 'Current client JARs differ from the locked baseline')
    payload = {name: value for value, name in (line.split(maxsplit=1) for line in
               (ROOT / BASE['payload_manifest']).read_text(encoding='utf-8-sig').splitlines())}
    require(len(payload) == 726, 'Locked runtime payload count changed')
    for name, expected in payload.items():
        require(digest(ROOT / name) == expected, f'Current runtime payload changed: {name}')
    pinned = {name: {'present': (ROOT / name).is_file(), 'expected_sha256': value,
                    'actual_sha256': digest(ROOT / name) if (ROOT / name).is_file() else None}
              for name, value in BASE['files'].items()}
    require(all(not row['present'] or row['actual_sha256'] == row['expected_sha256'] for row in pinned.values()),
            'An available pinned input changed')
    java = {name: digest(JAVA / name) for name in BASE['java_files']}
    require(java == BASE['java_files'], 'Locked Java runtime changed')
    checks = {}
    for label, directory, index in (
            ('client_template', QA / 'client-template', QA / 'client-template.sha256.json'),
            ('server_template', QA / 'server-baseline-v2/template', QA / 'server-baseline-v2/server-template.sha256.json'),
            ('candidate_client', QA / 'pack-candidate/client', QA / 'pack-candidate/client.sha256.json'),
            ('candidate_server', QA / 'pack-candidate/server', QA / 'pack-candidate/server.sha256.json')):
        checks[label] = {'files': check_manifest(index, directory), 'manifest_sha256': digest(index)}
    candidate_count = check_manifest(QA / 'pack-candidate/evidence.sha256.json')
    server_root = QA / 'server-baseline-v2/template'
    server_mods = {path.name: digest(path) for path in (server_root / 'mods').glob('*.jar')}
    require(server_mods == sides['server'], 'Dedicated-server template JARs differ from the lock')
    index = read(QA / 'server-baseline-v2/server-template.sha256.json')
    libraries = {name: value for name, value in index.items() if name.startswith('libraries/')}
    library_bytes = sum((server_root / name).stat().st_size for name in libraries)
    world_index = read(ROOT / BASE['world_index'])['files']
    world = ROOT / BASE['world']
    missing_world = [name for name in world_index if not (world / name).is_file()]
    world_mismatches = [name for name in world_index if (world / name).is_file() and digest(world / name) != world_index[name]]
    return {'current_client_jars': len(actual_client), 'server_template_jars': len(server_mods),
            'current_runtime_payload_files': len(payload), 'java_files': java, 'pinned_inputs': pinned,
            'templates': checks, 'candidate_evidence_files': candidate_count,
            'server_libraries': {'files': len(libraries), 'bytes': library_bytes,
                                 'source': server_root.relative_to(ROOT).as_posix()},
            'qa_snapshot_available': not missing_world and not world_mismatches,
            'qa_snapshot_missing_count': len(missing_world), 'qa_snapshot_mismatched_count': len(world_mismatches),
            'qa_snapshot_manifest_sha256': digest(ROOT / BASE['world_index']),
            'core_sha256': actual_client[BASE['core']['file']],
            'config_sha256': digest(ROOT / 'minecraft/config/ftbbackups2.json')}


def reopen_persistence():
    name = 'playerdata/6771e4b5-2b06-3e77-9b72-d1154676d8f1.dat'
    players = []
    indexes = []
    for label in ('reg-client-b1', 'reg-client-b1-reopen'):
        path = QA / 'runs' / label
        indexes.append(read(path / 'saved-world.sha256.json'))
        with ZipFile(path / 'saved-world.zip') as archive:
            players.append(nbtlib.File.parse(io.BytesIO(gzip.decompress(archive.read(name)))))
    log = (QA / 'runs/reg-client-b1-reopen/latest.log').read_text(encoding='utf-8', errors='replace')
    match = re.search(r'SkyQaAlpha\[local:[^\n]+ logged in with entity id \d+ at \(([-\d.]+), ([-\d.]+), ([-\d.]+)\)', log)
    require(match is not None, 'Cold-reopen login position missing')
    login = list(map(float, match.groups()))
    saved_position = list(map(float, players[0]['Pos']))
    quest_names = [item for item in indexes[0] if item.startswith('ftbquests/')]
    team_names = [item for item in indexes[0] if item.startswith('ftbteams/')]
    report = {'login_position': login, 'saved_position': saved_position,
              'position_equal': all(abs(actual - expected) < .001 for actual, expected in zip(login, saved_position)),
              'inventory_equal': players[0]['Inventory'] == players[1]['Inventory'],
              'inventory_stacks': len(players[0]['Inventory']),
              'dimension_equal': players[0]['Dimension'] == players[1]['Dimension'],
              'dimension': str(players[0]['Dimension']),
              'quests_byte_equal': {name: indexes[0][name] == indexes[1].get(name) for name in quest_names},
              'teams_byte_equal': {name: indexes[0][name] == indexes[1].get(name) for name in team_names}}
    require(report['position_equal'] and report['inventory_equal'] and report['dimension_equal'] and
            all(report['quests_byte_equal'].values()), 'Baseline cold-reopen regression failed')
    return report


def main():
    check_manifest(INPUTS / 'evidence.sha256.json')
    integrity = baseline_integrity()
    client_names = [f'reg-client-{short}{sequence}' for sequence in range(1, 4) for short in ('b', 'c')]
    reopen_names = [name + '-reopen' for name in client_names]
    server_names = [f'server-reg-{workload}-{short}{sequence}'
                    for workload in ('empty', 'stone') for sequence in range(1, 4) for short in ('b', 'c')]
    missing = [name for name in client_names + reopen_names if not (QA / 'runs' / name / 'result.json').is_file()]
    missing += [name for name in server_names if not (OUTPUT / 'runs' / name / 'result.json').is_file()]
    clients = [client_sample(name) for name in client_names if name not in missing]
    reopens = [client_sample(name) for name in reopen_names if name not in missing]
    servers = [server_sample(name) for name in server_names if name not in missing]
    if not integrity['qa_snapshot_available']:
        for row in clients:
            row['performance_eligible'] = False
            row['performance_exclusion_reason'] = 'Archive disappearance and disk-space change overlapped this run; background activity uncontrolled'
    groups = {'client': compare('client', clients, METRICS) if len(clients) == 6 else None}
    for workload in ('empty', 'single-player-stone-workbench'):
        rows = [row for row in servers if row['workload'] == workload]
        groups[workload] = compare(workload, rows, ('mspt_median', 'mspt_p95')) if len(rows) == 6 else None
    stability = [row['backup_restore'] for row in servers if row['variant'] == 'candidate' and row['backup_restore']]
    complete = not missing
    stability_pass = all(row['pass'] for row in stability) if len(stability) == 3 else None
    nonregression = (all(metric['nonregression_pass'] for group in groups.values() for metric in group.values())
                     if complete else None)
    performance = (any(metric['performance_pass'] for group in groups.values() for metric in group.values())
                   if complete else None)
    valid = complete and all(row['valid'] in (True, 'true') for row in clients + reopens + servers)
    baseline_faults = [row['backup_restore'] for row in servers
                       if row['variant'] == 'baseline' and row['backup_restore'] and not row['backup_restore']['pass']]
    decision = bool(valid and nonregression and (performance or (baseline_faults and stability_pass)))
    audit = {'adopt_candidate': decision, 'all_samples_valid': valid, 'groups': groups,
             'decision_status': 'candidate-numeric-criteria-met' if decision else 'baseline-retained-insufficient-evidence',
             'complete_protocol': complete, 'missing_runs': missing, 'baseline_integrity': integrity,
             'stability_pass': stability_pass, 'nonregression_pass': nonregression,
             'performance_pass': performance, 'clients': clients, 'client_reopens': reopens, 'servers': servers,
             'recorded_client_baseline_runs': len(clients),
             'performance_eligible_client_baseline_runs': sum(row.get('performance_eligible', True) for row in clients),
             'core_sha256': BASE['core']['sha256'], 'selected_config_sha256': EXPECTED_CONFIG['candidate' if decision else 'baseline']}
    if not complete:
        audit['decision_status'] = 'baseline-retained-insufficient-evidence'
        audit['decision_reason'] = 'Locked QA snapshot unavailable; paired measurements and candidate runtime acceptance incomplete'
    audit['baseline_reopen_persistence'] = reopen_persistence()
    trial = QA / 'runs/reg-client-b1a'
    check_manifest(trial / 'evidence.sha256.json')
    audit['invalid_trials'] = [read(trial / 'result.json'),
                              {'run_id': 'isolated-prism-no-account', 'valid': False,
                               'reason': 'No Accounts, no game JVM',
                               'evidence': 'perf-qa-20261125/regression/launcher-failed-attempt.json'}]
    gc = {}
    for row in clients + reopens:
        log = (ROOT / row['evidence'] / 'gc.log').read_text(encoding='utf-8', errors='replace')
        pauses = list(map(float, re.findall(r'Pause[^\n]*?([\d.]+)ms\s*$', log, re.MULTILINE)))
        gc[row['run_id']] = {'pause_count': len(pauses), 'longest_pause_ms': max(pauses, default=None)}
    audit['gc'] = gc
    fields = next(csv.reader((ROOT / 'docs/pack/performance/runs.csv').read_text().splitlines()))
    with (OUTPUT / 'runs.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for sequence, row in enumerate([audit['invalid_trials'][0], *clients, *reopens], 1):
            sample = {key: row[key] for key in fields if key in row}
            path = QA / 'runs' / row['run_id']
            timing = read(path / 'timing.json')
            sample.update(block_id='regression-client-20261125', sequence=sequence, attempt=1,
                          valid=str(row['valid']).lower(), game_pid=timing['pid'],
                          started_utc=timing['started_utc'],
                          workload='cold-reopen' if row['run_id'].endswith('-reopen') else 'perf-qa',
                          invalid_reason='; '.join(row['invalid_reasons']),
                          save_result='save screen timed out' if row['forced_exit'] else 'returned to title',
                          notes='Cold reopen is excluded from independent performance samples' if row['run_id'].endswith('-reopen') else '')
            if row.get('performance_eligible') is False:
                sample.update(valid='false', invalid_reason=row['performance_exclusion_reason'],
                              notes='Load, JEI and world-integrity probes passed; timings are diagnostic only')
            sample.update({key: value for key, value in timing.items() if re.fullmatch(r't[0-4]_ns', key)})
            sample.update({column: (path / filename).relative_to(ROOT).as_posix()
                           for column, filename in {'launch_args_evidence': 'prism-jvm-args.txt',
                                                   'clock_evidence': 'events.jsonl', 'gc_evidence': 'gc.log',
                                                   'latest_log': 'latest.log', 'debug_log': 'debug.log',
                                                   'hotspots_evidence': 'save-threads-1.txt',
                                                   'regression_evidence': 'stone-recipe.png'}.items()
                           if (path / filename).is_file()})
            writer.writerow(sample)
    write_json(OUTPUT / 'audit.json', audit)
    require(not decision, 'Candidate adoption requires the complete accepted runtime report')
    selected = OUTPUT / 'final-baseline'
    overlay = selected / 'overlay/minecraft'
    for source, name in ((ROLLBACK, 'config/ftbbackups2.json'),
                         (ROOT / 'minecraft/mods' / BASE['core']['file'], 'mods/' + BASE['core']['file'])):
        destination = overlay / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    write_json(selected / 'files.sha256.json', inventory(selected / 'overlay'))
    write_json(selected / 'selection.json', {'created_utc': datetime.now(timezone.utc).isoformat(),
               'status': 'baseline-retained-insufficient-evidence', 'adopted_changes': [],
               'core_sha256': BASE['core']['sha256'], 'config_sha256': EXPECTED_CONFIG['baseline'],
               'deferred_config_sha256': EXPECTED_CONFIG['candidate'],
               'complete_protocol': complete, 'audit_sha256': digest(OUTPUT / 'audit.json'),
               'mods_manifest': BASE['mods_manifest'], 'payload_manifest': BASE['payload_manifest'],
               'mods_manifest_sha256': digest(ROOT / BASE['mods_manifest']),
               'payload_manifest_sha256': digest(ROOT / BASE['payload_manifest']),
               'qa_snapshot_manifest': BASE['world_index']})
    evidence(selected)
    print(json.dumps({'status': audit['decision_status'], 'complete_protocol': complete,
                      'recorded_client_baseline_runs': len(clients),
                      'performance_eligible_client_baseline_runs': audit['performance_eligible_client_baseline_runs'],
                      'client_reopens': len(reopens),
                      'server_samples': len(servers), 'missing_runs': len(missing),
                      'current_client_jars': integrity['current_client_jars'],
                      'server_template_jars': integrity['server_template_jars'],
                      'runtime_payload_files': integrity['current_runtime_payload_files'],
                      'templates': integrity['templates'], 'candidate_evidence_files': integrity['candidate_evidence_files'],
                      'gc': gc, 'reopen_persistence': audit['baseline_reopen_persistence']}, indent=2))


if __name__ == '__main__':
    main()
