"""Create malformed-ledger QA copies and compare raw ledger/region bytes without loading them."""
from __future__ import annotations
import argparse, copy, json, shutil
from pathlib import Path
import nbtlib
from prepare_runtime import external, digest

CASES = ['new_schema', 'bad_nbt', 'duplicate_slot', 'missing_teams', 'missing_slot', 'missing_envelope']

def fingerprint(directory: Path) -> dict:
    directory = external(directory)
    world = directory / 'game/worlds/review-fixes-qa'
    ledger = world / 'data/skycore_journey_worlds.dat'
    regions = {p.relative_to(world).as_posix(): digest(p)
               for p in (world / 'dimensions/skycore').rglob('*.mca') if '/region/' in p.as_posix()}
    return {'ledger_sha256': digest(ledger), 'existing_team_region_files': regions}

def corrupt(directory: Path, case: str) -> None:
    directory = external(directory)
    world = directory / 'game/worlds/review-fixes-qa'
    ledger = world / 'data/skycore_journey_worlds.dat'
    target = directory / 'original-valid-ledger.dat'
    if target.exists():
        raise ValueError('Already corrupted; never overwrite the preserved valid ledger')
    shutil.copy2(ledger, target)
    tree = nbtlib.load(ledger)
    if case == 'bad_nbt':
        ledger.write_bytes(b'not-a-valid-compressed-or-raw-NBT-ledger\n')
    else:
        data = tree['data']
        if case == 'new_schema':
            data['SchemaVersion'] = nbtlib.Int(2147483647)
        elif case == 'duplicate_slot':
            other = copy.deepcopy(data['Teams'][0])
            other['Id'] = nbtlib.IntArray([1, 2, 3, 4])
            data['Teams'].append(other)
        elif case == 'missing_teams':
            del data['Teams']
        elif case == 'missing_slot':
            del data['Teams'][0]['Slot']
        elif case == 'missing_envelope':
            del tree['data']
        else:
            raise ValueError(case)
        tree.save(ledger, gzipped=True)
    before = fingerprint(directory)
    before['case'] = case
    (directory / 'fault-before.json').write_text(json.dumps(before, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'case': case, 'faulty_ledger_sha256': before['ledger_sha256'], 'existing_team_regions': len(before['existing_team_region_files'])}))

def verify(directory: Path) -> None:
    directory = external(directory)
    expected = json.loads((directory / 'fault-before.json').read_text(encoding='utf-8'))
    actual = fingerprint(directory)
    result = {'case': expected['case'], 'ledger_bytes_unchanged': actual['ledger_sha256'] == expected['ledger_sha256'],
              'existing_team_regions_unchanged': actual['existing_team_region_files'] == expected['existing_team_region_files'],
              'before': expected, 'after': actual}
    (directory / 'fault-preservation.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    assert result['ledger_bytes_unchanged'], 'Faulty ownership ledger was overwritten'
    assert result['existing_team_regions_unchanged'], 'Previously existing team chunks were rewritten'
    print(json.dumps({k: v for k, v in result.items() if k not in ('before', 'after')}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--case', choices=CASES)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if args.verify:
        verify(args.directory)
    elif args.case:
        corrupt(args.directory, args.case)
    else:
        parser.error('Choose --case or --verify')
