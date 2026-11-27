"""Launch only a prepared external loopback QA runtime, with per-attempt exit evidence."""
import argparse, json, subprocess
from pathlib import Path
from prepare_runtime import external, digest

JAVA = Path('C:/Users/58414/AppData/Roaming/PrismLauncher/java/java-runtime-delta/bin/java.exe')
def launch(directory: Path, attempt: str, fixture: bool) -> int:
    directory = external(directory)
    scope = json.loads((directory / 'scope.json').read_text(encoding='utf-8'))
    game = directory / 'game'
    if (directory / f'launch-{attempt}.json').exists():
        raise ValueError('Attempt name already exists')
    core = game / 'mods' / Path(scope['candidate']).name
    assert digest(core) == scope['candidate_sha256'], 'Candidate changed since preparation'
    command = [str(JAVA), '-Xmx8G', '-Djava.awt.headless=true']
    fixture_sha = None
    if fixture:
        manifest = json.loads((directory / 'qa-fixture/manifest.json').read_text(encoding='utf-8'))
        fixture_sha = digest(game / 'mods/skypack-review-qa-0.0.1.jar')
        assert fixture_sha == manifest['sha256'] and manifest['candidate_sha256'] == scope['candidate_sha256']
        command.append('-Dskypack.reviewQA=true')
    command += ['@libraries/net/neoforged/neoforge/21.1.265/win_args.txt', '--nogui',
                '--universe', str(game / 'worlds'), '--world', 'review-fixes-qa', '--port', str(scope['server_port'])]
    log = directory / f'console-{attempt}.log'
    (directory / f'launch-{attempt}.json').write_text(json.dumps({'command': command, 'cwd': str(game),
        'fixture_enabled': fixture, 'fixture_sha256': fixture_sha, 'candidate_sha256': scope['candidate_sha256']}, indent=2) + '\n', encoding='utf-8')
    with log.open('wb') as output:
        process = subprocess.Popen(command, cwd=game, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT)
        (directory / 'process.json').write_text(json.dumps({'pid': process.pid, 'attempt': attempt, 'command': command}) + '\n', encoding='utf-8')
        print('QA server PID ' + str(process.pid), flush=True)
        code = process.wait()
    # Persist the actual exit code before parsing logs, including mixed-encoding upstream output.
    (directory / f'process-exit-{attempt}.json').write_text(json.dumps({'exit_code': code}) + '\n', encoding='utf-8')
    text = log.read_text(encoding='utf-8', errors='replace')
    result = {'exit_code': code, 'normal_start_and_save': code == 0 and 'Done (' in text and 'All dimensions are saved' in text,
              'candidate_sha256': scope['candidate_sha256'], 'fixture_enabled': fixture,
              'unexpected_exception': 'Encountered an unexpected exception' in text}
    (directory / f'exit-{attempt}.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result), flush=True)
    return code

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--fixture', action='store_true')
    args = parser.parse_args()
    raise SystemExit(launch(args.directory, args.attempt, args.fixture))
