"""Client regression with the QA identity pinned (direct javaw launch, same JVM settings as Prism).

Prism's `--offline SkyQaAlpha` keeps the active MSA UUID (f1daa915...). When the session server resolves
that UUID, the integrated server's singleplayer profile is named Barbatosishere, the memory-connection login
falls back to the offline SkyQaAlpha profile, `isSingleplayerOwner` is false on logout and the server never
halts (client stuck in Minecraft.disconnect/waitForServer -> forced exit 124). This launcher pins
--username SkyQaAlpha --uuid 6771e4b5... --userType legacy, exactly like the dedicated-server client.
"""
import argparse
import json
from pathlib import Path
import subprocess

import regression_relocked  # noqa: F401  (pins the approved QA snapshot)
import regression
from regression import (BASE, HIDDEN, OUTPUT, PRISM, QA, ROOT, apply_config, archive_world, copy_locked,
                        digest, evidence, finish_client, inventory, load_server, write_json)
import client_capture as capture
import client_results as results
from client_setup import JAVA, SOURCE

ARCHIVED_ARGS = ROOT / 'six-chapter-step4-20261124/review2/first-SkyQaAlpha.args'
PLAYER = 'SkyQaAlpha'
OWNER_HALT = 'Stopping singleplayer server as player logged out'
TEAMS_MISMATCH = 'was not found in the known players list'


def launch_args(game):
    args = [json.loads(line) for line in ARCHIVED_ARGS.read_text(encoding='utf-8').splitlines() if line]
    cp = args.index('-cp')
    forgewrapper = [arg for arg in args[:cp] if arg.startswith('-Dforgewrapper.')]
    # Same JVM options Prism passes (prism-jvm-args.txt), minus Prism's NewLaunch wrapper.
    jvm = ['-Duser.language=en', BASE['gc_jvm_arg'],
           '-XX:HeapDumpPath=MojangTricksIntelDriversForPerformance_javaw.exe_minecraft.exe.heapdump',
           *BASE['client_jvm'], *forgewrapper]
    tail = args[cp:]
    values = {'--username': PLAYER, '--uuid': results.QA_UUID.replace('-', ''), '--accessToken': '0',
              '--userType': 'legacy', '--gameDir': game.as_posix()}
    for flag, value in values.items():
        tail[tail.index(flag) + 1] = value
    if '--quickPlayMultiplayer' in tail:
        index = tail.index('--quickPlayMultiplayer')
        del tail[index:index + 2]
    lock = json.loads((QA / 'prism-libraries.sha256.json').read_text())
    libraries = SOURCE / 'libraries'
    files = tail[1].split(';') + [arg.split('=', 1)[1] for arg in forgewrapper
                                  if arg.startswith(('-Dforgewrapper.installer=', '-Dforgewrapper.minecraft='))]
    hashes = {}
    for name in files:
        path = Path(name)
        sha = digest(path)
        if lock[path.relative_to(libraries).as_posix()] != sha:
            raise ValueError(f'Client library changed: {path}')
        hashes[name] = sha
    return jvm + tail, hashes


class FocusCapture(capture.Capture):
    # Same title-bar refocus as regression.client, so focus handling matches the Prism-launched series.
    def foreground(self):
        active = super().foreground()
        if not active and capture.USER.GetForegroundWindow() != self.hwnd:
            self.focus_title_bar()
            self.mark('paired-titlebar-focus', stage=self.stage)
        return capture.USER.GetForegroundWindow() == self.hwnd


capture.Capture = FocusCapture


