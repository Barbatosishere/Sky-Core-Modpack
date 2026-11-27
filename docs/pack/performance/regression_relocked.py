"""Run the approved replacement QA snapshot through the locked harness."""

import argparse
import json
from pathlib import Path

import regression

SNAPSHOT = regression.OUTPUT / 'approved-qa-20261126'
WORLD = SNAPSHOT / 'world'
INDEX = SNAPSHOT / 'world-index.json'

if not INDEX.is_file() or not WORLD.is_dir():
    raise RuntimeError('Approved QA snapshot is not prepared')

APPROVED = json.loads(INDEX.read_text(encoding='utf-8'))['files']
regression.BASE['world'] = WORLD.relative_to(regression.ROOT).as_posix()
regression.BASE['world_index'] = INDEX.relative_to(regression.ROOT).as_posix()

original_load_server = regression.load_server


def load_server():
    module = original_load_server()
    original_fixture = module.Fixture

    class ApprovedFixture(original_fixture):
        def __init__(self, root, output):
            super().__init__(root, output)
            self.world = WORLD
            self.world_index = INDEX
            self.snapshot = APPROVED

    module.Fixture = ApprovedFixture
    return module


regression.load_server = load_server


def run_client(name, variant):
    instance, result = regression.client(name, variant)
    reopened, reopen_result = regression.client(
        name + '-reopen', variant, instance / 'minecraft/saves/perf-qa')
    regression.finish_client(reopened)
    regression.finish_client(instance)
    return {'run': result, 'cold_reopen': reopen_result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('client', 'server', 'servers'))
    parser.add_argument('--name')
    parser.add_argument('--variant', choices=('baseline', 'candidate'), default='baseline')
    parser.add_argument('--player', action='store_true')
    parser.add_argument('--scheduled', action='store_true')
    args = parser.parse_args()
    if args.action == 'servers':
        for player in (False, True):
            workload = 'stone' if player else 'empty'
            for sequence in range(1, 4):
                for variant, short in (('baseline', 'b'), ('candidate', 'c')):
                    name = f'server-reg2-{workload}-{short}{sequence}'
                    if (regression.OUTPUT / 'runs' / name / 'result.json').is_file():
                        continue
                    regression.server(name, variant, player, player)
        result = {'status': 'complete'}
    elif args.action == 'client':
        if not args.name:
            parser.error('--name is required for client')
        result = run_client(args.name, args.variant)
    else:
        if not args.name:
            parser.error('--name is required for server')
        regression.server(args.name, args.variant, args.player, args.scheduled)
        result = json.loads((regression.OUTPUT / 'runs' / args.name / 'result.json').read_text())
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
