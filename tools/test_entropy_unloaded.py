"""Check a real online team's unloaded shelter clock without forcing its chunk."""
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
        raise ValueError('Unloading fixtures are restricted to the external QA directory')
    observations = []

    def command(text):
        result = rcon(directory, text)
        observations.append({'at_monotonic': time.monotonic(), 'command': text, 'response': result})
        return result

    def tick():
        return int(re.findall(r'\d+', command('time query gametime'))[-1])

    def sample():
        before = tick()
        snapshot = json.loads(command('packqa team Barbatosishere'))
        after = tick()
        machine = next(m for m in snapshot['entropy']['machines'] if m['kind'] == 'anti_entropy')
        return {'tick_before': before, 'tick_after': after, 'machine': machine,
                'team_id': snapshot['entropy']['team_id']}

    result = {'passed': False}
    try:
        command('gamemode creative Barbatosishere')
        command('gamerule spawnChunkRadius 0')
        command('debug start')
        first = sample()
        command('tp Barbatosishere 4096.5 100 4096.5 180 0')
        command('setblock 4096 99 4096 minecraft:stone')
        deadline = time.monotonic() + 45
        unloaded = sample()
        while unloaded['machine']['loaded'] and time.monotonic() < deadline:
            time.sleep(0.5)
            unloaded = sample()
        assert not unloaded['machine']['loaded'], unloaded
        assert command('packqa field 36 100 32').strip() == 'null'
        # Continued real ticks with the shelter unloaded must still spend one per tick.
        target_tick = unloaded['tick_after'] + 100
        last = sample()
        while last['tick_before'] < target_tick and time.monotonic() < deadline:
            time.sleep(0.5)
            last = sample()
        assert last['tick_before'] >= target_tick
        assert not last['machine']['loaded']
        assert command('packqa field 36 100 32').strip() == 'null'
        spent = first['machine']['remaining_fuel_ticks'] - last['machine']['remaining_fuel_ticks']
        low = last['tick_before'] - first['tick_after']
        high = last['tick_after'] - first['tick_before']
        assert low <= spent <= high + 1, (spent, low, high)
        result.update(passed=True, first=first, unloaded=unloaded, last=last, spent=spent,
                      expected_tick_bracket=[low, high + 1])
    finally:
        command('tp Barbatosishere 42.5 100 45.5 180 35')
        command('gamemode survival Barbatosishere')
        result['profile'] = command('debug stop')
        result['observations'] = observations
        (directory / 'real-client-unloaded-clock.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'observations'}))


if __name__ == '__main__':
    main()
