"""Run isolated paired QA using the previously delivered measurement harnesses."""

import argparse
import ctypes
from datetime import datetime, timedelta
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from zipfile import ZipFile, ZIP_DEFLATED

from client_setup import BASE, JAVA, PRISM, QA, ROOT, copy_locked, digest, write_json

OUTPUT = QA / 'regression'
INPUTS = OUTPUT / 'inputs'
CORE_DOCS = Path('E:/mods/Sky Core/docs/performance')
CONFIG = 'config/ftbbackups2.json'
CANDIDATE = QA / 'pack-candidate/overlay/minecraft' / CONFIG
ROLLBACK = QA / 'pack-candidate/rollback/minecraft' / CONFIG
EXPECTED_CONFIG = {'baseline': '8918825d748fa0f95a35ca2656ba3b8f2057d5e3979c6a327210e954bae1aae7',
                   'candidate': '7042eab9d7398034f31a5f7844264507db9acdaef7c0ba31874ab333c3a13971'}
HIDDEN = subprocess.CREATE_NO_WINDOW


def load_server():
    spec = importlib.util.spec_from_file_location('locked_server_baseline', INPUTS / 'server_baseline.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inventory(directory):
    return {path.relative_to(directory).as_posix(): digest(path)
            for path in sorted(directory.rglob('*')) if path.is_file()}


def evidence(directory):
    write_json(directory / 'evidence.sha256.json',
               {name: value for name, value in inventory(directory).items()
                if name != 'evidence.sha256.json'})


def setup():
    OUTPUT.mkdir(exist_ok=True)
    INPUTS.mkdir(exist_ok=True)
    for name in ('server_baseline.py', 'server-baseline.md', 'server_results.py',
                 'core-attribution.md', 'core-attribution-audit.json', 'core-attribution.sha256'):
        source = CORE_DOCS / name
        destination = INPUTS / name
        if destination.exists() and digest(destination) != digest(source):
            raise RuntimeError(f'Previously frozen input changed: {name}')
        shutil.copy2(source, destination)
    for name in ('client_capture.py', 'client_setup.py', 'client_results.py', 'baseline.json', 'README.md'):
        shutil.copy2(Path(__file__).with_name(name), INPUTS / name)
    evidence(INPUTS)
    if digest(CANDIDATE) != EXPECTED_CONFIG['candidate'] or digest(ROLLBACK) != EXPECTED_CONFIG['baseline']:
        raise RuntimeError('Candidate or rollback config mismatch')
    module = load_server()
    if module.java_pids():
        raise RuntimeError('Existing Java process prevents serial QA')
    write_json(OUTPUT / 'host.json', {'utc': module.utc(), **module.memory(),
               'power': module.capture(['powercfg.exe', '/getactivescheme']).stdout,
               'gpu': module.capture(['nvidia-smi.exe', '--query-gpu=name,driver_version', '--format=csv']).stdout,
               'disk': list(shutil.disk_usage(ROOT)),
               'java_files': {name: digest(JAVA / name) for name in BASE['java_files']},
               'server_harness_sha256': digest(INPUTS / 'server_baseline.py')})
    print('Frozen inputs and host recorded', flush=True)


def apply_config(game, variant):
    shutil.copy2(CANDIDATE if variant == 'candidate' else ROLLBACK, game / CONFIG)
    actual = digest(game / CONFIG)
    if actual != EXPECTED_CONFIG[variant]:
        raise RuntimeError('Config application hash mismatch')
    return actual


def archive_world(world, destination):
    index = inventory(world)
    index.pop('session.lock', None)
    with ZipFile(destination, 'x', ZIP_DEFLATED, compresslevel=1) as archive:
        for name in index:
            archive.write(world / name, name)
    write_json(destination.with_suffix('.sha256.json'), index)
    with ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('Archived world CRC failed')


def remove_owned_runtime(path, parent):
    if path.resolve().parent != parent.resolve() or path.is_symlink() or path.is_junction():
        raise RuntimeError(f'Unsafe runtime cleanup: {path}')
    shutil.rmtree(path)


def client(label, variant, reopen_from=None):
    import client_capture as capture
    import client_results as results

    original_capture = capture.Capture

    class FocusCapture(original_capture):
        def foreground(self):
            active = super().foreground()
            if not active and capture.USER.GetForegroundWindow() != self.hwnd:
                self.focus_title_bar()
                self.mark('paired-titlebar-focus', stage=self.stage)
            return capture.USER.GetForegroundWindow() == self.hwnd

    capture.Capture = FocusCapture

    module = load_server()
    if module.java_pids():
        raise RuntimeError('Existing Java process prevents serial QA')
    instance = PRISM / 'instances' / label
    output = QA / 'runs' / label
    if instance.exists() or output.exists():
        raise RuntimeError(f'Client run already exists: {label}')
    instance.mkdir()
    copy_locked(QA / 'client-template', instance,
                json.loads((QA / 'client-template.sha256.json').read_text()))
    world = instance / 'minecraft/saves/perf-qa'
    if reopen_from:
        copy_locked(reopen_from, world, inventory(reopen_from))
    else:
        copy_locked(ROOT / BASE['world'], world,
                    json.loads((ROOT / BASE['world_index']).read_text())['files'])
    applied = apply_config(instance / 'minecraft', variant)
    config_manifest = inventory(instance)
    alias = ROOT.parent / f'perf-qa-{label}'
    subprocess.run(['cmd.exe', '/c', 'mklink', '/J', str(alias), str(instance)],
                   check=True, capture_output=True, creationflags=HIDDEN)
    write_json(OUTPUT / f'{label}-launch.json', {'alias': str(alias), 'target': str(instance),
               'launcher_pid': 29764, 'offline_name': 'SkyQaAlpha'})
    capture.run(label, 29764, None, bool(reopen_from))
    timing = json.loads((output / 'timing.json').read_text())
    events = [json.loads(line) for line in (output / 'events.jsonl').read_text().splitlines()]
    marked = {item['event']: item for item in events}
    jar_index = results.verify_jars(label, output)
    identities = results.PLAYER_UUID.findall((output / 'latest.log').read_text(encoding='utf-8', errors='replace'))
    reasons = []
    if identities != [results.QA_UUID]:
        reasons.append(f'QA identity mismatch: {identities}')
    if 'stone-recipe-verified' not in marked:
        reasons.append('JEI stone recipe visual probe did not pass')
    write_json(output / 'input.sha256.json', config_manifest)
    launcher_log = (results.SOURCE / 'logs/PrismLauncher-0.log').read_text(encoding='utf-8', errors='replace')
    results.record_launch(label, output, launcher_log)
    row = {'run_id': label, 'side': 'client', 'variant': variant, 'valid': not reasons,
           'invalid_reasons': reasons, 'config_input_sha256': applied,
           'core_sha256': BASE['core']['sha256'], 'loaded_jars_manifest_sha256': digest(jar_index),
           'forced_exit': timing['forced'], 'exit_code': timing['exit_code'],
           'identity': identities, 'snapshot_sha256': digest(ROOT / BASE['world_index']),
           **{metric: (timing[f't{end}_ns'] - timing[f't{start}_ns']) / 1e6
              for metric, (end, start) in results.TIMINGS.items()}}
    write_json(output / 'result.json', row)
    archive_world(world, output / 'saved-world.zip')
    evidence(output)
    capture.Capture = original_capture
    print(json.dumps(row), flush=True)
    return instance, row


def finish_client(instance):
    module = load_server()
    if module.java_pids():
        raise RuntimeError('Cannot release runtime while a Java process is running')
    alias = ROOT.parent / f'perf-qa-{instance.name}'
    if alias.is_junction() and alias.resolve() == instance.resolve():
        alias.rmdir()
    remove_owned_runtime(instance, PRISM / 'instances')


def make_run(module, fixture, name, variant, player, scheduled):
    class PairedRun(module.Run):
        def join(self):
            if self.phase == 'initial' and getattr(self, 'initial_joined', False):
                return
            super().join()
            if self.phase == 'initial':
                self.initial_joined = True

        def prepare(self):
            super().prepare()
            self.row['variant'] = variant
            applied = apply_config(self.game, variant)
            write_json(self.directory / 'variant.json', {'variant': variant, 'config_sha256': applied,
                       'core_sha256': BASE['core']['sha256'], 'scheduled_backup': scheduled})

        def measure(self):
            if scheduled:
                self.join()
                boundary = datetime.now().replace(second=0, microsecond=0)
                boundary += timedelta(minutes=30 - boundary.minute % 30)
                if (boundary - datetime.now()).total_seconds() < 340:
                    boundary += timedelta(minutes=30)
                self.event('backup_target', local_time=boundary.isoformat())
                self.backup_boundary = boundary
                print(f'{name}: waiting for automatic backup at {boundary.isoformat()}', flush=True)
                while (boundary - datetime.now()).total_seconds() > 200:
                    time.sleep(min(30, (boundary - datetime.now()).total_seconds() - 200))
            super().measure()

        def reopen(self):
            super().reopen()
            if scheduled:
                self.restore_backup()

        def restore_backup(self):
            boundary = self.backup_boundary
            filename = boundary.strftime('%Y-%m-%d_') + f'{boundary.hour}-{boundary.minute}-0.zip'
            backup = self.directory / 'initial/backups' / filename
            report = {'scheduled_local_time': boundary.isoformat(), 'expected_file': filename,
                      'exists': backup.is_file(), 'pass': False}
            report_path = self.directory / 'backup-restore.json'
            if not backup.is_file():
                report['reason'] = 'Scheduled backup artifact missing'
                write_json(report_path, report)
                return
            original = self.game / 'world'
            archive_world(original, self.directory / 'post-reopen-world.zip')
            original.rename(self.game / 'world-before-backup-restore')
            expected = {}
            with ZipFile(backup) as archive:
                report['bad_crc'] = archive.testzip()
                if report['bad_crc'] is not None:
                    report['reason'] = 'Scheduled backup CRC failure'
                    write_json(report_path, report)
                    return
                for member in archive.infolist():
                    parts = Path(member.filename).parts
                    if '..' in parts or Path(member.filename).is_absolute() or not parts or parts[0] != 'world':
                        raise RuntimeError(f'Unsafe backup member {member.filename}')
                    if member.is_dir():
                        continue
                    target = self.game / member.filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(member))
                    expected[Path(*parts[1:]).as_posix()] = digest(target)
            required = ['level.dat', f'playerdata/{module.UUID}.dat', 'data/skycore_teams.dat',
                        'data/skycore_journey_worlds.dat']
            required += [item for item in self.fx.snapshot if item.startswith(('ftbquests/', 'ftbteams/'))]
            missing = [item for item in required if item not in expected]
            report.update(backup_sha256=digest(backup), restored_files=len(expected), missing_required=missing,
                          excluded_temporary_files=[item for item in expected if item.endswith('.neoforge-tmp')])
            write_json(self.directory / 'backup-restored.sha256.json', expected)
            if missing:
                report['reason'] = 'Scheduled backup missing persistent QA data'
                write_json(report_path, report)
                return
            if variant == 'candidate' and report['excluded_temporary_files']:
                report['reason'] = 'Candidate ZIP contains files matched by the temporary-file exclusion'
                write_json(report_path, report)
                return
            self.phase = 'backup-restore'
            try:
                self.launch()
                self.join()
                self.position(module.STAND)
                self.workbench(completed=True)
                self.stop_server()
                self.stop_client()
                quests = [item for item in expected if item.startswith('ftbquests/')]
                report['quests_byte_equal'] = all(digest(original / item) == expected[item] for item in quests)
                report['pass'] = report['quests_byte_equal'] and not report['excluded_temporary_files']
                report['qa_join_position_outputs'] = True
            except Exception as error:
                report['reason'] = repr(error)
                raise
            finally:
                self.archive()
                write_json(report_path, report)

        def stop_server(self):
            shutil.copy2(self.game / CONFIG, self.evidence() / 'ftbbackups2.json')
            backups = sorted(self.game.glob('backups/**/*.zip'))
            if backups:
                backup_dir = self.directory / self.phase / 'backups'
                backup_dir.mkdir(parents=True, exist_ok=True)
                verified = []
                for backup in backups:
                    target = backup_dir / backup.name
                    shutil.copy2(backup, target)
                    with ZipFile(target) as archive:
                        verified.append({'file': target.relative_to(self.directory).as_posix(),
                                         'sha256': digest(target), 'bad_crc': archive.testzip(),
                                         'entries': archive.namelist()})
                write_json(backup_dir / 'verification.json', verified)
            super().stop_server()

    return PairedRun(fixture, name, player)