def client(label, variant, reopen_from=None):
    module = load_server()
    if module.java_pids():
        raise RuntimeError('Existing Java process prevents serial QA')
    instance = PRISM / 'instances' / label
    output = QA / 'runs' / label
    if instance.exists() or output.exists():
        raise RuntimeError(f'Client run already exists: {label}')
    instance.mkdir()
    copy_locked(QA / 'client-template', instance, json.loads((QA / 'client-template.sha256.json').read_text()))
    world = instance / 'minecraft/saves/perf-qa'
    if reopen_from:
        copy_locked(reopen_from, world, inventory(reopen_from))
    else:
        copy_locked(ROOT / BASE['world'], world, json.loads((ROOT / BASE['world_index']).read_text())['files'])
    applied = apply_config(instance / 'minecraft', variant)
    config_manifest = inventory(instance)
    alias = ROOT.parent / f'perf-qa-{label}'
    subprocess.run(['cmd.exe', '/c', 'mklink', '/J', str(alias), str(instance)],
                   check=True, capture_output=True, creationflags=HIDDEN)
    game = alias / 'minecraft'
    args, classpath = launch_args(game)
    argfile = OUTPUT / f'{label}.args'
    argfile.write_text('\n'.join(json.dumps(arg) for arg in args) + '\n', encoding='utf-8')
    javaw = JAVA / 'bin/javaw.exe'
    if digest(javaw) != BASE['java_files']['bin/javaw.exe']:
        raise ValueError('javaw.exe differs from baseline')
    write_json(OUTPUT / f'{label}-launch.json', {'alias': str(alias), 'target': str(instance), 'launcher': 'direct-javaw',
               'username': PLAYER, 'uuid': results.QA_UUID, 'argfile_sha256': digest(argfile)})
    process = subprocess.Popen([str(javaw), '@' + str(argfile)], cwd=game, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    capture.run(label, None, process.pid, bool(reopen_from))
    timing = json.loads((output / 'timing.json').read_text())
    events = [json.loads(line) for line in (output / 'events.jsonl').read_text().splitlines()]
    marked = {item['event']: item for item in events}
    jar_index = results.verify_jars(label, output)
    log = (output / 'latest.log').read_text(encoding='utf-8', errors='replace')
    debug = (output / 'debug.log').read_text(encoding='utf-8', errors='replace')
    identities = results.PLAYER_UUID.findall(log)
    reasons = []
    if identities != [results.QA_UUID]:
        reasons.append(f'QA identity mismatch: {identities}')
    if 'stone-recipe-verified' not in marked:
        reasons.append('JEI stone recipe visual probe did not pass')
    normal_exit = {'forced': timing['forced'], 'exit_code': timing['exit_code'],
                   'owner_halt_logged': OWNER_HALT in log, 'saving_worlds_logged': 'Saving worlds' in debug,
                   'ftb_teams_identity_error': TEAMS_MISMATCH in debug}
    normal_exit['passed'] = (not timing['forced'] and timing['exit_code'] == 0 and normal_exit['owner_halt_logged']
                             and not normal_exit['ftb_teams_identity_error'])
    write_json(output / 'input.sha256.json', config_manifest)
    (output / 'direct-jvm-args.txt').write_text(argfile.read_text(encoding='utf-8'), encoding='utf-8')
    write_json(output / 'classpath.sha256.json', classpath)
    row = {'run_id': label, 'side': 'client', 'launcher': 'direct-javaw', 'variant': variant, 'valid': not reasons,
           'invalid_reasons': reasons, 'config_input_sha256': applied, 'core_sha256': BASE['core']['sha256'],
           'loaded_jars_manifest_sha256': digest(jar_index), 'forced_exit': timing['forced'],
           'exit_code': timing['exit_code'], 'normal_exit': normal_exit, 'identity': identities,
           'snapshot_sha256': digest(ROOT / BASE['world_index']),
           **{metric: (timing[f't{end}_ns'] - timing[f't{start}_ns']) / 1e6
              for metric, (end, start) in results.TIMINGS.items()}}
    write_json(output / 'result.json', row)
    archive_world(world, output / 'saved-world.zip')
    evidence(output)
    print(json.dumps(row), flush=True)
    return instance, row


def run_pair(name, variant):
    instance, result = client(name, variant)
    reopened, reopen_result = client(name + '-reopen', variant, instance / 'minecraft/saves/perf-qa')
    finish_client(reopened)
    finish_client(instance)
    return {'run': result, 'cold_reopen': reopen_result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('one', 'series'))
    parser.add_argument('--name')
    parser.add_argument('--variant', choices=('baseline', 'candidate'), default='baseline')
    args = parser.parse_args()
    if args.action == 'one':
        result = run_pair(args.name, args.variant)
    else:
        result = {}
        for sequence in range(1, 4):
            for variant, short in (('baseline', 'b'), ('candidate', 'c')):
                name = f'reg3d-client-{short}{sequence}'
                if (QA / 'runs' / f'{name}-reopen' / 'result.json').is_file():
                    continue
                result[name] = run_pair(name, variant)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()