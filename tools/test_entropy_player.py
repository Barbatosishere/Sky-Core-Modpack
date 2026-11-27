"""Observe real client damage and evacuation in the external QA world only."""
import argparse
import json
from pathlib import Path
import re
import time

from run_dedicated_entropy_qa import rcon


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if not directory.is_relative_to(Path('D:/MC/skycore-build/dedicated-entropy-step7').resolve()):
        raise ValueError('Player hazard fixtures are restricted to the external QA directory')
    observations = []

    def command(text):
        result = rcon(directory, text)
        observations.append({'at_monotonic': time.monotonic(), 'command': text, 'response': result})
        return result

    def tick():
        return int(re.findall(r'\d+', command('time query gametime'))[-1])

    def health():
        return float(re.search(r':\s*([\d.]+)f', command('data get entity Barbatosishere Health')).group(1))

    def observe(start, ticks):
        samples = []
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            elapsed = tick() - start
            samples.append({'elapsed_ticks': elapsed, 'health': health()})
            if elapsed >= ticks:
                return samples
            time.sleep(0.2)
        raise TimeoutError('QA server did not reach the requested real tick count')

    result = {'passed': False, 'scope': 'real authenticated original client, public vanilla commands, unchanged entropy defaults'}
    try:
        field = json.loads(command('packqa field 68 100 45'))
        assert field['hazardous'] and not field['protected'], field
        command('fill 64 99 32 79 99 47 minecraft:stone')
        command('effect give Barbatosishere minecraft:instant_health 1 5 true')
        assert health() == 20
        start = tick()
        command('tp Barbatosishere 68.5 100 45.5 180 20')
        first = observe(start, 160)
        result['first_exposure'] = first
        assert all(s['health'] == 20 for s in first if s['elapsed_ticks'] < 100), first
        damaged = next(s for s in first if s['health'] < 20)
        assert 100 <= damaged['elapsed_ticks'] < 120, damaged
        drops = [a['health'] - b['health'] for a, b in zip(first, first[1:]) if b['health'] < a['health']]
        assert len(drops) >= 3 and all(drop == 1 for drop in drops), drops
        command('tp Barbatosishere 42.5 100 45.5 180 35')
        safe = observe(tick(), 50)
        result['evacuation'] = safe
        assert len({s['health'] for s in safe}) == 1, safe
        start = tick()
        command('tp Barbatosishere 68.5 100 45.5 180 20')
        again = observe(start, 80)
        result['fresh_warning'] = again
        assert all(s['health'] == safe[-1]['health'] for s in again), again
        result['passed'] = True
    finally:
        command('tp Barbatosishere 42.5 100 45.5 180 35')
        result['observations'] = observations
        (directory / 'real-client-player-hazards.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'observations'}))


if __name__ == '__main__':
    main()
