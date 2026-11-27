"""Run production-environment cases against one hashed candidate or the rejected negative control."""
from __future__ import annotations
import argparse, json, socket, time
from pathlib import Path
from prepare_runtime import external
from rcon_client import command

def wait_ready(directory: Path) -> None:
    scope = json.loads((directory / 'scope.json').read_text(encoding='utf-8'))
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(('127.0.0.1', int(scope['rcon_port'])), timeout=1):
                pass
            print(command(directory, 'list').strip(), flush=True)
            return
        except (OSError, ConnectionError):
            process_file = directory / 'process.json'
            if process_file.exists():
                attempt = json.loads(process_file.read_text(encoding='utf-8'))['attempt']
                exit_file = directory / ('process-exit-' + attempt + '.json')
                if exit_file.exists():
                    raise RuntimeError('Server exited before QA readiness: ' + str(exit_file))
            time.sleep(1)
    raise TimeoutError('External QA runtime did not become ready')

def run_case(directory: Path, name: str, negative: bool) -> dict:
    response = command(directory, 'reviewqa ' + name)
    if 'reviewqa_started=' + name not in response:
        raise RuntimeError('QA fixture did not start: ' + response)
    started = time.monotonic()
    deadline = started + (1800 if name == 'refinement' else 180)
    next_message = 0
    while time.monotonic() < deadline:
        state = json.loads(command(directory, 'reviewqa status'))
        if state.get('case') != name:
            raise ValueError('Stale QA case response')
        if time.monotonic() >= next_message:
            print(json.dumps({k: state[k] for k in ['case', 'status', 'stage', 'age_ticks', 'raw_progress', 'eligible_day_ticks', 'raining', 'thundering'] if k in state}), flush=True)
            next_message = time.monotonic() + 10
        if negative and name == 'refinement' and state['age_ticks'] >= 6000:
            if not (state.get('raining') and state.get('raw_progress') == 0 and state.get('eligible_day_ticks') == 0):
                raise AssertionError('Rejected baseline did not reproduce constant-rain stall')
            command(directory, 'reviewqa abort')
            return {'case': name, 'expected_failure_reproduced': True, 'observation': state,
                    'limit': 'Finite negative control, not candidate acceptance'}
        if state['status'] in ['passed', 'failed']:
            if negative:
                shared = any(a.get('dimension') in ['minecraft:the_nether', 'minecraft:the_end'] for a in state.get('actors', []))
                if state['status'] != 'failed' or not shared or not any(term in state.get('detail', '') for term in ['Locked legacy portal bypassed', 'Expected own', 'shared vanilla']):
                    raise AssertionError('Negative portal control failed for a fixture/unrelated reason: ' + json.dumps(state))
                return {'case': name, 'expected_failure_reproduced': True, 'observation': state}
            if state['status'] != 'passed':
                raise AssertionError('Candidate failed native case: ' + json.dumps(state))
            return state
        time.sleep(0.5)
    command(directory, 'reviewqa abort')
    raise TimeoutError('No bounded completion for native case ' + name)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--baseline-negative', action='store_true')
    parser.add_argument('--case', choices=['portals_nether', 'portals_end', 'refinement', 'ledger_probe'])
    args = parser.parse_args()
    directory = external(args.directory)
    wait_ready(directory)
    # Every native game tick still executes. This changes wall-clock rate, not recipe progress/duration.
    print(command(directory, 'tick rate 200').strip(), flush=True)
    names = [args.case] if args.case else (['portals_nether', 'refinement'] if args.baseline_negative else ['portals_nether', 'portals_end', 'refinement'])
    results = []
    for name in names:
        result = run_case(directory, name, args.baseline_negative)
        results.append(result)
        scope = json.loads((directory / 'scope.json').read_text(encoding='utf-8'))
        (directory / 'cases.json').write_text(json.dumps({'candidate_sha256': scope['candidate_sha256'],
            'negative_control': args.baseline_negative, 'results': results}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('QA cases recorded; negative_control=' + str(args.baseline_negative), flush=True)

if __name__ == '__main__':
    main()