def server(name, variant, player=False, scheduled=False):
    module = load_server()
    fixture = module.Fixture(ROOT, OUTPUT)
    fixture.template = QA / 'server-baseline-v2/template'
    shutil.copy2(QA / 'server-baseline-v2/server-template.sha256.json', OUTPUT / 'server-template.sha256.json')
    shutil.copy2(OUTPUT / 'host.json', OUTPUT / 'host-server.json')
    run = make_run(module, fixture, name, variant, player, scheduled)
    run.row.update(block_id='regression-' + ('stone' if player else 'empty'),
                   sequence=int(name[-1]), attempt=1)
    run.execute()
    archive_world(run.game / 'world', run.directory / 'saved-world.zip')
    for directory in (('server', 'client') if player else ('server',)):
        path = run.directory / directory
        if path.exists():
            remove_owned_runtime(path, run.directory)
    evidence(run.directory)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('setup', 'client', 'server', 'clients', 'servers'))
    parser.add_argument('--name')
    parser.add_argument('--variant', choices=('baseline', 'candidate'), default='baseline')
    parser.add_argument('--player', action='store_true')
    parser.add_argument('--scheduled', action='store_true')
    parser.add_argument('--after-pid', type=int)
    options = parser.parse_args()
    if options.after_pid:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        handle = kernel.OpenProcess(0x100000, False, options.after_pid)
        if handle:
            try:
                while kernel.WaitForSingleObject(handle, 30000) == 258:
                    pass
            finally:
                kernel.CloseHandle(handle)
        expected_clients = [QA / 'runs' / f'reg-client-{short}{sequence}{reopen}/result.json'
                            for sequence in range(1, 4) for short in ('b', 'c')
                            for reopen in ('', '-reopen')]
        missing = [str(path) for path in expected_clients if not path.is_file()]
        if missing:
            raise RuntimeError(f'Client series incomplete, dedicated series held: {missing}')
    if options.name and not re.fullmatch(r'[a-z0-9-]+', options.name):
        parser.error('Run names must use lowercase ASCII letters, digits and hyphens')
    if options.action == 'setup':
        setup()
    elif options.action == 'client':
        client(options.name, options.variant)
    elif options.action == 'clients':
        for sequence in range(1, 4):
            for variant, short in (('baseline', 'b'), ('candidate', 'c')):
                label = f'reg-client-{short}{sequence}'
                previous = QA / 'runs' / label / 'result.json'
                if previous.exists():
                    raise RuntimeError(f'Existing paired result needs explicit review: {label}')
                instance, row = client(label, variant)
                reopened, reopened_row = client(label + '-reopen', variant, instance / 'minecraft/saves/perf-qa')
                finish_client(reopened)
                finish_client(instance)
    elif options.action == 'servers':
        for player in (False, True):
            for sequence in range(1, 4):
                for variant, short in (('baseline', 'b'), ('candidate', 'c')):
                    name = f'server-reg-{"stone" if player else "empty"}-{short}{sequence}'
                    server(name, variant, player, player)
    else:
        server(options.name, options.variant, options.player, options.scheduled)
