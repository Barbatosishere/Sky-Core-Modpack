"""Run a loopback-only ordinary dedicated server using the installed production pack."""
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PRISM = Path('C:/Users/58414/AppData/Roaming/PrismLauncher')
JAVA = PRISM / 'java/java-runtime-delta/bin/java.exe'
CORE_SHA256 = 'db8a9ea155ca458e20aa2be99abf7c1d16d65b7b3dc9ee5bba03d88dc9e1da69'
QA_ROOT = Path('D:/MC/skycore-build/dedicated-entropy-step7').resolve()


def qa_directory(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(QA_ROOT) or resolved == QA_ROOT:
        raise ValueError('Dedicated fixtures must stay in a child of the external QA root')
    return resolved


def digest(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def prepare_production_runtime(directory: Path, game: Path) -> dict:
    """Use the official installed server, never ModDev's IDE launch target."""
    arguments = game / 'libraries/net/neoforged/neoforge/21.1.265/win_args.txt'
    if not arguments.is_file():
        installer = PRISM / 'libraries/net/neoforged/neoforge/21.1.265/neoforge-21.1.265-installer.jar'
        with (directory / 'production-installer.log').open('w', encoding='utf-8') as output:
            subprocess.run([str(JAVA), '-jar', str(installer), '--installServer', str(game)],
                           cwd=directory, stdout=output, stderr=subprocess.STDOUT, check=True)
    if not arguments.is_file():
        raise RuntimeError('Official installer did not produce server arguments')
    excluded = set((directory / 'excluded-client-mods.txt').read_text(encoding='utf-8').splitlines())
    sources = {p.name: p for p in (ROOT / 'minecraft/mods').glob('*.jar') if p.name not in excluded}
    if digest(sources['skycore-0.1.1-neoforge-1.21.1.jar']) != CORE_SHA256:
        raise ValueError('Installed core is not the reviewed release')
    target = game / 'mods'
    target.mkdir(exist_ok=True)
    unknown = set(p.name for p in target.glob('*.jar')) - sources.keys()
    if unknown:
        raise ValueError('Unexpected QA server mods: ' + ', '.join(sorted(unknown)))
    records = []
    for name, source in sorted(sources.items()):
        expected = digest(source)
        destination = target / name
        if not destination.exists():
            shutil.copy2(source, destination)
        if digest(destination) != expected:
            raise ValueError('QA server JAR differs from original: ' + name)
        records.append({'file': name, 'sha256': expected, 'bytes': source.stat().st_size})
    scope = {'original_instance': str(ROOT), 'game_directory': str(game),
             'type': 'official production dedicated server on loopback; no QA mod, mixin or Java agent',
             'launch_target': 'forgeserver', 'excluded_client_jars': sorted(excluded),
             'core_sha256': CORE_SHA256, 'mods': records,
             'production_server_arguments_sha256': digest(arguments),
             'qa_script_sha256': digest(game / 'kubejs/server_scripts/99_qa_readonly.js'),
             'qa_script': '99_qa_readonly.js: public read-only API and FTB task queries'}
    (directory / 'scope.json').write_text(json.dumps(scope, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return scope


def rcon(directory: Path, command: str) -> str:
    password = (directory / 'rcon-password.txt').read_text(encoding='ascii')
    def packet(identifier, kind, text):
        data = struct.pack('<ii', identifier, kind) + text.encode('utf-8') + b'\0\0'
        return struct.pack('<i', len(data)) + data
    with socket.create_connection(('127.0.0.1', 25575), timeout=10) as connection:
        connection.settimeout(15)
        def receive():
            def exact(length):
                data = b''
                while len(data) < length:
                    chunk = connection.recv(length-len(data))
                    if not chunk: raise ConnectionError('RCON ended mid-packet')
                    data += chunk
                return data
            size = struct.unpack('<i', exact(4))[0]
            if size < 10 or size > 4_194_304: raise ValueError('Invalid RCON size')
            data = exact(size)
            return (*struct.unpack('<ii', data[:8]), data[8:-2].decode('utf-8', errors='replace'))
        connection.sendall(packet(11, 3, password))
        while True:
            ident, kind, _ = receive()
            if ident == -1: raise PermissionError('RCON rejected local QA credential')
            if kind == 2: break
        connection.sendall(packet(12, 2, command))
        ident, _, output = receive()
        if ident != 12: raise ValueError('RCON response ID mismatch')
        with (directory / 'rcon-commands.jsonl').open('a', encoding='utf-8') as audit:
            audit.write(json.dumps({'at_utc':datetime.now(timezone.utc).isoformat(),
                                    'command':command,'response':output},ensure_ascii=False)+'\n')
        return output


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--command', help='Send one command to a running QA server instead of launching')
    args = parser.parse_args()
    if args.command:
        if not args.directory: parser.error('--command requires --directory')
        print(rcon(qa_directory(args.directory), args.command)); return
    directory = qa_directory(args.directory or QA_ROOT / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    game = directory / 'game'
    if not game.exists():
        game.mkdir(parents=True)
        for folder in ('config', 'kubejs', 'defaultconfigs', 'coremods'):
            source = ROOT / 'minecraft' / folder
            if source.is_dir(): shutil.copytree(source, game / folder)
        shutil.copyfile(ROOT / 'tools/qa_server_readonly.js', game / 'kubejs/server_scripts/99_qa_readonly.js')
        password = secrets.token_hex(24)
        (directory / 'rcon-password.txt').write_text(password, encoding='ascii')
        (game / 'eula.txt').write_text('eula=true\n', encoding='ascii')
        (game / 'server.properties').write_text(
            'server-ip=127.0.0.1\nserver-port=25574\nonline-mode=true\nenforce-secure-profile=false\n'
            'enable-rcon=true\nrcon.port=25575\nrcon.password=' + password + '\n'
            'level-name=entropy-qa\nmax-players=4\nview-distance=2\nsimulation-distance=2\n'
            'spawn-protection=0\ndifficulty=normal\nspawn-monsters=false\nmax-tick-time=60000\n', encoding='ascii')
        # The exact server-side exclusions were already hash-classified; original mods remain untouched.
        integration = sorted(Path('D:/MC/skycore-build/pack-integration').glob('*/launch.json'))[-1]
        excluded = json.loads(integration.read_text(encoding='utf-8'))['excluded_client_jars']
        (directory / 'excluded-client-mods.txt').write_text('\n'.join(excluded)+'\n', encoding='utf-8')
        jar = ROOT / 'minecraft/mods/skycore-0.1.1-neoforge-1.21.1.jar'
        if hashlib.sha256(jar.read_bytes()).hexdigest() != 'db8a9ea155ca458e20aa2be99abf7c1d16d65b7b3dc9ee5bba03d88dc9e1da69':
            raise ValueError('Installed core is not the reviewed release')
        (directory / 'scope.json').write_text(json.dumps({'original_instance':str(ROOT),'game_directory':str(game),
            'type':'ordinary dedicated server on loopback; no QA mod or Java agent', 'excluded_client_jars':excluded,
            'core_sha256':hashlib.sha256(jar.read_bytes()).hexdigest()},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if (directory / 'exit.json').exists():
        archive = directory / 'attempts' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        archive.mkdir(parents=True)
        for name in ('console-latest.log', 'launch.json', 'exit.json', 'process.json', 'scope.json'):
            if (directory / name).is_file():
                shutil.copy2(directory / name, archive / name)
    scope = prepare_production_runtime(directory, game)
    command = [str(JAVA), '-Xmx8G', '-Djava.awt.headless=true',
        '@libraries/net/neoforged/neoforge/21.1.265/win_args.txt', '--nogui',
        '--universe', str(game / 'worlds'), '--world', 'entropy-qa', '--port', '25574']
    (directory / 'launch.json').write_text(json.dumps({'command':command,'cwd':str(game)},indent=2)+'\n',encoding='utf-8')
    print('Dedicated QA directory: '+str(directory),flush=True)
    previous_crashes = set((game / 'crash-reports').glob('*'))
    with (directory/'console-latest.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen(command,cwd=game,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        (directory/'process.json').write_text(json.dumps({'launcher_pid':process.pid})+'\n',encoding='utf-8')
        for line in process.stdout:
            log.write(line);log.flush()
            if any(s in line for s in ['Task :','Done (','FAILED','FAILURE','Stopping server','All dimensions are saved','SKYPACK','error:','BUILD ']):
                print(line.rstrip()[:1200],flush=True)
        code=process.wait()
    console = (directory / 'console-latest.log').read_text(encoding='utf-8')
    new_crashes = sorted(str(p) for p in set((game / 'crash-reports').glob('*')) - previous_crashes)
    original_changed = [r['file'] for r in scope['mods'] if digest(ROOT / 'minecraft/mods' / r['file']) != r['sha256']]
    passed = (code == 0 and 'Done (' in console and 'All dimensions are saved' in console
              and not new_crashes and not original_changed
              and 'Encountered an unexpected exception' not in console)
    (directory/'exit.json').write_text(json.dumps({'exit_code':code,'normal_start_save_and_stop':passed,
        'new_crash_reports':new_crashes,'original_mods_changed':original_changed,
        'at_utc':datetime.now(timezone.utc).isoformat()},indent=2)+'\n',encoding='utf-8')
    raise SystemExit(0 if passed else (code or 1))


if __name__=='__main__': main()
