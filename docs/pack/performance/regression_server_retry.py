"""Finish the single-player server series after the invalid stone-c2 attempt.

stone-c2 attempt 1 is invalid: its QA client shut down cleanly ("Stopping!") at 13:50:48 while the controller was
waiting for the 14:00 backup window, so the 13:56:40 stand-enclosure fill hit an unloaded chunk. The locked harness
skips any label with a result.json, so the invalid attempt is moved aside (kept intact) and the label is re-run as
attempt 2, followed by B3 and C3 in protocol order. Measurement code is unchanged; a passive watcher only polls the
client process handle (no RCON) and writes client-watch.jsonl so an early client exit is timestamped.
"""
import json
import threading
import time
from datetime import datetime

import regression_relocked  # noqa: F401  (pins the approved QA snapshot and fixture)
import regression
from regression import BASE, OUTPUT, QA, archive_world, evidence, remove_owned_runtime, write_json

RUNS = OUTPUT / 'runs'
INVALID = 'server-reg2-stone-c2'
INVALID_ARCHIVE = 'server-reg2-stone-c2-attempt1-invalid'


def guarded(run):
    base = type(run)

    class Watched(base):
        def measure(self):
            done = threading.Event()

            def watch():
                with (self.directory / 'client-watch.jsonl').open('a', encoding='utf-8') as log:
                    while not done.is_set():
                        client = getattr(self, 'client', None)
                        if client is not None and client.poll() is not None:
                            log.write(json.dumps({'event': 'client_process_exit', 'phase': self.phase,
                                                  'status': client.returncode, 'qpc_ns': time.perf_counter_ns(),
                                                  'local_time': datetime.now().isoformat()}) + '\n')
                            return
                        done.wait(1)

            thread = threading.Thread(target=watch, daemon=True)
            thread.start()
            try:
                super().measure()
            finally:
                done.set()
                thread.join(5)

    run.__class__ = Watched
    return run


def server(name, variant, attempt):
    module = regression.load_server()
    fixture = module.Fixture(regression.ROOT, OUTPUT)
    fixture.template = QA / 'server-baseline-v2/template'
    regression.shutil.copy2(QA / 'server-baseline-v2/server-template.sha256.json', OUTPUT / 'server-template.sha256.json')
    regression.shutil.copy2(OUTPUT / 'host.json', OUTPUT / 'host-server.json')
    run = guarded(regression.make_run(module, fixture, name, variant, True, True))
    run.row.update(block_id='regression-stone', sequence=int(name[-1]), attempt=attempt)
    run.execute()
    archive_world(run.game / 'world', run.directory / 'saved-world.zip')
    for directory in ('server', 'client'):
        path = run.directory / directory
        if path.exists():
            remove_owned_runtime(path, run.directory)
    evidence(run.directory)
    return json.loads((run.directory / 'result.json').read_text(encoding='utf-8'))


def main():
    first = RUNS / INVALID
    if (first / 'result.json').is_file():
        row = json.loads((first / 'result.json').read_text(encoding='utf-8'))
        if row.get('valid') in (True, 'true'):
            raise RuntimeError(f'{INVALID} is valid; nothing to retry')
        if (RUNS / INVALID_ARCHIVE).exists():
            raise RuntimeError(f'{INVALID_ARCHIVE} already exists')
        first.rename(RUNS / INVALID_ARCHIVE)
        write_json(RUNS / INVALID_ARCHIVE / 'retry-note.json',
                   {'label': INVALID, 'attempt': 1, 'valid': False, 'reason': row.get('invalid_reason'),
                    'client_stopped_local': '2026-11-26T13:50:48.094', 'retried_as_attempt': 2})
    results = {}
    for name, variant, attempt in ((INVALID, 'candidate', 2), ('server-reg2-stone-b3', 'baseline', 1),
                                   ('server-reg2-stone-c3', 'candidate', 1)):
        if (RUNS / name / 'result.json').is_file():
            continue
        results[name] = server(name, variant, attempt)
        print(json.dumps({name: results[name]}, ensure_ascii=False), flush=True)
    print(json.dumps({'status': 'complete', 'core_sha256': BASE['core']['sha256']}), flush=True)


if __name__ == '__main__':
    main()
